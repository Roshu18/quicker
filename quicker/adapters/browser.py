from quicker import control
import json
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import websocket

from quicker.observation import ObservedElement

DEBUGGING_PORT = 9333
PROFILE_DIRECTORY = Path.home() / ".quicker" / "browser-profile"
BROWSER_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
)
STARTUP_TIMEOUT_SECONDS = 10
LOAD_TIMEOUT_SECONDS = 15
CALL_TIMEOUT_SECONDS = 20
POLL_INTERVAL_SECONDS = 0.05
PROBE_TIMEOUT_SECONDS = 3
# One retry after a page re-renders or scrolls under the element; it never picks another element.
ELEMENT_RETRY_SECONDS = 0.2
PAGE_TARGET_TYPES = ("page", "webview")
DEVTOOLS_URL_PREFIX = "devtools://"
# First-change and quiet times in milliseconds. Observe before dispatch so
# synchronous updates do not pay the entire no-change timeout.
PROFILES = {"fast": (180, 100), "balanced": (250, 125), "deliberate": (400, 175)}
SETTLE_SCRIPT = """([first, quiet]) => new Promise(resolve => {
  const started = performance.now(), state = window.__quickerState;
  const local = !state?.observer;
  let last = state?.changed || 0;
  const observer = local ? new MutationObserver(() => last = performance.now()) : state.observer;
  if (local) observer.observe(document, {subtree:true,childList:true,attributes:true,characterData:true});
  function check() {
    const now = performance.now(), changed = local ? last : state.changed;
    const left = changed ? quiet - (now-changed) : first - (now-started);
    if ((left <= 0 && document.readyState !== 'loading') || now-started >= 2500) {
      observer.disconnect();
      if (state) { state.observer = null; clearTimeout(state.cleanup); }
      resolve(now-started);
    } else setTimeout(check, Math.min(40,Math.max(5,left)));
  }
  check();
})"""
# One page-side change counter per document: a MutationObserver plus input/change events (typing changes a
# field's value without a DOM mutation). A waiting call registers a test that runs on every change, so it
# resolves within one microtask of the change instead of on the next poll. Each call waits at most `ms`, so the
# daemon can check Stop between calls; the counter keeps changes that happen between two calls.
WATCH_SCRIPT = """([test, ms]) => new Promise(resolve => {
  const w = window.__quickerWatch ||= (() => {
    const w = {n: 0, id: Math.random().toString(36).slice(2), waiters: new Set()};
    const bump = () => { w.n++; for (const f of [...w.waiters]) f(); };
    new MutationObserver(bump).observe(document, {subtree:true,childList:true,attributes:true,characterData:true});
    for (const type of ['input', 'change']) document.addEventListener(type, bump, true);
    return w;
  })();
  const check = () => { try { return test(w); } catch (e) { return null; } };
  let timer;
  const poke = () => { const value = check(); if (value) finish(value); };
  function finish(value) { clearTimeout(timer); w.waiters.delete(poke); resolve(value); }
  const first = check();
  if (first) return resolve(first);
  w.waiters.add(poke);
  timer = setTimeout(() => finish(null), ms);
})"""
WAIT_CHUNK_MS = 100
# Reads an element's value (or text) for wait value; never a password field.
READ_FIELD = ("(s => { const e = document.querySelector(s); if (!e || e.type === 'password') return null;"
              " return String(e.value ?? e.innerText ?? e.textContent ?? ''); })")
VALUE_TESTS = {
    "==": "a.trim().toLowerCase() === b.trim().toLowerCase()",
    "!=": "a.trim().toLowerCase() !== b.trim().toLowerCase()",
    "has": "a.toLowerCase().includes(b.toLowerCase())",
    "!has": "!a.toLowerCase().includes(b.toLowerCase())",
    ">": "num(a) > num(b)", "<": "num(a) < num(b)", ">=": "num(a) >= num(b)", "<=": "num(a) <= num(b)",
}
SNAPSHOT_SCRIPT = (Path(__file__).parent / "page_snapshot.js").read_text(encoding="utf-8")


@dataclass(frozen=True)
class PageObservation:
    document_id: str
    title: str
    elements: list[ObservedElement]


class BrowserError(RuntimeError):
    pass


class Browser:
    def __init__(self, port: int = DEBUGGING_PORT, can_launch: bool = True, visible_titles=None) -> None:
        self.port = port
        self.can_launch = can_launch
        self.visible_titles = visible_titles or (lambda: [])
        self.connection: websocket.WebSocket | None = None
        self.next_message_id = 1

    def call(self, method: str, parameters: dict | None = None) -> dict:
        connection = self.ensure_connection()
        message_id = self.next_message_id
        self.next_message_id += 1
        message = json.dumps({"id": message_id, "method": method, "params": parameters or {}})
        try:
            connection.send(message)
        except (OSError, websocket.WebSocketException) as error:
            # Do not replay a possibly delivered click or keystroke on another tab.
            self.connection = None
            connection.close()
            raise BrowserError("connection lost; check page before retrying") from error
        while True:
            try:
                reply = json.loads(connection.recv())
            except (OSError, ValueError, websocket.WebSocketException) as error:
                self.connection.close()
                self.connection = None
                raise BrowserError(f"{method} lost its response; inspect page before retrying") from error
            if reply.get("id") == message_id:
                break
        if "error" in reply:
            raise BrowserError(reply["error"].get("message", "browser error"))
        return reply.get("result", {})

    def ensure_connection(self) -> websocket.WebSocket:
        if self.connection and self.connection.connected:
            return self.connection
        self.connection = websocket.create_connection(self.page_socket_url(), suppress_origin=True, timeout=CALL_TIMEOUT_SECONDS)
        return self.connection

    def page_socket_url(self) -> str:
        pages = [target for target in self.list_targets()
                 if target.get("type") in PAGE_TARGET_TYPES and not target.get("url", "").startswith(DEVTOOLS_URL_PREFIX)]
        if not pages:
            if not self.can_launch:
                raise BrowserError("the app has no web page to attach to")
            pages = [self.read_json("/json/new?about:blank", method="PUT")]
        if len(pages) == 1:
            return pages[0]["webSocketDebuggerUrl"]
        on_screen_titles = set(self.visible_titles())
        return max(pages, key=lambda page: (page.get("title") in on_screen_titles, *page_visibility_rank(page)))["webSocketDebuggerUrl"]

    def ensure_visible_target(self) -> None:
        on_screen_titles = set(self.visible_titles())
        is_wrong_page = bool(on_screen_titles) and self.evaluate("document.title") not in on_screen_titles
        if is_wrong_page or (not on_screen_titles and self.evaluate("document.visibilityState") == "hidden"):
            self.connection.close()
            self.connection = None
            self.ensure_connection()

    def list_targets(self) -> list[dict]:
        try:
            return self.read_json("/json")
        except OSError:
            if not self.can_launch:
                raise BrowserError(f"no DevTools endpoint on port {self.port}; attach again")
            launch_browser()
            return self.wait_for_targets()

    def wait_for_targets(self) -> list[dict]:
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                return self.read_json("/json")
            except OSError:
                control.sleep(POLL_INTERVAL_SECONDS * 4)
        raise BrowserError("browser did not start")

    def read_json(self, path: str, method: str = "GET"):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method)
        with urllib.request.urlopen(request, timeout=2) as response:
            return json.loads(response.read())

    def evaluate(self, expression: str):
        result = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in result:
            raise BrowserError(result["exceptionDetails"].get("exception", {}).get("description", "script error")[:200])
        return result.get("result", {}).get("value")

    def go_to(self, url: str) -> str:
        url = url if "://" in url or url.startswith("about:") else "https://" + url
        try:
            result = self.call("Page.navigate", {"url": url})
        except BrowserError as error:
            if "lost its response" not in str(error):
                raise
            # A cross-site navigation can drop the DevTools socket (Chrome swaps the page's process)
            # while the page itself loads fine. Reconnect and check where the tab actually is.
            result = {}
            deadline = time.monotonic() + LOAD_TIMEOUT_SECONDS
            while True:
                try:
                    self.wait_until_loaded()
                    if same_site(self.evaluate("location.href") or "", url):
                        break
                except (BrowserError, OSError, websocket.WebSocketException):
                    self.connection = None
                if time.monotonic() > deadline:
                    raise BrowserError("navigation did not reach the page; inspect page before retrying") from error
                control.sleep(POLL_INTERVAL_SECONDS * 4)
        if result.get("errorText"):
            raise BrowserError(result["errorText"])
        self.wait_until_loaded()
        return self.evaluate("document.title") or ""

    def wait_until_loaded(self) -> None:
        deadline = time.monotonic() + LOAD_TIMEOUT_SECONDS
        control.sleep(POLL_INTERVAL_SECONDS)
        while time.monotonic() < deadline:
            try:
                if self.evaluate("document.readyState") in ("interactive", "complete"):
                    return
            except BrowserError as error:
                # The old document can vanish between polls while a navigation commits.
                if not any(word in str(error).lower() for word in ("navigated", "context", "closed")):
                    raise
            control.sleep(POLL_INTERVAL_SECONDS)

        raise BrowserError("page did not load before timeout")

    def settle(self, profile=None) -> None:
        first, quiet = profile or PROFILES[control.option("speed")]
        try:
            self.evaluate(f"({SETTLE_SCRIPT})([{first},{quiet}])")
        except BrowserError:
            self.wait_until_loaded()

    def wait_text(self, needle: str, timeout=10) -> None:
        test = f"() => document.body?.innerText.toLowerCase().includes({json.dumps(needle.lower())})"
        if not self.wait_until(test, timeout):
            raise TimeoutError(f"page did not show {needle!r}")

    def wait_until(self, test: str, timeout: float):
        """Wait until the page-side `test(watch)` returns a truthy value, woken by DOM changes (not polling).

        Returns that value, or None after the timeout. Stop is checked at least every WAIT_CHUNK_MS."""
        deadline = time.monotonic() + timeout
        while True:
            control.check()
            left = deadline - time.monotonic()
            chunk = max(1, min(WAIT_CHUNK_MS, round(left * 1000)))
            try:
                value = self.evaluate(f"({WATCH_SCRIPT})([{test}, {chunk}])")
                if value:
                    return value
            except BrowserError as error:
                # The document can be replaced while a navigation commits; the next call sees the new one.
                if not any(word in str(error).lower() for word in ("context", "navigated", "closed")):
                    raise
                control.sleep(.025)
            if time.monotonic() >= deadline:
                return None

    def wait_change(self, timeout: float):
        """Wait for the next DOM change (or input/change event, or a new document). Returns milliseconds waited."""
        started = time.monotonic()
        baseline = self.wait_until("w => [w.n, w.id]", 1)
        if not baseline:
            raise BrowserError("page not reachable; check it with page")
        count, document = baseline
        test = f"w => (w.id !== {json.dumps(document)} || w.n > {int(count)}) && [w.n, w.id]"
        if not self.wait_until(test, timeout):
            raise TimeoutError("page did not change")
        return (time.monotonic() - started) * 1000

    def wait_value(self, selector: str, operator: str, expected: str, timeout: float) -> str:
        """Wait until an element's value or text compares true with `expected`. Returns the value seen."""
        if operator not in VALUE_TESTS:
            raise ValueError("wait value <css> " + "|".join(VALUE_TESTS) + " <value>")
        test = (f"() => {{ const a = {READ_FIELD}({json.dumps(selector)}), b = {json.dumps(expected)};"
                " const num = t => parseFloat(String(t).replace(/[^0-9.+-]/g, ''));"
                f" return a !== null && ({VALUE_TESTS[operator]}) && [a]; }}")
        found = self.wait_until(test, timeout)
        if not found:
            raise TimeoutError(f"{selector} did not reach {operator} {expected!r}")
        return found[0]

    def read_value(self, dom_id):
        expr = "(el => el && el.type !== 'password' ? (el.value ?? el.innerText) : null)"
        value = self.evaluate(f"{expr}(window.__quickerFind?.({json.dumps(dom_id)}))")
        if value is None:
            raise BrowserError("field unavailable; check page")
        return str(value)

    def observe_page(self) -> PageObservation:
        snapshot = self.evaluate(SNAPSHOT_SCRIPT)
        elements = [ObservedElement(stable_key=f"dom{row[0]}", description=row[1], target=row[0]) for row in snapshot["rows"]]
        return PageObservation(document_id=snapshot["document"], title=snapshot["title"], elements=elements)

    def evaluate_visible(self, expression: str):
        """Evaluate; if the page is hidden (its window is behind others), bring it to the front and retry once."""
        result = self.evaluate(expression)
        if result or not self.evaluate("document.hidden"):
            return result
        self.make_rendered()
        return self.evaluate(expression)

    def make_rendered(self) -> bool:
        """Chrome stops drawing hidden pages (minimized window or background tab). Bring the tab to the
        front and un-minimize its window; True once the page is visible again."""
        self.call("Page.bringToFront")
        if self.wait_rendered(0.6):
            return True
        try:
            window = self.call("Browser.getWindowForTarget")["windowId"]
            self.call("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}})
        except (BrowserError, KeyError):
            return False
        return self.wait_rendered(1.5)

    def wait_rendered(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while self.evaluate("document.hidden"):
            if time.monotonic() > deadline:
                return False
            control.sleep(.05)
        return True

    def resolve_element(self, function: str, dom_id: str):
        """Run __quickerCenter/__quickerClear; if it fails, let layout settle and retry once on the same node.

        __quickerFind only returns the node recorded for this ref, still connected, with the same name and role,
        so the retry can only reach the element the model saw. It scrolls it to the middle of the view."""
        call = f"window.{function} && {function}({json.dumps(dom_id)}"
        result = self.evaluate_visible(call + ")")
        if not result:
            control.sleep(ELEMENT_RETRY_SECONDS)
            result = self.evaluate(call + ", 'center')")
        if not result:
            raise BrowserError("element missing, changed, disabled or covered; inspect page again")
        return result

    def click_element(self, dom_id: str) -> None:
        center = self.resolve_element("__quickerCenter", dom_id)
        for event_type in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": event_type, "x": center[0], "y": center[1], "button": "left", "clickCount": 1})

    def capture_element(self, selector: str, path, width: int = 480) -> tuple[int, int]:
        """Save a JPEG of one element straight from Chrome. Works while the window is covered."""
        import base64

        box = self.evaluate_visible(
            "(s => { const e = document.querySelector(s); if (!e) return null;"
            " const b = e.getBoundingClientRect(); return [b.left + scrollX, b.top + scrollY, b.width, b.height]; })"
            f"({json.dumps(selector)})"
        )
        if not box or box[2] < 1 or box[3] < 1:
            raise BrowserError(f"nothing visible matches {selector!r}")
        # A hidden page produces no frames, so captureScreenshot would hang until the call times out.
        if self.evaluate("document.hidden") and not self.make_rendered():
            raise BrowserError("the page is hidden (window minimized?); restore Quicker's Chrome window and retry")
        scale = min(1.0, width / box[2])
        shot = self.call("Page.captureScreenshot", {
            "format": "jpeg", "quality": 70, "captureBeyondViewport": True,
            "clip": {"x": box[0], "y": box[1], "width": box[2], "height": box[3], "scale": scale},
        })
        path.write_bytes(base64.b64decode(shot["data"]))
        return round(box[2] * scale), round(box[3] * scale)

    def draw(self, selector: str, strokes: list[list[tuple[float, float]]], step: float = 6.0) -> int:
        """Draw strokes on an element. Points are 0..1000 across its width and height.

        Uses DevTools mouse events, so it works while the window is covered by other windows."""
        box = self.evaluate_visible(
            "(s => { const e = document.querySelector(s); if (!e) return null;"
            " e.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});"
            " const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; })"
            f"({json.dumps(selector)})"
        )
        if not box:
            raise BrowserError(f"nothing matches {selector!r}")
        left, top, width, height = box

        def to_page(point):
            x, y = (min(1000.0, max(0.0, value)) for value in point)
            return left + x * width / 1000, top + y * height / 1000

        def mouse(kind, x, y, buttons):
            self.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                                   "buttons": buttons, "clickCount": 1 if kind != "mouseMoved" else 0})

        events = 0
        for stroke in strokes:
            control.check()
            points = [to_page(point) for point in stroke]
            mouse("mouseMoved", *points[0], 0)
            mouse("mousePressed", *points[0], 1)
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                # Fill long segments in so apps that sample pointer moves draw solid lines.
                pieces = max(1, int(max(abs(x2 - x1), abs(y2 - y1)) // step))
                for i in range(1, pieces + 1):
                    mouse("mouseMoved", x1 + (x2 - x1) * i / pieces, y1 + (y2 - y1) * i / pieces, 1)
                    events += 1
            mouse("mouseReleased", *points[-1], 0)
            events += 3
        return events

    def fill_element(self, dom_id: str, text: str) -> None:
        self.resolve_element("__quickerClear", dom_id)
        self.call("Input.insertText", {"text": text})

    def insert_text(self, text: str) -> None:
        control.idle()
        self.evaluate("window.__quickerBegin?.()")
        self.call("Input.insertText", {"text": text})

    def press_key(self, key_name: str) -> None:
        control.idle()
        self.evaluate("window.__quickerBegin?.()")
        for event_type in ("keyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", {"type": event_type, **describe_key(key_name)})

    def read_text(self) -> str:
        return self.evaluate("document.body ? document.body.innerText : ''") or ""


KEY_DESCRIPTIONS = {
    "enter": {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "text": "\r"},
    "tab": {"key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9},
    "esc": {"key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
    "backspace": {"key": "Backspace", "code": "Backspace", "windowsVirtualKeyCode": 8},
    "down": {"key": "ArrowDown", "code": "ArrowDown", "windowsVirtualKeyCode": 40},
    "up": {"key": "ArrowUp", "code": "ArrowUp", "windowsVirtualKeyCode": 38},
    "pagedown": {"key": "PageDown", "code": "PageDown", "windowsVirtualKeyCode": 34},
    "pageup": {"key": "PageUp", "code": "PageUp", "windowsVirtualKeyCode": 33},
}


def describe_key(key_name: str) -> dict:
    if key_name.lower() not in KEY_DESCRIPTIONS:
        raise BrowserError(f"browser key {key_name} unsupported; use: {' '.join(KEY_DESCRIPTIONS)}")
    return KEY_DESCRIPTIONS[key_name.lower()]


def page_visibility_rank(target: dict) -> tuple[int, int]:
    try:
        visibility, focused = probe_page(target["webSocketDebuggerUrl"])
    except (OSError, websocket.WebSocketException, ValueError):
        return (0, 0)
    return (1 if visibility == "visible" else 0, 1 if focused else 0)


def probe_page(socket_url: str) -> tuple[str, bool]:
    connection = websocket.create_connection(socket_url, suppress_origin=True, timeout=PROBE_TIMEOUT_SECONDS)
    try:
        connection.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": "[document.visibilityState, document.hasFocus()]", "returnByValue": True}}))
        while True:
            reply = json.loads(connection.recv())
            if reply.get("id") == 1:
                value = reply.get("result", {}).get("result", {}).get("value") or ["hidden", False]
                return value[0], bool(value[1])
    finally:
        connection.close()


def same_site(current: str, wanted: str) -> bool:
    from urllib.parse import urlparse

    a, b = urlparse(current), urlparse(wanted)
    if b.scheme in ("file", "about", "data"):
        return current.startswith(wanted[:40])
    host = lambda h: (h or "").lower().removeprefix("www.")
    return bool(a.netloc) and host(a.netloc) == host(b.netloc)


def launch_browser() -> None:
    executable = next((path for path in BROWSER_CANDIDATES if path.exists()), None)
    if executable is None:
        raise BrowserError("Chrome or Edge not found")
    PROFILE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([str(executable), *LAUNCH_FLAGS, f"--remote-debugging-port={DEBUGGING_PORT}",
                      f"--user-data-dir={PROFILE_DIRECTORY}", "about:blank"])


# Quicker's Chrome often sits behind the AI client's window. Without these, Chrome marks a covered
# window's pages hidden, stops painting them and throttles their timers, so clicks are refused.
LAUNCH_FLAGS = (
    "--no-first-run", "--no-default-browser-check",
    "--disable-features=CalculateNativeWinOcclusion",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
)
