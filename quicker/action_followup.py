from quicker import control
import time
from enum import Enum

from quicker.script_parser import Command
from quicker.session import Session, is_browser_ref
from quicker.verbs import browser_verbs, screen_verbs, vision_verbs

DESKTOP_ACTION_VERBS = {"iclick", "click", "rclick", "dclick", "fill", "type", "paste", "key", "scroll", "type!", "paste!", "key!"}
BROWSER_ACTION_VERBS = {"wtype", "wkey", "back"}
BACKGROUND_ACTION_VERBS = {"press", "set", "reveal", "filepick"}
TREE_SETTLE_POLL_SECONDS = 0.05
TREE_SETTLE_MAXIMUM_SECONDS = 1.5


class Surface(Enum):
    NONE = "none"
    DESKTOP = "desktop"
    PAGE = "page"
    BACKGROUND = "background"


def surface_acted_on(command: Command) -> Surface:
    if command.verb in BROWSER_ACTION_VERBS:
        return Surface.PAGE
    if command.verb in BACKGROUND_ACTION_VERBS:
        return Surface.BACKGROUND
    if command.verb not in DESKTOP_ACTION_VERBS:
        return Surface.NONE
    has_browser_ref = bool(command.arguments) and is_browser_ref(command.arguments[0])
    return Surface.PAGE if has_browser_ref else Surface.DESKTOP


def settle(session: Session, surface: Surface) -> None:
    if surface is Surface.PAGE:
        session.browser.settle()
    elif surface is Surface.DESKTOP:
        session.screen_vision.settle(vision_verbs.viewed_region(session, ()))
    elif surface is Surface.BACKGROUND:
        settle_ui_tree(session)


def settle_ui_tree(session: Session) -> None:
    window_handle = screen_verbs.observed_window(session).handle
    previous = describe_tree(session, window_handle)
    deadline = time.monotonic() + TREE_SETTLE_MAXIMUM_SECONDS
    while time.monotonic() < deadline:
        control.sleep(TREE_SETTLE_POLL_SECONDS)
        current = describe_tree(session, window_handle)
        if current == previous:
            return
        previous = current


def describe_tree(session: Session, window_handle: int) -> list[str]:
    return [element.description for element in session.desktop_ui.observe_window(window_handle)]


def look_after(session: Session, surface: Surface) -> str:
    if surface is Surface.PAGE:
        return "after: " + browser_verbs.observe_page(session, wants_full=False)
    return "after: " + screen_verbs.see_desktop(session, Command("see", (), "see"))
