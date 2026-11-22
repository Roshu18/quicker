import time

from comtypes import COMError

from quicker.adapters import clipboard, input_device, windows_desktop
from quicker.script_parser import Command
from quicker.session import Session, is_browser_ref
from quicker.verbs.vision_verbs import observe_text, viewed_region, wait_until_still

WAIT_TIMEOUT_SECONDS = 10
WAIT_POLL_SECONDS = 0.1
SLEEPING_TREE_ELEMENT_COUNT = 12
CHROMIUM_WINDOW_CLASS = "Chrome_WidgetWin"
MATCH_PREFERENCE = {"edit": 0, "btn": 1, "combo": 2, "item": 3, "menu": 4, "tab": 5, "link": 6}


def target_window(session: Session) -> windows_desktop.DesktopWindow:
    if session.target_window_handle and windows_desktop.user32.IsWindow(session.target_window_handle):
        return windows_desktop.bring_target_forward(session.target_window_handle)
    return windows_desktop.foreground_window()


def observed_window(session: Session) -> windows_desktop.DesktopWindow:
    if session.target_window_handle and windows_desktop.user32.IsWindow(session.target_window_handle):
        return windows_desktop.last_active_popup(session.target_window_handle)
    return windows_desktop.foreground_window()


def see_desktop(session: Session, command: Command) -> str:
    window = observed_window(session)
    elements = session.desktop_ui.observe_window(window.handle)
    header = f"[{window.title[:60]}]\n"
    body = session.desktop_snapshots.observe(elements, wants_full=command.verb.endswith("!"))
    return header + body + sleeping_tree_hint(window, elements)


def sleeping_tree_hint(window: windows_desktop.DesktopWindow, elements: list) -> str:
    if len(elements) >= SLEEPING_TREE_ELEMENT_COUNT or not windows_desktop.window_class(window.handle).startswith(CHROMIUM_WINDOW_CLASS):
        return ""
    return "\n(this app's UI tree looks asleep: focus the window to wake it, or use boxes / ocr)"


def click(session: Session, command: Command) -> str:
    first = command.arguments[0]
    if is_browser_ref(first):
        session.browser.click_element(session.page_snapshots.find_target(first))
        return ""
    if len(command.arguments) >= 2 and command.arguments[1].isdigit():
        target_window(session)
        input_device.click_at(int(first), int(command.arguments[1]), count=click_count(command.verb))
        return ""
    point = resolve_desktop_point(session, first)
    input_device.click_at(point.x, point.y, button="right" if command.verb == "rclick" else "left", count=click_count(command.verb))
    return ""


def resolve_desktop_point(session: Session, ref_or_text: str):
    window = target_window(session)
    for store in (session.desktop_snapshots, session.ocr_snapshots, session.box_snapshots):
        if store.has_ref(ref_or_text):
            return verified_point(session, store.find_target(ref_or_text), ref_or_text)
    needle = ref_or_text.lower()
    remembered = best_remembered_match(session, needle)
    if remembered is not None and session.desktop_ui.is_expected_element_at(remembered, window.handle):
        return remembered
    matches = [element for element in session.desktop_ui.observe_window(window.handle) if needle in element.description.lower()]
    if not matches:
        matches = [element for element in observe_text(session, viewed_region(session, ())) if needle in element.description.lower()]
    if not matches:
        raise LookupError(f"nothing named {ref_or_text!r}; try see or ocr")
    return verified_point(session, min(matches, key=lambda element: match_rank(element.description, needle)).target, ref_or_text)


def best_remembered_match(session: Session, needle: str):
    snapshot = session.desktop_snapshots.previous
    matches = [ref for ref, line in snapshot.lines_by_ref.items() if needle in line.partition(" ")[2].lower()]
    if not matches:
        return None
    best = min(matches, key=lambda ref: match_rank(snapshot.lines_by_ref[ref].partition(" ")[2], needle))
    return snapshot.targets_by_ref[best]


def verified_point(session: Session, point, label: str):
    if not session.desktop_ui.is_expected_element_at(point, target_window(session).handle):
        raise LookupError(f"{label} is covered or moved (window changed); look again with see")
    return point


def match_rank(description: str, needle: str) -> tuple[bool, int]:
    role, _, rest = description.partition(" ")
    name = rest.split(" =", 1)[0].lower()
    return name != needle, MATCH_PREFERENCE.get(role, len(MATCH_PREFERENCE))


def click_count(verb: str) -> int:
    return 2 if verb == "dclick" else 1


def fill(session: Session, command: Command) -> str:
    ref, text = command.arguments[0], " ".join(command.arguments[1:])
    if is_browser_ref(ref):
        session.browser.fill_element(session.page_snapshots.find_target(ref), text)
        return ""
    point = resolve_desktop_point(session, ref)
    input_device.click_at(point.x, point.y)
    input_device.press_keys("ctrl+a")
    input_device.type_text(text)
    return ""


def read_value(session: Session, command: Command) -> str:
    ref = command.arguments[0]
    if is_browser_ref(ref):
        dom_id = session.page_snapshots.find_target(ref)
        return str(session.browser.evaluate(f"(e => e ? (e.value ?? e.innerText) : '')(document.querySelector('[data-q=\"{dom_id}\"]'))"))
    return session.desktop_ui.read_text_at(resolve_desktop_point(session, ref))


def type_text(session: Session, command: Command) -> str:
    target_window(session)
    input_device.type_text(" ".join(command.arguments))
    return ""


def paste_text(session: Session, command: Command) -> str:
    target_window(session)
    clipboard.write_clipboard_text(" ".join(command.arguments))
    input_device.press_keys("ctrl+v")
    return ""


def press_key(session: Session, command: Command) -> str:
    target_window(session)
    for combination in command.arguments:
        input_device.press_keys(combination)
    return ""


def scroll(session: Session, command: Command) -> str:
    target_window(session)
    notches = int(command.arguments[0]) if command.arguments else -5
    if len(command.arguments) >= 3:
        input_device.user32.SetCursorPos(int(command.arguments[1]), int(command.arguments[2]))
    input_device.scroll_wheel(notches)
    return ""


def wait(session: Session, command: Command) -> str:
    if not command.arguments:
        raise ValueError("wait <seconds> | wait still | wait win|page|see <text>")
    first = command.arguments[0]
    if first == "still":
        return wait_until_still(session, command.arguments[1:])
    if first.replace(".", "", 1).isdigit():
        time.sleep(float(first))
        return ""
    needle = " ".join(command.arguments[1:]).lower()
    probes = {
        "win": lambda: any(needle in window.title.lower() for window in windows_desktop.list_windows()),
        "page": lambda: needle in session.browser.read_text().lower(),
        "see": lambda: any(needle in element.description.lower() for element in session.desktop_ui.observe_window(target_window(session).handle)),
    }
    if first not in probes:
        raise ValueError(f"wait kind must be: {' '.join(probes)}")
    return poll_until(probes[first], f"{first} {needle!r}")


def probe_safely(probe) -> bool:
    try:
        return bool(probe())
    except (OSError, COMError):
        return False


def poll_until(probe, description: str) -> str:
    deadline = time.monotonic() + WAIT_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if probe_safely(probe):
            return ""
        time.sleep(WAIT_POLL_SECONDS)
    raise TimeoutError(f"timed out waiting for {description}")


VERBS = {
    "see": see_desktop, "see!": see_desktop, "click": click, "rclick": click, "dclick": click,
    "fill": fill, "value": read_value, "type": type_text, "paste": paste_text, "key": press_key, "scroll": scroll, "wait": wait,
}
