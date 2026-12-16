from quicker import control
import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass

SW_RESTORE = 9
TITLE_BUFFER_LENGTH = 512
GA_ROOTOWNER = 3
GW_OWNER = 4
VK_F24 = 0x87
KEYEVENTF_KEYUP = 0x0002
DIALOG_CLASS = "#32770"
DWMWA_CLOAKED = 14
MAX_OWNER_CHAIN = 16
WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_COMMAND = 0x0111
IDOK = 1
SMTO_ABORTIFHUNG = 0x0002
MESSAGE_TIMEOUT_MILLISECONDS = 3000
MAX_CONTROL_TEXT = 4096
FILE_NAME_COMBO_ID = 0x47C  # cmb13: File name box of Explorer-style dialogs and Vista+ Open dialogs
FILE_NAME_EDIT_ID = 0x480  # edt1: File name box of Windows 3.1-style dialogs
NAME_SETTLE_SECONDS = 0.3
CLOSE_POLL_SECONDS = 0.1

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.restype = wintypes.HWND
user32.GetLastActivePopup.restype = wintypes.HWND
user32.GetWindow.restype = wintypes.HWND
user32.GetParent.restype = wintypes.HWND
user32.GetDlgItem.restype = wintypes.HWND
user32.FindWindowExW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.SendMessageTimeoutW.restype = wintypes.LPARAM
user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
                                       ctypes.POINTER(ctypes.c_size_t)]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
EnumWindowsCallback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


@dataclass(frozen=True)
class DesktopWindow:
    handle: int
    title: str
    owner: int = 0
    class_name: str = ""

    @property
    def is_dialog(self) -> bool:
        return self.class_name == DIALOG_CLASS


@dataclass(frozen=True)
class FileDialog:
    window: DesktopWindow
    name_box: int
    ok_button: int
    owners: tuple[int, ...] = ()
    process_id: int = 0


@dataclass(frozen=True)
class ChildControl:
    class_name: str
    text: str
    left: int
    top: int
    right: int
    bottom: int


def list_windows() -> list[DesktopWindow]:
    windows: list[DesktopWindow] = []

    def collect(handle: int, _: int) -> bool:
        title = read_window_title(handle)
        if title and user32.IsWindowVisible(handle) and not user32.GetWindow(handle, 4):
            windows.append(DesktopWindow(handle=handle, title=title))
        return True

    user32.EnumWindows(EnumWindowsCallback(collect), 0)
    return windows


def list_windows_with_dialogs() -> list[DesktopWindow]:
    windows: list[DesktopWindow] = []

    def collect(handle: int, _: int) -> bool:
        if not user32.IsWindowVisible(handle):
            return True
        title, owner = read_window_title(handle), window_owner(handle)
        if not owner and title:
            windows.append(DesktopWindow(handle, title, 0, window_class(handle)))
        elif owner:
            class_name = window_class(handle)
            if (title or class_name == DIALOG_CLASS) and is_shown(handle):
                windows.append(DesktopWindow(handle, title, owner, class_name))
        return True

    user32.EnumWindows(EnumWindowsCallback(collect), 0)
    return windows


def read_window_title(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(TITLE_BUFFER_LENGTH)
    user32.GetWindowTextW(handle, buffer, TITLE_BUFFER_LENGTH)
    return buffer.value


def describe_window(handle: int) -> DesktopWindow:
    return DesktopWindow(handle=handle, title=read_window_title(handle), owner=window_owner(handle) if handle else 0,
                         class_name=window_class(handle) if handle else "")


def foreground_window() -> DesktopWindow:
    return describe_window(user32.GetForegroundWindow())


def find_window(query: str) -> DesktopWindow:
    window = best_window_match(list_windows_with_dialogs(), query)
    if window is None:
        raise LookupError(f"no window matching {query!r}")
    return window


def best_window_match(windows: list[DesktopWindow], query: str) -> DesktopWindow | None:
    for window in windows:
        if str(window.handle) == query:
            return window
    lowered = query.lower()
    if not lowered:
        return next((window for window in windows if not window.owner), None)
    matches = [(position, window) for position, window in enumerate(windows) if lowered in window.title.lower()]
    if not matches:
        return None
    return min(matches, key=lambda match: (match[1].title.lower() != lowered, bool(match[1].owner), match[0]))[1]


def focus_window(window: DesktopWindow) -> None:
    if user32.IsIconic(window.handle):
        user32.ShowWindow(window.handle, SW_RESTORE)
    foreground_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    own_thread = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(own_thread, foreground_thread, True)
    try:
        user32.BringWindowToTop(window.handle)
        user32.SetForegroundWindow(window.handle)
    finally:
        user32.AttachThreadInput(own_thread, foreground_thread, False)
    if root_owner(user32.GetForegroundWindow()) != root_owner(window.handle):
        send_unused_key()
        user32.SetForegroundWindow(window.handle)


def send_unused_key() -> None:
    user32.keybd_event(VK_F24, 0, 0, 0)
    user32.keybd_event(VK_F24, 0, KEYEVENTF_KEYUP, 0)


def open_target(target: str) -> None:
    os.startfile(target)


def root_owner(handle: int) -> int:
    return user32.GetAncestor(handle, GA_ROOTOWNER)


def window_owner(handle: int) -> int:
    return user32.GetWindow(handle, GW_OWNER) or 0


def owner_chain(handle: int) -> tuple[int, ...]:
    chain: list[int] = []
    owner = window_owner(handle)
    while owner and owner not in chain and len(chain) < MAX_OWNER_CHAIN:
        chain.append(owner)
        owner = window_owner(owner)
    return tuple(chain)


def process_of(handle: int) -> int:
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(process_id))
    return process_id.value


def is_cloaked(handle: int) -> bool:
    cloaked = wintypes.DWORD()
    result = dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return result == 0 and cloaked.value != 0


def has_area(handle: int) -> bool:
    rectangle = wintypes.RECT()
    return bool(user32.GetWindowRect(handle, ctypes.byref(rectangle))) and rectangle.right > rectangle.left and rectangle.bottom > rectangle.top


def is_shown(handle: int) -> bool:
    return bool(user32.IsWindowVisible(handle)) and has_area(handle) and not is_cloaked(handle)


def owned_dialogs(handle: int) -> list[DesktopWindow]:
    if not handle:
        return []
    dialogs: list[DesktopWindow] = []

    def collect(candidate: int, _: int) -> bool:
        if candidate != handle and user32.IsWindowVisible(candidate) and window_class(candidate) == DIALOG_CLASS:
            chain = owner_chain(candidate)
            if handle in chain and is_shown(candidate):
                dialogs.append(DesktopWindow(candidate, read_window_title(candidate), chain[0], DIALOG_CLASS))
        return True

    user32.EnumWindows(EnumWindowsCallback(collect), 0)
    return dialogs


def last_active_popup(handle: int) -> DesktopWindow:
    popup = user32.GetLastActivePopup(handle) or handle
    return describe_window(popup)


def front_window(handle: int) -> DesktopWindow:
    dialogs = owned_dialogs(handle)
    return dialogs[0] if dialogs else last_active_popup(handle)


def bring_target_forward(target_handle: int) -> DesktopWindow:
    window = front_window(target_handle)
    if root_owner(user32.GetForegroundWindow()) != root_owner(target_handle):
        focus_window(window)
    return window


def window_class(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(TITLE_BUFFER_LENGTH)
    user32.GetClassNameW(handle, buffer, TITLE_BUFFER_LENGTH)
    return buffer.value


def child_windows(handle: int) -> list[int]:
    children: list[int] = []

    def collect(child: int, _: int) -> bool:
        children.append(child)
        return True

    user32.EnumChildWindows(handle, EnumWindowsCallback(collect), 0)
    return children


def send_control_text(handle: int, text: str) -> bool:
    buffer = ctypes.create_unicode_buffer(text)
    result = ctypes.c_size_t()
    sent = user32.SendMessageTimeoutW(handle, WM_SETTEXT, 0, ctypes.cast(buffer, ctypes.c_void_p), SMTO_ABORTIFHUNG,
                                      MESSAGE_TIMEOUT_MILLISECONDS, ctypes.byref(result))
    return bool(sent) and bool(result.value)


def read_control_text(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(MAX_CONTROL_TEXT)
    result = ctypes.c_size_t()
    sent = user32.SendMessageTimeoutW(handle, WM_GETTEXT, MAX_CONTROL_TEXT, ctypes.cast(buffer, ctypes.c_void_p), SMTO_ABORTIFHUNG,
                                      MESSAGE_TIMEOUT_MILLISECONDS, ctypes.byref(result))
    return buffer.value if sent else ""


def visible_controls(handle: int) -> list[ChildControl]:
    controls: list[ChildControl] = []
    for child in child_windows(handle):
        rectangle = wintypes.RECT()
        if not user32.IsWindowVisible(child) or not user32.GetWindowRect(child, ctypes.byref(rectangle)):
            continue
        if rectangle.right > rectangle.left and rectangle.bottom > rectangle.top:
            controls.append(ChildControl(window_class(child), read_control_text(child), rectangle.left, rectangle.top,
                                         rectangle.right, rectangle.bottom))
    return controls


def edit_inside(handle: int) -> int:
    class_name = window_class(handle)
    if class_name == "Edit":
        return handle
    if class_name in ("ComboBoxEx32", "ComboBox"):
        inner = user32.FindWindowExW(handle, None, "ComboBox" if class_name == "ComboBoxEx32" else "Edit", None) or 0
        return edit_inside(inner) if inner else 0
    return 0


def file_name_box(dialog_handle: int) -> int:
    combo = user32.GetDlgItem(dialog_handle, FILE_NAME_COMBO_ID) or 0
    if combo and (box := edit_inside(combo)):
        return box
    old_style_box = user32.GetDlgItem(dialog_handle, FILE_NAME_EDIT_ID) or 0
    if old_style_box and window_class(old_style_box) == "Edit":
        return old_style_box
    for child in child_windows(dialog_handle):  # Vista+ Save dialog: DirectUIHWND > FloatNotifySink > ComboBox > Edit
        parent = user32.GetParent(child) or 0
        if (window_class(child) == "Edit" and user32.IsWindowVisible(child) and window_class(parent) == "ComboBox"
                and window_class(user32.GetParent(parent) or 0) == "FloatNotifySink"):
            return child
    return 0


def file_dialog_at(window: DesktopWindow) -> FileDialog | None:
    if window.class_name != DIALOG_CLASS:
        return None
    ok_button = user32.GetDlgItem(window.handle, IDOK) or 0
    if not ok_button or window_class(ok_button) != "Button":
        return None
    name_box = file_name_box(window.handle)
    if not name_box:
        return None
    return FileDialog(window, name_box, ok_button, owner_chain(window.handle), process_of(window.handle))


def visible_file_dialogs() -> list[FileDialog]:
    found = (file_dialog_at(window) for window in list_windows_with_dialogs() if window.is_dialog)
    return [dialog for dialog in found if dialog]


def pick_file_dialog(dialogs: list[FileDialog], pinned: int, pinned_process: int, foreground: int) -> FileDialog | None:
    if pinned:
        family = [dialog for dialog in dialogs if dialog.window.handle == pinned or pinned in dialog.owners
                  or (pinned_process and dialog.process_id == pinned_process)]
        return min(family, key=lambda dialog: (dialog.window.handle != pinned, pinned not in dialog.owners)) if family else None
    related = [dialog for dialog in dialogs if foreground and (dialog.window.handle == foreground or foreground in dialog.owners)]
    if related:
        return related[0]
    return dialogs[0] if len(dialogs) == 1 else None


def fill_file_dialog(dialog: FileDialog, path: str, close_seconds: float) -> bool:
    if not send_control_text(dialog.name_box, path) or read_control_text(dialog.name_box) != path:
        raise OSError("the File name box did not take the path (is the app hung or running as administrator?)")
    control.sleep(NAME_SETTLE_SECONDS)
    user32.PostMessageW(dialog.window.handle, WM_COMMAND, IDOK, dialog.ok_button)
    return wait_until_closed(dialog.window.handle, close_seconds)


def wait_until_closed(handle: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        control.sleep(CLOSE_POLL_SECONDS)
        if not user32.IsWindow(handle) or not user32.IsWindowVisible(handle):
            return True
        if owned_dialogs(handle):
            return False
    return False
