"""Opt-in, bounded foreground cache. Publish plain observations, never COM objects."""

import threading
import time
from collections import deque

import comtypes
from quicker.adapters import windows_desktop as windows
from quicker.adapters.screen_capture import capture_bgra, window_region, clamp_to_screen, shared_screen_grabber


class Watch:
    def __init__(self, frames=False):
        self.frames = frames
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.epoch = 0
        self.snapshot = None
        self.changes = deque(maxlen=12)
        self.error = ""
        self.samples = 0
        self.thread =threading.Thread(target=self.run, daemon=True)

    def invalidate(self):
        with self.lock:
            self.epoch += 1
            self.snapshot = None

    def get(self, handle):
        with self.lock:
            cached = self.snapshot
        if cached:
            hwnd, timestamp, elements = cached
            if (
                handle == hwnd
                and time.monotonic() - timestamp < 0.55
                and windows.user32.GetForegroundWindow() == hwnd
            ):
                return elements
        return None

    def read(self):
        # Let at least one full sample finish after the caller's last action (about 0.33 s per cycle).
        with self.lock:
            target = self.samples + 2
        deadline = time.monotonic() + 0.8
        while time.monotonic() < deadline and not self.closed.is_set():
            with self.lock:
                if self.samples >= target:
                    break
            time.sleep(0.02)
        with self.lock:
            lines = list(self.changes)
            self.changes.clear()
            return "\n".join(lines) or self.error or "="

    def run(self):
        from quicker.adapters.desktop_ui import DesktopUserInterface

        if self.frames:
            from quicker.screen_vision import coarse_gray
            from quicker.visual_delta import find_changed_tiles
        ui = DesktopUserInterface()
        previous = None
        try:
            while not self.closed.is_set():
                start = time.monotonic()
                epoch = self.epoch
                try:
                    handle = windows.user32.GetForegroundWindow()
                    if not handle:
                        raise ValueError("no active window")
                    line = ""
                    if self.frames:
                        region = clamp_to_screen(window_region(handle))
                        gray = coarse_gray(capture_bgra(region))
                        if previous and previous[:2] == (handle, region):
                            rows, cols = find_changed_tiles(previous[2], gray, 16).nonzero()
                            if len(rows):
                                x, y = int(cols.min()) * 64, int(rows.min()) * 64
                                right = min(region.width, (int(cols.max()) + 1) * 64)
                                bottom = min(region.height, (int(rows.max()) + 1) * 64)
                                line = f"{region.left + x} {region.top + y} {right - x} {bottom - y}"
                        else:
                            line = f"{region.left} {region.top} {region.width} {region.height}"
                        previous = handle, region, gray
                    elements = ui.observe_window(handle)
                    with self.lock:
                        foreground = windows.user32.GetForegroundWindow() == handle
                        # The epoch only guards the UI cache. A changed region is real even if an action
                        # invalidated the cache meanwhile; dropping it lost changes caused by actions.
                        if line and foreground:
                            self.changes.append(f"{start:.2f} win {handle} zoom {line}")
                        if self.epoch == epoch and foreground:
                            self.snapshot = (handle, start, elements)
                            self.error = ""
                        self.samples += 1
                except Exception as exc:
                    self.invalidate()
                    self.error = str(exc)
                self.closed.wait(max(0.08, 0.33 - (time.monotonic() - start)))
        finally:
            if self.frames:
                shared_screen_grabber().close()
            del ui
            comtypes.CoUninitialize()


def watch(session, command):
    mode = command.arguments[0] if command.arguments else "status"
    if mode == "status":
        if not session.watch:
            return "watch off"
        return ("watch changes" if session.watch.frames else "watch on") + " " + session.watch.error
    if mode == "read" and session.watch and session.watch.frames:
        return session.watch.read()
    if mode not in ("on", "changes", "off"):
        raise ValueError("watch on|changes|off|status or watch read after watch changes")
    if session.watch:
        session.watch.closed.set()
        session.watch.thread.join(0.6)
        if session.watch.thread.is_alive():
            raise RuntimeError("watch is stopping")
        session.watch = None
    if mode != "off":
        session.watch = Watch(mode == "changes")
        session.watch.thread.start()
    return "watch " + mode
