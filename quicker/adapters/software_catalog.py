import os
import re
import winreg
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PROGID_PATTERN = re.compile(r"^[A-Za-z][\w]*\.[\w.]+$")
APP_PATHS_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
EXECUTION_ALIAS_FOLDER = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps"
SKIPPED_PROTOCOLS = {"http", "https", "ftp", "file", "*"}


@dataclass(frozen=True)
class EntryPoint:
    kind: str
    name: str


@cache
def build_catalog() -> tuple[EntryPoint, ...]:
    entries = [*com_and_protocol_entries(), *app_path_entries(), *command_line_entries()]
    return tuple(sorted(set(entries), key=lambda entry: (entry.kind, entry.name.lower())))


def com_and_protocol_entries() -> list[EntryPoint]:
    entries: list[EntryPoint] = []
    for name in list_subkeys(winreg.HKEY_CLASSES_ROOT, ""):
        if PROGID_PATTERN.match(name) and has_subkey(winreg.HKEY_CLASSES_ROOT, f"{name}\\CLSID"):
            entries.append(EntryPoint("com", name))
        elif name.lower() not in SKIPPED_PROTOCOLS and has_value(winreg.HKEY_CLASSES_ROOT, name, "URL Protocol"):
            entries.append(EntryPoint("url", f"{name}:"))
    return entries


def app_path_entries() -> list[EntryPoint]:
    names = list_subkeys(winreg.HKEY_LOCAL_MACHINE, APP_PATHS_KEY) + list_subkeys(winreg.HKEY_CURRENT_USER, APP_PATHS_KEY)
    return [EntryPoint("app", name) for name in names]


def command_line_entries() -> list[EntryPoint]:
    folders = [Path(folder) for folder in os.environ.get("PATH", "").split(os.pathsep) if folder] + [EXECUTION_ALIAS_FOLDER]
    entries: list[EntryPoint] = []
    for folder in folders:
        if folder.is_dir():
            entries += [EntryPoint("cli", file.stem) for file in folder.glob("*.exe")]
    return entries


def list_subkeys(root: int, path: str) -> list[str]:
    try:
        with winreg.OpenKey(root, path) as key:
            return [winreg.EnumKey(key, index) for index in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def has_subkey(root: int, path: str) -> bool:
    try:
        winreg.OpenKey(root, path).Close()
        return True
    except OSError:
        return False


def has_value(root: int, path: str, value_name: str) -> bool:
    try:
        with winreg.OpenKey(root, path) as key:
            winreg.QueryValueEx(key, value_name)
            return True
    except OSError:
        return False


def search_catalog(words: list[str], limit: int) -> list[EntryPoint]:
    lowered = [word.lower() for word in words]
    kinds = {"com", "url", "app", "cli"}
    wanted_kinds = {word for word in lowered if word in kinds}
    terms = [word for word in lowered if word not in kinds]
    matches = [entry for entry in build_catalog()
               if (not wanted_kinds or entry.kind in wanted_kinds) and all(term in entry.name.lower() for term in terms)]
    return matches[:limit]
