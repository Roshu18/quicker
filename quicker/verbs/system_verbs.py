import fnmatch
import os
import time
from pathlib import Path
import psutil

from quicker import control

from quicker.adapters import windows_desktop
from quicker.adapters.shell_session import run_command_prompt
from quicker.script_parser import Command
from quicker.session import Session

DEFAULT_READ_LINE_COUNT = 200
MAX_FIND_RESULTS = 100
SKIPPED_DIRECTORIES = {".git", "node_modules", "__pycache__", ".venv", "venv"}
OWNER_TITLE_LENGTH = 40
FOCUS_CHECK_SECONDS = 0.5
FOCUS_CHECK_POLL_SECONDS = 0.05


def run_powershell(session: Session, command: Command) -> str:
    working_directory = str(session.working_directory).replace("'", "''")
    return session.powershell.run(f"Set-Location -LiteralPath '{working_directory}'; {command.rest_after_verb()}")


def run_command_prompt_verb(session: Session, command: Command) -> str:
    return run_command_prompt(command.rest_after_verb(), session.working_directory)


def change_directory(session: Session, command: Command) -> str:
    target = session.resolve_path(command.rest_after_verb() or "~")
    if not target.is_dir():
        raise NotADirectoryError(f"not a folder: {target}")
    session.working_directory = target
    return ""


def print_directory(session: Session, _: Command) -> str:
    return str(session.working_directory)


def list_directory(session: Session, command: Command) -> str:
    folder = session.resolve_path(command.rest_after_verb() or ".")
    entries = sorted(folder.iterdir(), key=lambda entry: (not entry.is_dir(), entry.name.lower()))
    return "\n".join(entry.name + ("/" if entry.is_dir() else f" {entry.stat().st_size}") for entry in entries)


def read_file(session: Session, command: Command) -> str:
    path = session.resolve_path(command.arguments[0])
    first_line = int(command.arguments[1]) if len(command.arguments) > 1 else 1
    line_count = int(command.arguments[2]) if len(command.arguments) > 2 else DEFAULT_READ_LINE_COUNT
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    selected = lines[first_line - 1:first_line - 1 + line_count]
    tail = f"\n…({len(lines)} lines total)" if first_line - 1 + line_count < len(lines) else ""
    return "\n".join(f"{first_line + offset}:{line}" for offset, line in enumerate(selected)) + tail


def write_file(session: Session, command: Command) -> str:
    path = session.resolve_path(command.arguments[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    text = " ".join(command.arguments[1:])
    path.write_text(text, encoding="utf-8")
    return ""


def find_files(session: Session, command: Command) -> str:
    pattern = command.arguments[0]
    root = session.resolve_path(command.arguments[1] if len(command.arguments) > 1 else ".")
    matches: list[str] = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = [name for name in subfolders if name not in SKIPPED_DIRECTORIES]
        matches += [os.path.relpath(os.path.join(folder, name), root) for name in fnmatch.filter(files, pattern)]
        if len(matches) >= MAX_FIND_RESULTS:
            return "\n".join(matches[:MAX_FIND_RESULTS]) + "\n…(more)"
    return "\n".join(matches) or "(none)"


def pin(session, window):
    session.target_window_handle = window.handle
    session.target_pid = windows_desktop.process_of(window.handle)


def executable_name(window):
    try:
        return Path(psutil.Process(windows_desktop.process_of(window.handle)).name()).stem.casefold()
    except (psutil.Error, OSError):
        return ""


def start_app_id(name: str) -> str:
    """AppID of the Start menu app whose name matches best: exact, then prefix, then contains."""
    import json
    import subprocess

    try:
        raw = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
        apps = json.loads(raw or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    apps = [apps] if isinstance(apps, dict) else apps
    needle = name.casefold().strip()
    for test in (lambda n: n == needle, lambda n: n.startswith(needle), lambda n: needle in n):
        found = [a for a in apps if isinstance(a, dict) and test(str(a.get("Name", "")).casefold())]
        if found:
            return str(found[0].get("AppID", ""))
    return ""


def open_anything(session: Session, command: Command) -> str:
    target = " ".join(command.arguments)
    if not target:
        raise ValueError("open <app|file|url>")
    before = {w.handle: w.title for w in windows_desktop.list_windows()}
    name = Path(target)
    app = not name.suffix or name.suffix.lower() == ".exe"
    url = target.lower().startswith(("https://", "http://"))
    if url:
        app = False
    # An unresolved launch must never fall through to the previous window.
    session.target_window_handle, session.target_pid = -1, 0
    try:
        windows_desktop.open_target(target)
    except FileNotFoundError:
        # Display names such as "calculator" are Start menu apps, not files on the PATH.
        app_id = start_app_id(target) if app and not any(c in target for c in "\\/:") else ""
        if not app_id:
            raise
        windows_desktop.open_target("shell:AppsFolder\\" + app_id)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        control.sleep(.045)
        candidates, fresh = [], []
        for window in windows_desktop.list_windows():
            if before.get(window.handle) == window.title:
                continue
            if not windows_desktop.is_shown(window.handle):
                continue
            if window.handle not in before:
                fresh.append(window)
            if app:
                matches = executable_name(window) == name.stem.casefold()
            elif url:
                matches = executable_name(window) in {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi"}
            else:
                matches = bool(name.stem) and name.stem.casefold() in window.title.casefold()
            if matches:
                candidates.append(window)
        # Launchers such as calc.exe hand off to another process (CalculatorApp in ApplicationFrameHost),
        # so the executable name never matches. Accept one brand-new window that already has the focus.
        if app and not candidates and len(fresh) == 1 and windows_desktop.foreground_window().handle == fresh[0].handle:
            candidates = fresh
        if len(candidates) > 1:
            break
        if candidates:
            window = candidates[0]
            control.idle()
            if windows_desktop.foreground_window().handle != window.handle:
                windows_desktop.focus_window(window)
            if came_to_front(window.handle):
                control.sleep(.06)
                if windows_desktop.foreground_window().handle == window.handle:
                    pin(session, window)
                    return f"focused {window.handle} [{window.title[:60]}]"
    raise RuntimeError("launched but could not verify a unique foreground window; use wins and focus <id> before input")


def list_windows(_: Session, command: Command) -> str:
    active = windows_desktop.foreground_window().handle
    windows = windows_desktop.list_windows_with_dialogs()
    titles = {window.handle: window.title for window in windows}
    verbose = command.verb.endswith("!")
    return "\n".join(describe_listed_window(window, active, titles, verbose) for window in windows)


def describe_listed_window(window: windows_desktop.DesktopWindow, active: int, titles: dict[int, str], verbose: bool) -> str:
    line = f"{'*' if window.handle == active else ' '}{window.handle} {(window.title or '(untitled)')[:70]}"
    if window.owner:
        owner_title = titles.get(window.owner) or windows_desktop.read_window_title(window.owner)
        kind = ("file dialog" if windows_desktop.file_dialog_at(window) else "dialog") if window.is_dialog else "owned"
        owner_part = f"{window.owner} {owner_title[:OWNER_TITLE_LENGTH]}".rstrip()
        line += f"  [{kind} of {owner_part}]"
    if verbose:
        disabled = "" if windows_desktop.user32.IsWindowEnabled(window.handle) else " disabled"
        line += f"  <{window.class_name}{disabled}>"
    return line


def focus_window(session: Session, command: Command) -> str:
    window = windows_desktop.find_window(" ".join(command.arguments))
    pin(session, window)
    front = windows_desktop.front_window(window.handle)
    windows_desktop.focus_window(front)
    notes = []
    if front.handle != window.handle and front.is_dialog:
        notes.append(f"focused dialog [{front.title[:OWNER_TITLE_LENGTH]}] {front.handle}, open in front of [{window.title[:OWNER_TITLE_LENGTH]}]")
    if not came_to_front(window.handle):
        active = windows_desktop.foreground_window()
        notes.append(f"warning: [{window.title[:OWNER_TITLE_LENGTH]}] did not come to the front "
                     f"(active: [{active.title[:OWNER_TITLE_LENGTH]}] {active.handle})")
    return "\n".join(notes)


def came_to_front(handle: int) -> bool:
    deadline = time.monotonic() + FOCUS_CHECK_SECONDS
    while True:
        if windows_desktop.root_owner(windows_desktop.user32.GetForegroundWindow()) == windows_desktop.root_owner(handle):
            return True
        if time.monotonic() >= deadline:
            return False
        control.sleep(FOCUS_CHECK_POLL_SECONDS)


def pin_target_window(session: Session, command: Command) -> str:
    if command.arguments == ("off",):
        session.target_window_handle = session.target_pid = 0
        return "unpinned"
    window = windows_desktop.find_window(" ".join(command.arguments))
    pin(session, window)
    dialogs = windows_desktop.owned_dialogs(window.handle)
    if dialogs:
        return f"(dialog [{dialogs[0].title[:OWNER_TITLE_LENGTH]}] {dialogs[0].handle} is open in front of it)"
    return ""


VERBS = {
    "ps": run_powershell, "sh": run_command_prompt_verb, "cd": change_directory, "pwd": print_directory,
    "ls": list_directory, "read": read_file, "write": write_file, "find": find_files,
    "open": open_anything, "wins": list_windows, "wins!": list_windows, "focus": focus_window, "target": pin_target_window,
}
