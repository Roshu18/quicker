from quicker import control

from quicker.script_parser import Command
from quicker.session import Session

MAX_TITLE_LENGTH = 60
APP_WAKE_SECONDS = 1.0


def go_to_url(session: Session, command: Command) -> str:
    session.browser.go_to(command.rest_after_verb())
    return observe_page(session, wants_full=True)


def see_page(session: Session, command: Command) -> str:
    return observe_page(session, wants_full=command.verb.endswith("!"))


def observe_page(session: Session, wants_full: bool) -> str:
    session.browser.ensure_visible_target()
    observation = session.browser.observe_page()
    is_new_document = observation.document_id != session.page_document_id
    if is_new_document:
        session.page_snapshots.reset()
        session.page_document_id = observation.document_id
    body = session.page_snapshots.observe(observation.elements, wants_full=wants_full or is_new_document)
    return f"[{observation.title[:MAX_TITLE_LENGTH]}]\n{body}" if is_new_document or wants_full else body


def read_page_text(session: Session, _: Command) -> str:
    return "\n".join(line for line in session.browser.read_text().splitlines() if line.strip())


def run_javascript(session: Session, command: Command) -> str:
    value = session.browser.evaluate(command.rest_after_verb())
    return "" if value is None else str(value)


def press_browser_key(session: Session, command: Command) -> str:
    for key_name in command.arguments:
        session.browser.press_key(key_name)
    return ""


def type_into_page(session: Session, command: Command) -> str:
    session.browser.insert_text(command.literal_text())
    return ""


def parse_strokes(tokens) -> list[list[tuple[float, float]]]:
    """'x y x y / x y x y' -> strokes of points. '/' lifts the pen. One point makes a dot."""
    strokes, current = [], []
    for token in list(tokens) + ["/"]:
        if token == "/":
            numbers = current
            if numbers:
                if len(numbers) % 2:
                    raise ValueError("each point needs x and y")
                points = [(numbers[i], numbers[i + 1]) for i in range(0, len(numbers), 2)]
                strokes.append(points if len(points) > 1 else points * 2)
            current = []
            continue
        for part in token.replace(",", " ").split():
            current.append(float(part))
    if not strokes:
        raise ValueError("give points: x y x y / x y ...")
    return strokes


def draw_on_page(session: Session, command: Command) -> str:
    if len(command.arguments) < 3:
        raise ValueError('wdraw <css selector> x y x y [/ x y ...]  (0-1000 across the element)')
    selector, strokes = command.arguments[0], parse_strokes(command.arguments[1:])
    session.browser.draw(selector, strokes)
    return f"drew {len(strokes)} stroke{'s' * (len(strokes) != 1)}"


def capture_page_element(session: Session, command: Command) -> str:
    if not command.arguments:
        raise ValueError("wshot <css selector> [width]")
    folder = control.HOME / "screens"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "element.jpg"
    width = int(command.arguments[1]) if len(command.arguments) > 1 else 480
    w, h = session.browser.capture_element(command.arguments[0], path, width)
    return f"{path} {w}x{h} ~{max(1, w * h // 750)}tok"


def go_back(session: Session, _: Command) -> str:
    # Navigate through DevTools: evaluating history.back() fails when the page unloads mid-reply.
    browser = session.browser
    history = browser.call("Page.getNavigationHistory")
    index = history.get("currentIndex", 0)
    if index < 1:
        raise ValueError("no earlier page in this tab")
    browser.call("Page.navigateToHistoryEntry", {"entryId": history["entries"][index - 1]["id"]})
    browser.wait_until_loaded()
    return ""


def attach_to_app(session: Session, command: Command) -> str:
    from quicker.adapters import app_attach, windows_desktop
    from quicker.adapters.browser import Browser
    wants_restart = command.arguments[-1].lower() == "restart"
    title = " ".join(command.arguments[:-1] if wants_restart else command.arguments)
    main_process = app_attach.main_process_for_window(windows_desktop.find_window(title).handle)
    port = app_attach.existing_devtools_port(main_process)
    if port is None and not wants_restart:
        return (f"{main_process.name()} has no DevTools port open. Run: attach {title} restart "
                "(closes and reopens the app with a debug port; unsaved work in it may be lost)")
    if port is None:
        port = app_attach.restart_with_devtools(main_process)
    window_title = title
    session.__dict__["browser"] = Browser(port=port, can_launch=False,
                                          visible_titles=lambda: session.desktop_ui.visible_titles(windows_desktop.find_window(window_title).handle))
    windows_desktop.focus_window(windows_desktop.find_window(title))
    control.sleep(APP_WAKE_SECONDS)
    session.page_snapshots.reset()
    session.page_document_id = ""
    return f"attached to {main_process.name()} on port {port}\n" + observe_page(session, wants_full=True)


def detach_from_app(session: Session, _: Command) -> str:
    session.__dict__.pop("browser", None)
    session.page_snapshots.reset()
    session.page_document_id = ""
    return ""


VERBS = {"attach": attach_to_app, "detach": detach_from_app, 
    "web": go_to_url, "page": see_page, "page!": see_page, "text": read_page_text, "js": run_javascript,
    "wkey": press_browser_key, "wtype": type_into_page, "back": go_back, "wdraw": draw_on_page, "wshot": capture_page_element,
}
