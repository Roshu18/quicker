"""Local numerical and wait benchmarks. No real screenshots or input events."""

import statistics
import timeit
from pathlib import Path
from unittest.mock import patch

import numpy as np

from quicker import control
from quicker.adapters.screen_capture import ScreenRegion
from quicker.screen_vision import ScreenVision
from quicker.visual_delta import to_gray


def verify_colors():
    # Enumerate one blue channel at a time to bound peak memory.
    pixels = np.empty((256, 256, 4), dtype=np.uint8)
    pixels[..., 1] = np.arange(256, dtype=np.uint8)[:, None]
    pixels[..., 2] = np.arange(256, dtype=np.uint8)
    pixels[..., 3] = 255
    for blue in range(256):
        pixels[..., 0] = blue
        reference = pixels[..., :3].mean(axis=2).astype(np.int16)
        np.testing.assert_array_equal(to_gray(pixels), reference)
    print("Verified all 16,777,216 BGR combinations against the original grayscale function.")


verify_colors()

frame = np.random.default_rng(8).integers(0, 256, (1080, 1920, 4), dtype=np.uint8)
region = ScreenRegion(0, 0, 1920, 1080)
vision = ScreenVision(Path.cwd())


def measure(fn):
    return round(statistics.median(timeit.repeat(fn, number=1, repeat=7)) * 1000, 2)


print(
    "1080p grayscale median ms (before, now):",
    measure(lambda: frame[..., :3].mean(axis=2).astype(np.int16)),
    measure(lambda: to_gray(frame)),
)
with patch("quicker.screen_vision.capture_bgra", return_value=frame):
    for speed in ("balanced", "fast"):
        control.local.options = dict(control.DEFAULTS, speed=speed)
        print(speed, "unchanged frame settle median ms:", measure(lambda: vision.settle(region)))
