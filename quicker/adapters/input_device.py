import ctypes
import time
from ctypes import wintypes

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_STEP = 120
CLICK_SETTLE_SECONDS = 0.02

VIRTUAL_KEY_CODES = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    **{f"f{number}": 0x6F + number for number in range(1, 13)},
}


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KeyboardInput(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class InputUnion(ctypes.Union):
    _fields_ = [("mi", MouseInput), ("ki", KeyboardInput), ("padding", ctypes.c_byte * 32)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", InputUnion)]


user32 = ctypes.WinDLL("user32", use_last_error=True)


def send_inputs(inputs: list[Input]) -> None:
    array = (Input * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), array, ctypes.sizeof(Input))
    if sent != len(inputs):
        raise OSError(f"input blocked ({sent}/{len(inputs)} sent)")


def mouse_event(flags: int, wheel_amount: int = 0) -> Input:
    event = Input(type=INPUT_MOUSE)
    event.union.mi = MouseInput(0, 0, ctypes.c_ulong(wheel_amount & 0xFFFFFFFF).value, flags, 0, 0)
    return event


def key_event(virtual_key: int, scan_code: int, flags: int) -> Input:
    event = Input(type=INPUT_KEYBOARD)
    event.union.ki = KeyboardInput(virtual_key, scan_code, flags, 0, 0)
    return event


def click_at(x: int, y: int, button: str = "left", count: int = 1) -> None:
    user32.SetCursorPos(int(x), int(y))
    time.sleep(CLICK_SETTLE_SECONDS)
    down, up = (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP) if button == "right" else (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)
    send_inputs([mouse_event(flag) for _ in range(count) for flag in (down, up)])


def scroll_wheel(notches: int) -> None:
    send_inputs([mouse_event(MOUSEEVENTF_WHEEL, notches * WHEEL_STEP)])


def type_text(text: str) -> None:
    events: list[Input] = []
    for code_unit in utf16_code_units(text):
        events.append(key_event(0, code_unit, KEYEVENTF_UNICODE))
        events.append(key_event(0, code_unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    if events:
        send_inputs(events)


def utf16_code_units(text: str) -> list[int]:
    encoded = text.encode("utf-16-le")
    return [int.from_bytes(encoded[index:index + 2], "little") for index in range(0, len(encoded), 2)]


def press_keys(combination: str) -> None:
    virtual_keys = [virtual_key_for(name) for name in combination.lower().split("+")]
    presses = [key_event(key, 0, 0) for key in virtual_keys]
    releases = [key_event(key, 0, KEYEVENTF_KEYUP) for key in reversed(virtual_keys)]
    send_inputs(presses + releases)


def virtual_key_for(name: str) -> int:
    if name in VIRTUAL_KEY_CODES:
        return VIRTUAL_KEY_CODES[name]
    if len(name) == 1:
        return user32.VkKeyScanW(ord(name)) & 0xFF
    raise ValueError(f"unknown key {name}")
