import re
import time

from comtypes import COMError
from quicker import control

from quicker.adapters import clipboard, input_device, windows_desktop
from quicker.script_parser import Command
from quicker.session import Session, is_browser_ref
from quicker.verbs.vision_verbs import observe_text, viewed_region, wait_until_still

WAIT_TIMEOUT_SECONDS = 10
WAIT_POLL_SECONDS = 0.1
CHANGE_TIMEOUT_SECONDS = 30
MAX_WAIT_SECONDS = 120
WAIT_USAGE = ("wait <sec> | wait still | wait win|page|see <text> | wait page change [sec] | "
              "wait screen change [x y w h] [sec] | wait value <css> ==|!=|has|!has|>|<|>=|<= <value> [sec]")
SLEEPING_TREE_ELEMENT_COUNT = 12
CHROMIUM_WINDOW_CLASS = "Chrome_WidgetWin"
MATCH_PREFERENCE = {"edit": 0, "btn": 1, "combo": 2, "item": 3, "menu": 4, "tab": 5, "link": 6}
QUIET_DIALOG_RETRIES = 4
QUIET_DIALOG_RETRY_SECONDS = 0.3
WIN32_CONTROL_ROLES = {"Button": "btn", "Edit": "edit", "ComboBox": "combo", "ComboBoxEx32": "combo", "Static": "text",
                       "ToolbarWindow32": "text"}
FILE_DIALOG_POLL_SECONDS = 0.2
FILE_DIALOG_CLOSE_SECONDS = 5
FOLDER_NAVIGATION_SECONDS = 2
MAX_QUESTION_LENGTH = 300
TITLE_LENGTH_IN_NOTES = 40
FILEPICK_USAGE = "filepick [open|save] <full path>"


class InputRefused(RuntimeError):
    pass


def pinned_handle(session: Session, for_input: bool = True) -> int:
    handle = session.target_window_handle
    if handle == -1:
        # open could not verify its window; never fall through to whatever is in front.
        raise InputRefused("target closed; use focus <window> or target off")
    if handle and (not windows_desktop.user32.IsWindow(handle) or
                   (session.target_pid and windows_desktop.process_of(handle) != session.target_pid)):
        # A closed pin unpins itself, so later commands are not all refused.
        session.target_window_handle = session.target_pid = 0
        if for_input:
            active = windows_desktop.foreground_window()
            raise InputRefused(f"pinned window {handle} closed, so it was unpinned; nothing sent. Active window is now "
                               f"[{active.title[:TITLE_LENGTH_IN_NOTES]}] {active.handle}: retry to use it, or focus <window>")
        session.notes.append(f"(pinned window {handle} closed; unpinned, now using the active window)")
        return 0
    return handle


def front_of_foreground() -> windows_desktop.DesktopWindow:
    foreground = windows_desktop.foreground_window()
    dialogs = windows_desktop.owned_dialogs(foreground.handle)
    return dialogs[0] if dialogs else foreground


def target_window(session: Session) -> windows_desktop.DesktopWindow:
    if pinned := pinned_handle(session):
        window = windows_desktop.bring_target_forward(pinned)
    else:
        window = front_of_foreground()
    control.local.expected = window.handle or 0
    return window


def observed_window(session: Session) -> windows_desktop.DesktopWindow:
    if pinned := pinned_handle(session, for_input=False):
        return windows_desktop.front_window(pinned)
    return front_of_foreground()


def short_title(handle: int) -> str:
    return windows_desktop.read_window_title(handle)[:TITLE_LENGTH_IN_NOTES]


def see_desktop(session: Session, command: Command) -> str:
    window = observed_window(session)
    elements = session.watch.get(window.handle) if session.watch and command.verb == "see" else None
    if elements is None:
        elements = session.desktop_ui.observe_window(window.handle)
    quiet_note = ""
    if not elements and window.is_dialog:
        elements, quiet_note = observe_quiet_dialog(session, window)
    header = window_header(window) + "\n"
    body = session.desktop_snapshots.observe(elements, wants_full=command.verb.endswith("!"))
    return header + body + sleeping_tree_hint(window, elements) + quiet_note + file_dialog_hint(window)


def window_header(window: windows_desktop.DesktopWindow) -> str:
    header = f"[{window.title[:60]}]"
    if window.is_dialog and window.owner:
        header += f" dialog {window.handle} of [{short_title(window.owner) or window.owner}]"
    return header


def observe_quiet_dialog(session: Session, window: windows_desktop.DesktopWindow) -> tuple[list, str]:
    for _ in range(QUIET_DIALOG_RETRIES):
        control.sleep(QUIET_DIALOG_RETRY_SECONDS)
        elements = session.desktop_ui.observe_window(window.handle)
        if elements:
            return elements, ""
    return win32_dialog_elements(window.handle), "\n(UI Automation shows nothing in this dialog; these are its Win32 controls)"


def win32_dialog_elements(handle: int) -> list:
    from quicker.adapters.desktop_ui import ScreenPoint, give_unique_keys, shorten
    from quicker.observation import ObservedElement
    elements = []
    for item in windows_desktop.visible_controls(handle):
        role = WIN32_CONTROL_ROLES.get(item.class_name)
        name = shorten(item.text.replace("&", ""))
        if role is None or (not name and role not in ("edit", "combo")):
            continue
        center = ScreenPoint((item.left + item.right) // 2, (item.top + item.bottom) // 2, expected_name=name)
        key = f"{role}|{name}" if name else f"{role}|{center.x // 8}|{center.y // 8}"
        elements.append(ObservedElement(key, f"{role} {name}".strip(), center))
    return give_unique_keys(elements)


def file_dialog_hint(window: windows_desktop.DesktopWindow) -> str:
    if window.is_dialog and windows_desktop.file_dialog_at(window):
        return "\n(file dialog: filepick <full path> fills and confirms it without keys)"
    return ""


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
        input_device.click_at(int(first), int(command.arguments[1]), button="right" if command.verb == "rclick" else "left", count=click_count(command.verb))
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
    prepare_keyboard(session, command)
    input_device.click_at(point.x, point.y)
    input_device.press_keys("ctrl+a")
    input_device.type_text(text)
    return ""


def read_value(session: Session, command: Command) -> str:
    ref = command.arguments[0]
    if is_browser_ref(ref):
        dom_id = session.page_snapshots.find_target(ref)
        return session.browser.read_value(dom_id)
    return session.desktop_ui.read_text_at(resolve_desktop_point(session, ref))


def prepare_keyboard(session: Session, command: Command) -> str:
    pinned = pinned_handle(session)
    if pinned:
        windows_desktop.bring_target_forward(pinned)
    active = windows_desktop.foreground_window()
    control.local.expected = active.handle or 0
    if pinned and windows_desktop.root_owner(active.handle) != windows_desktop.root_owner(pinned):
        raise InputRefused(f"[{short_title(pinned)}] did not come to the front (active: [{active.title[:TITLE_LENGTH_IN_NOTES]}] "
                           f"{active.handle}); nothing sent")
    blocking = windows_desktop.owned_dialogs(active.handle)
    plain_verb = command.verb.rstrip("!")
    if blocking and not command.verb.endswith("!"):
        dialog = blocking[0]
        file_tip = ", or filepick <path>" if windows_desktop.file_dialog_at(dialog) else ""
        raise InputRefused(f"dialog [{dialog.title[:TITLE_LENGTH_IN_NOTES]}] {dialog.handle} is open in front of "
                           f"[{active.title[:TITLE_LENGTH_IN_NOTES]}], but the keys would land in [{active.title[:TITLE_LENGTH_IN_NOTES]}] "
                           f"behind it; nothing sent. Use focus {dialog.handle} then {plain_verb}{file_tip}; "
                           f"{plain_verb}! sends to the window behind anyway")
    if pinned and active.handle != pinned:
        kind = "dialog" if active.is_dialog else "window"
        return f"(keys went to {kind} [{active.title[:TITLE_LENGTH_IN_NOTES]}] {active.handle} in front of pinned [{short_title(pinned)}])"
    return ""


def type_text(session: Session, command: Command) -> str:
    note = prepare_keyboard(session, command)
    input_device.type_text(command.literal_text())
    return note


def paste_text(session: Session, command: Command) -> str:
    note = prepare_keyboard(session, command)
    clipboard.write_clipboard_text(command.literal_text())
    input_device.press_keys("ctrl+v")
    return note


def press_key(session: Session, command: Command) -> str:
    note = prepare_keyboard(session, command)
    for combination in command.arguments:
        input_device.press_keys(combination)
    return note


def parse_filepick_arguments(arguments: tuple[str, ...]) -> tuple[str, str]:
    words = list(arguments)
    mode = "open"
    if words and words[0].lower() in ("open", "save"):
        if len(words) == 1:
            raise ValueError(FILEPICK_USAGE)
        mode = words.pop(0).lower()
    path = " ".join(words).strip()
    if not path:
        raise ValueError(FILEPICK_USAGE)
    return mode, path


def pick_file(session: Session, command: Command) -> str:
    mode, path_text = parse_filepick_arguments(command.arguments)
    path = session.resolve_path(path_text)
    if mode == "open" and not path.exists():
        raise FileNotFoundError(f"no such file or folder: {path} (filepick save <path> for a new file)")
    if mode == "save" and not path.parent.is_dir():
        raise FileNotFoundError(f"folder does not exist: {path.parent}")
    dialog = wait_for_file_dialog(session)
    where = describe_file_dialog(dialog)
    is_folder = path.is_dir()
    if windows_desktop.fill_file_dialog(dialog, str(path), FOLDER_NAVIGATION_SECONDS if is_folder else FILE_DIALOG_CLOSE_SECONDS):
        return f"picked {path} in {where}; dialog closed"
    if is_folder:
        return f"{where} is still open: it went into folder {path}; filepick a file path to choose a file"
    questions = windows_desktop.owned_dialogs(dialog.window.handle)
    if questions:
        box = questions[0]
        raise RuntimeError(f"{where} is still open and asks [{box.title[:TITLE_LENGTH_IN_NOTES]}] {box.handle}: {read_question(session, box)}. "
                           f"Not answered: decide (ask the user if unsure), then target {box.handle} and press a button")
    left_text = windows_desktop.read_control_text(dialog.name_box)
    raise RuntimeError(f"{where} is still open after {FILE_DIALOG_CLOSE_SECONDS}s; its File name box has {left_text!r}")


def wait_for_file_dialog(session: Session) -> windows_desktop.FileDialog:
    pinned = pinned_handle(session)
    pinned_process = windows_desktop.process_of(pinned) if pinned else 0
    deadline = time.monotonic() + WAIT_TIMEOUT_SECONDS
    while True:
        dialogs = windows_desktop.visible_file_dialogs()
        foreground = windows_desktop.user32.GetForegroundWindow() or 0
        chosen = windows_desktop.pick_file_dialog(dialogs, pinned, pinned_process, foreground)
        if chosen is not None:
            return chosen
        if time.monotonic() >= deadline:
            break
        control.sleep(FILE_DIALOG_POLL_SECONDS)
    if not dialogs:
        raise LookupError(f"no file Open/Save dialog appeared within {WAIT_TIMEOUT_SECONDS}s")
    listed = "; ".join(describe_file_dialog(dialog) for dialog in dialogs)
    if pinned:
        raise LookupError(f"no file dialog belongs to pinned [{short_title(pinned)}]; open ones: {listed}. Use target <id> first")
    raise LookupError(f"several file dialogs are open: {listed}. Use target <id> first")


def describe_file_dialog(dialog: windows_desktop.FileDialog) -> str:
    owner = dialog.owners[0] if dialog.owners else 0
    owner_part = f" of [{short_title(owner) or owner}]" if owner else ""
    return f"[{dialog.window.title[:TITLE_LENGTH_IN_NOTES]}] {dialog.window.handle}{owner_part}"


def read_question(session: Session, box: windows_desktop.DesktopWindow) -> str:
    try:
        text = " | ".join(element.description for element in session.desktop_ui.observe_window(box.handle))
    except (COMError, OSError):
        text = ""
    return text[:MAX_QUESTION_LENGTH] or "(no readable text)"


def scroll(session: Session, command: Command) -> str:
    target_window(session)
    notches = int(command.arguments[0]) if command.arguments else -5
    if len(command.arguments) >= 3:
        input_device.move_to(int(command.arguments[1]), int(command.arguments[2]))
    input_device.scroll_wheel(notches)
    return ""


def drag(session: Session, command: Command) -> str:
    """drag x1 y1 x2 y2 [...] holds the left button along screen points; '/' starts a new stroke."""
    from quicker.verbs.browser_verbs import parse_strokes

    target_window(session)
    strokes = parse_strokes(command.arguments)
    for stroke in strokes:
        input_device.drag_path([(round(x), round(y)) for x, y in stroke])
    return ""


def is_number(text: str) -> bool:
    return text.replace(".", "", 1).isdigit()


def wait_seconds(text: str) -> float:
    return min(MAX_WAIT_SECONDS, float(text))


def quoted_timeout(command: Command) -> tuple[tuple[str, ...], float]:
    """A number after a quoted text is a timeout: wait page "Done" 20. Unquoted, it stays part of the text."""
    arguments = command.arguments
    if len(arguments) >= 3 and is_number(arguments[-1]) and re.search(r"[\"']\s+\d+(\.\d+)?\s*$", command.raw_text):
        return arguments[:-1], wait_seconds(arguments[-1])
    return arguments, WAIT_TIMEOUT_SECONDS


def wait(session: Session, command: Command) -> str:
    if not command.arguments:
        raise ValueError(WAIT_USAGE)
    first, rest = command.arguments[0], command.arguments[1:]
    if first == "still":
        return wait_until_still(session, rest)
    if is_number(first):
        control.sleep(float(first))
        return ""
    if rest[:1] == ("change",) and first in ("page", "screen"):
        options = rest[1:]
        timeout = wait_seconds(options[-1]) if len(options) in (1, 5) and is_number(options[-1]) else CHANGE_TIMEOUT_SECONDS
        if first == "page":
            return f"page changed {session.browser.wait_change(timeout):.0f}ms"
        region = viewed_region(session, options[:4] if len(options) >= 4 else ())
        waited, box = session.screen_vision.wait_change(region, timeout)
        return f"screen changed {waited:.0f}ms; zoom {' '.join(map(str, box))}"
    if first == "value":
        if len(rest) not in (3, 4) or (len(rest) == 4 and not is_number(rest[3])):
            raise ValueError(WAIT_USAGE)
        timeout = wait_seconds(rest[3]) if len(rest) == 4 else WAIT_TIMEOUT_SECONDS
        value = session.browser.wait_value(rest[0], rest[1], rest[2], timeout)
        return f"{rest[0]} = {value[:80]}"
    arguments, timeout = quoted_timeout(command)
    needle = " ".join(arguments[1:]).lower()
    if first == "page" and needle:
        session.browser.wait_text(needle, timeout)
        return ""
    probes = {
        "win": lambda: any(needle in window.title.lower() for window in windows_desktop.list_windows_with_dialogs()),
        "see": lambda: any(needle in element.description.lower() for element in session.desktop_ui.observe_window(target_window(session).handle)),
    }
    if first not in probes:
        raise ValueError(WAIT_USAGE)
    return poll_until(probes[first], f"{first} {needle!r}", timeout)


def probe_safely(probe) -> bool:
    try:
        return bool(probe())
    except (OSError, COMError):
        return False


def poll_until(probe, description: str, timeout: float = WAIT_TIMEOUT_SECONDS) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if probe_safely(probe):
            return ""
        control.sleep(WAIT_POLL_SECONDS)
    raise TimeoutError(f"timed out waiting for {description}")


VERBS = {
    "see": see_desktop, "see!": see_desktop, "click": click, "rclick": click, "dclick": click,
    "fill": fill, "value": read_value, "type": type_text, "paste": paste_text, "key": press_key, "scroll": scroll, "wait": wait,
    "type!": type_text, "paste!": paste_text, "key!": press_key, "filepick": pick_file, "drag": drag,
}
