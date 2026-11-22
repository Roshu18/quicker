import fnmatch
import os

from quicker.adapters import windows_desktop
from quicker.adapters.shell_session import run_command_prompt
from quicker.script_parser import Command
from quicker.session import Session

DEFAULT_READ_LINE_COUNT = 200
MAX_FIND_RESULTS = 100
SKIPPED_DIRECTORIES = {".git", "node_modules", "__pycache__", ".venv", "venv"}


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


def open_anything(_: Session, command: Command) -> str:
    windows_desktop.open_target(command.rest_after_verb())
    return ""


def list_windows(_: Session, __: Command) -> str:
    active = windows_desktop.foreground_window().handle
    return "\n".join(f"{'*' if window.handle == active else ' '}{window.handle} {window.title[:70]}" for window in windows_desktop.list_windows())


def focus_window(session: Session, command: Command) -> str:
    window = windows_desktop.find_window(command.rest_after_verb())
    session.target_window_handle = window.handle
    windows_desktop.focus_window(windows_desktop.last_active_popup(window.handle))
    return ""


def pin_target_window(session: Session, command: Command) -> str:
    session.target_window_handle = windows_desktop.find_window(command.rest_after_verb()).handle
    return ""


VERBS = {
    "ps": run_powershell, "sh": run_command_prompt_verb, "cd": change_directory, "pwd": print_directory,
    "ls": list_directory, "read": read_file, "write": write_file, "find": find_files,
    "open": open_anything, "wins": list_windows, "focus": focus_window, "target": pin_target_window,
}
