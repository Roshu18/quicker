import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

SW_RESTORE = 9
TITLE_BUFFER_LENGTH = 512
GA_ROOTOWNER = 3
VK_F24 = 0x87
KEYEVENTF_KEYUP = 0x0002

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.restype = wintypes.HWND
user32.GetLastActivePopup.restype = wintypes.HWND
EnumWindowsCallback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


@dataclass(frozen=True)
class DesktopWindow:
    handle: int
    title: str


def list_windows() -> list[DesktopWindow]:
    windows: list[DesktopWindow] = []

    def collect(handle: int, _: int) -> bool:
        title = read_window_title(handle)
        if title and user32.IsWindowVisible(handle) and not user32.GetWindow(handle, 4):
            windows.append(DesktopWindow(handle=handle, title=title))
        return True

    user32.EnumWindows(EnumWindowsCallback(collect), 0)
    return windows


def read_window_title(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(TITLE_BUFFER_LENGTH)
    user32.GetWindowTextW(handle, buffer, TITLE_BUFFER_LENGTH)
    return buffer.value


def foreground_window() -> DesktopWindow:
    handle = user32.GetForegroundWindow()
    return DesktopWindow(handle=handle, title=read_window_title(handle))


def find_window(query: str) -> DesktopWindow:
    lowered = query.lower()
    for window in list_windows():
        if str(window.handle) == query or lowered in window.title.lower():
            return window
    raise LookupError(f"no window matching {query!r}")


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


def last_active_popup(handle: int) -> DesktopWindow:
    popup = user32.GetLastActivePopup(handle) or handle
    return DesktopWindow(handle=popup, title=read_window_title(popup))


def bring_target_forward(target_handle: int) -> DesktopWindow:
    window = last_active_popup(target_handle)
    if root_owner(user32.GetForegroundWindow()) != root_owner(target_handle):
        focus_window(window)
    return window


def window_class(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(TITLE_BUFFER_LENGTH)
    user32.GetClassNameW(handle, buffer, TITLE_BUFFER_LENGTH)
    return buffer.value
