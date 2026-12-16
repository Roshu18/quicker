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
WAIT_TEXT = """needle => new Promise(resolve => {
  let timer;
  const observer = new MutationObserver(check);
  function finish(found) { clearTimeout(timer); observer.disconnect(); resolve(found); }
  function check() {
    if (document.body?.innerText.toLowerCase().includes(needle)) finish(true);
  }
  observer.observe(document,{subtree:true,childList:true,attributes:true,characterData:true});
  timer = setTimeout(() => finish(false), 200);
  check();
})"""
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
        result = self.call("Page.navigate", {"url": url})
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
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            control.check()
            try:
                if self.evaluate(f"({WAIT_TEXT})({json.dumps(needle.lower())})"):
                    return
            except BrowserError as error:
                if "context" not in str(error).lower():
                    raise
                control.sleep(.025)
        raise TimeoutError(f"page did not show {needle!r}")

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
        self.call("Page.bringToFront")
        deadline = time.monotonic() + 1.5
        while self.evaluate("document.hidden") and time.monotonic() < deadline:
            control.sleep(.05)
        return self.evaluate(expression)

    def click_element(self, dom_id: str) -> None:
        center = self.evaluate_visible(f"window.__quickerCenter && __quickerCenter({json.dumps(dom_id)})")
        if not center:
            raise BrowserError("element missing, changed, disabled or covered; inspect page again")
        for event_type in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": event_type, "x": center[0], "y": center[1], "button": "left", "clickCount": 1})

    def fill_element(self, dom_id: str, text: str) -> None:
        if not self.evaluate_visible(f"window.__quickerClear && __quickerClear({json.dumps(dom_id)})"):
            raise BrowserError("element missing, changed, disabled or covered; inspect page again")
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


def launch_browser() -> None:
    executable = next((path for path in BROWSER_CANDIDATES if path.exists()), None)
    if executable is None:
        raise BrowserError("Chrome or Edge not found")
    PROFILE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([str(executable), f"--remote-debugging-port={DEBUGGING_PORT}", f"--user-data-dir={PROFILE_DIRECTORY}",
                      "--no-first-run", "--no-default-browser-check", "about:blank"])
