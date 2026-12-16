import json
from functools import cached_property
from pathlib import Path

from quicker.adapters.shell_session import PersistentPowerShell
from quicker.observation import OutputBudget, SnapshotStore

QUICKER_HOME = Path.home() / ".quicker"
MACROS_FILE = QUICKER_HOME / "macros.json"
DESKTOP_REF_PREFIX = ""
BROWSER_REF_PREFIX = "w"
OCR_REF_PREFIX = "o"
BOX_REF_PREFIX = "v"


class Session:
    def __init__(self) -> None:
        self.working_directory = Path.cwd()
        self.powershell = PersistentPowerShell()
        self.budget = OutputBudget()
        self.desktop_snapshots = SnapshotStore(DESKTOP_REF_PREFIX)
        self.page_snapshots = SnapshotStore(BROWSER_REF_PREFIX)
        self.ocr_snapshots = SnapshotStore(OCR_REF_PREFIX)
        self.box_snapshots = SnapshotStore(BOX_REF_PREFIX)
        self.page_document_id = ""
        self.target_window_handle = 0
        self.target_pid = 0
        self.watch = None
        self.notes: list[str] = []
        self.macros: dict[str, str] = load_macros()
        self.reflexes: dict[str, str] = {}

    @cached_property
    def desktop_ui(self):
        from quicker.adapters.desktop_ui import DesktopUserInterface
        return DesktopUserInterface()

    @cached_property
    def browser(self):
        from quicker.adapters.browser import Browser
        return Browser()

    @cached_property
    def screen_vision(self):
        from quicker.screen_vision import ScreenVision
        return ScreenVision(QUICKER_HOME / "screens")

    @cached_property
    def text_reader(self):
        from quicker.adapters.screen_text import ScreenTextReader
        return ScreenTextReader()

    def resolve_path(self, text: str) -> Path:
        path = Path(text).expanduser()
        return path if path.is_absolute() else (self.working_directory / path).resolve()

    def save_macro(self, name: str, script: str) -> None:
        self.macros[name] = script
        QUICKER_HOME.mkdir(parents=True, exist_ok=True)
        MACROS_FILE.write_text(json.dumps(self.macros, indent=1), encoding="utf-8")


def load_macros() -> dict[str, str]:
    if not MACROS_FILE.exists():
        return {}
    return json.loads(MACROS_FILE.read_text(encoding="utf-8"))


def is_browser_ref(ref: str) -> bool:
    return ref.startswith(BROWSER_REF_PREFIX) and ref[len(BROWSER_REF_PREFIX):].isdigit()
