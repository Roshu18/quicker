"""Local preferences and cooperative cancellation shared by the panel and daemon."""

import ctypes
import json
import os
import threading
import time
from ctypes import wintypes
from pathlib import Path

HOME = Path.home() / ".quicker"
PREFS = HOME / "preferences.json"
SIGNAL = HOME / "stop"
ACTIVE = r"Local\QuickerBatchActive"
DEFAULTS = dict(
    speed="balanced", pointer="instant", turns=12, ink="#F5F5F5", paper="#232326", destination="Claude Code",
    review="ask", model="default",
)
CHOICES = dict(
    speed=("deliberate", "balanced", "fast"),
    pointer=("instant", "smooth", "slow"),
    # "always" skips review prompts. Only the user sets it (review card or panel); scripts cannot.
    review=("ask", "always"),
    # "Claude Code" runs the task on this PC right away; the others hand the prompt to a chat.
    destination=("Any AI", "Claude Code", "ChatGPT", "Gemini", "Copilot", "Perplexity", "Claude", "Claude Desktop"),
    model=("default", "haiku", "sonnet", "opus"),
)
local = threading.local()
last_activity = 0.0


def preferences():
    import re

    values = DEFAULTS.copy()
    try:
        saved = json.loads(PREFS.read_text(encoding="utf-8"))
        for key, default in values.items():
            value = saved.get(key)
            if type(value) is not type(default):
                continue
            if key in CHOICES and value not in CHOICES[key]:
                continue
            if key in ("ink", "paper") and not re.fullmatch("#[0-9a-fA-F]{6}", value):
                continue
            if key == "turns" and not 2 <= value <= 100:
                continue
            values[key] = value
    except (OSError, ValueError, AttributeError):
        pass
    return values


def save(values):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = PREFS.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(values, indent=2), encoding="utf-8")
    tmp.replace(PREFS)


def stop():
    HOME.mkdir(parents=True, exist_ok=True)
    SIGNAL.write_text(str(time.time_ns()), encoding="ascii")


def generation():
    try:
        return SIGNAL.stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def begin():
    local.generation = generation()
    local.options = preferences()
    local.expected = None
    local.deadline = None
    local.reflex = None


class TimeLimit(TimeoutError):
    """A reflex ran past its time limit. Every wait and input check raises it, like Stop."""


def check():
    if hasattr(local, "generation") and local.generation != generation():
        raise InterruptedError("stopped by user")
    if getattr(local, "deadline", None) and time.monotonic() > local.deadline:
        raise TimeLimit("reflex time limit reached")


def sleep(seconds):
    end = time.monotonic() + seconds
    while True:
        check()
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.04))


def idle():
    check()
    while time.monotonic() - last_activity < 0.55:
        sleep(0.04)


def option(name):
    return getattr(local, "options", DEFAULTS)[name]


class Escape:
    def __init__(self):
        self.down = False
        self.last = None

    def poll(self, editing=False):
        down = bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
        now = time.monotonic()
        pressed, self.down = down and not self.down, down
        if editing:
            self.last = None
        elif pressed:
            if self.last is not None and now - self.last <= 1:
                self.last = None
                return True
            self.last = now
        return False


def monitor(active=None):
    """WM_INPUT is only an activity signal. Never read or store keyboard data."""
    import win32gui
    import win32api
    import win32con
    import win32event

    class Device(ctypes.Structure):
        _fields_ = [
            ("page", wintypes.WORD),
            ("usage", wintypes.WORD),
            ("flags", wintypes.DWORD),
            ("target", wintypes.HWND),
        ]

    def activity(hwnd, msg, wp, lp):
        global last_activity
        last_activity = time.monotonic()
        return win32gui.DefWindowProc(hwnd, msg, wp, lp)

    wc = win32gui.WNDCLASS()
    wc.hInstance = win32api.GetModuleHandle(None)
    wc.lpszClassName = "QuickerActivity"
    wc.lpfnWndProc = {0x00FF: activity}
    atom = win32gui.RegisterClass(wc)
    hwnd = win32gui.CreateWindow(atom, "", 0, 0, 0, 0, 0, win32con.HWND_MESSAGE, 0, wc.hInstance, None)
    devices = (Device * 2)(Device(1, 2, 0x100, hwnd), Device(1, 6, 0x100, hwnd))
    user = ctypes.windll.user32
    remove = (Device * 2)(Device(1, 2, 1, None), Device(1, 6, 1, None))
    while True:
        # No input registration or polling while the daemon waits for a request.
        if active is not None:
            win32event.WaitForSingleObject(active, win32event.INFINITE)
        if not user.RegisterRawInputDevices(devices, 2, ctypes.sizeof(Device)):
            raise ctypes.WinError()
        escape = Escape()
        while active is None or win32event.WaitForSingleObject(active, 0) == 0:
            if win32gui.PumpWaitingMessages():
                return
            if escape.poll(user.GetPropW(user.GetForegroundWindow(), "QuickerEditing")):
                stop()
            time.sleep(0.015)
        user.RegisterRawInputDevices(remove, 2, ctypes.sizeof(Device))
