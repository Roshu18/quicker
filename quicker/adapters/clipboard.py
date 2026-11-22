import ctypes
import time
from ctypes import wintypes

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
OPEN_RETRY_COUNT = 10
OPEN_RETRY_SECONDS = 0.02

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
user32.SetClipboardData.restype = wintypes.HANDLE


def write_clipboard_text(text: str) -> None:
    encoded = text.encode("utf-16-le") + b"\x00\x00"
    memory = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
    pointer = kernel32.GlobalLock(memory)
    ctypes.memmove(pointer, encoded, len(encoded))
    kernel32.GlobalUnlock(memory)
    open_clipboard()
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, memory):
            raise OSError("clipboard write failed")
    finally:
        user32.CloseClipboard()


def open_clipboard() -> None:
    for _ in range(OPEN_RETRY_COUNT):
        if user32.OpenClipboard(None):
            return
        time.sleep(OPEN_RETRY_SECONDS)
    raise OSError("clipboard is busy")
