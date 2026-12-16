from __future__ import annotations
import ctypes
import threading
from ctypes import wintypes
from dataclasses import dataclass

import mss
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
DWMWA_EXTENDED_FRAME_BOUNDS = 9


@dataclass(frozen=True)
class ScreenRegion:
    left: int
    top: int
    width: int
    height: int


def enable_physical_pixel_coordinates() -> None:
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except OSError:
        user32.SetProcessDPIAware()


def primary_screen_region() -> ScreenRegion:
    with mss.MSS() as screen:
        monitor = screen.monitors[1]
    return ScreenRegion(monitor["left"], monitor["top"], monitor["width"], monitor["height"])


def window_region(window_handle: int) -> ScreenRegion:
    rectangle = wintypes.RECT()
    result = dwmapi.DwmGetWindowAttribute(wintypes.HWND(window_handle), DWMWA_EXTENDED_FRAME_BOUNDS,
                                          ctypes.byref(rectangle), ctypes.sizeof(rectangle))
    if result != 0:
        user32.GetWindowRect(window_handle, ctypes.byref(rectangle))
    return ScreenRegion(rectangle.left, rectangle.top, rectangle.right - rectangle.left, rectangle.bottom - rectangle.top)


def clamp_to_screen(region: ScreenRegion) -> ScreenRegion:
    screen = primary_screen_region()
    left, top = max(region.left, screen.left), max(region.top, screen.top)
    right = min(region.left + region.width, screen.left + screen.width)
    bottom = min(region.top + region.height, screen.top + screen.height)
    if right <= left or bottom <= top:
        raise ValueError("region is off screen")
    return ScreenRegion(left, top, right - left, bottom - top)


_grabbers = threading.local()


def shared_screen_grabber() -> mss.MSS:
    if not hasattr(_grabbers, "value"):
        _grabbers.value = mss.MSS()
    return _grabbers.value


def capture_bgra(region: ScreenRegion) -> numpy.ndarray:
    import numpy
    grabbed = shared_screen_grabber().grab({"left": region.left, "top": region.top, "width": region.width, "height": region.height})
    return numpy.asarray(grabbed)


def bgra_to_rgb(frame: numpy.ndarray) -> numpy.ndarray:
    return frame[..., 2::-1]
