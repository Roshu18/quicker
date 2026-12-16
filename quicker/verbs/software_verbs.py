from comtypes import COMError

from quicker.adapters import control_patterns
from quicker.adapters.com_objects import create_object, list_members
from quicker.adapters.software_catalog import search_catalog
from quicker.script_parser import Command
from quicker.session import Session
from quicker.verbs.screen_verbs import match_rank, observed_window

MAX_CATALOG_RESULTS = 40


def search_entry_points(_: Session, command: Command) -> str:
    if not command.arguments:
        raise ValueError("apis <words> [com|url|app|cli]  e.g. apis excel com")
    matches = search_catalog(list(command.arguments), MAX_CATALOG_RESULTS)
    return "\n".join(f"{entry.kind} {entry.name}" for entry in matches) or "(none)"


def describe_com_members(_: Session, command: Command) -> str:
    prog_id = command.arguments[0]
    name_filter = command.arguments[1] if len(command.arguments) > 1 else ""
    com_object = create_object(prog_id)
    try:
        return "\n".join(list_members(com_object, name_filter)) or "(no matching members)"
    finally:
        quit_if_application(com_object)


def quit_if_application(com_object) -> None:
    # comtypes raises NameError for a member the object lacks (WScript.Shell has no Quit).
    try:
        com_object.Quit()
    except (AttributeError, NameError, COMError):
        return


def live_element(session: Session, ref_or_text: str):
    window = observed_window(session)
    point = background_point(session, window.handle, ref_or_text)
    return control_patterns.find_live_element(session.desktop_ui.client, window.handle, point)


def background_point(session: Session, window_handle: int, ref_or_text: str):
    if session.desktop_snapshots.has_ref(ref_or_text):
        return session.desktop_snapshots.find_target(ref_or_text)
    needle = ref_or_text.lower()
    matches = [element for element in session.desktop_ui.observe_window(window_handle) if needle in element.description.lower()]
    if not matches:
        raise LookupError(f"nothing named {ref_or_text!r}; try see")
    return min(matches, key=lambda element: match_rank(element.description, needle)).target


def press(session: Session, command: Command) -> str:
    # A control name may be several words: press Open history flyout.
    control_patterns.press_element(live_element(session, " ".join(command.arguments).strip('"')))
    return ""


def set_value(session: Session, command: Command) -> str:
    control_patterns.set_element_value(live_element(session, command.arguments[0]), " ".join(command.arguments[1:]))
    return ""


def reveal(session: Session, command: Command) -> str:
    from quicker.adapters.desktop_ui import automation
    from quicker.adapters.virtualized_items import reveal_item
    name = reveal_item(session.desktop_ui.client, automation, observed_window(session).handle, command.rest_after_verb().strip('"'))
    return f"revealed {name}"


VERBS = {"reveal": reveal, "apis": search_entry_points, "members": describe_com_members, "press": press, "set": set_value}
