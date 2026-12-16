import math
from quicker import control
import time
from pathlib import Path

import numpy
from PIL import Image, ImageDraw

from quicker.adapters.screen_capture import ScreenRegion, bgra_to_rgb, capture_bgra
from quicker.visual_delta import (MODEL_PATCH_SIZE_IN_PIXELS, FramePlan, FramePlanKind, find_changed_tiles,
                                  plan_frame, to_gray, update_flicker_mask)

MAX_OUTPUT_WIDTH_IN_PIXELS = 1280
REGION_BORDER_COLOR = (255, 0, 160)
MARK_COLOR = (255, 0, 160)
STILL_SAMPLE_SECONDS = 0.08
STILL_REQUIRED_CALM_SAMPLES = 3
STILL_TIMEOUT_SECONDS = 10
SETTLE_SAMPLE_SECONDS = 0.02
SETTLE_FIRST_CHANGE_SECONDS = 0.25
SETTLE_MAXIMUM_SECONDS = 2.5
SETTLE_QUIET_SECONDS = 0.08
SETTLE_ALLOWED_CHANGED_TILES = 1
SETTLE_DOWNSAMPLE_STEP = 4
SETTLE_TILE_SIZE = 12
# wait screen change: same coarse tiles as the watcher (16 coarse pixels = 64 screen pixels), sampled as fast as
# capture allows with a short pause, so a change is seen within about one capture (~20-60 ms).
CHANGE_TILE_SIZE = 16
CHANGE_SAMPLE_SECONDS = 0.015


def model_tokens(width: int, height: int) -> int:
    return math.ceil(width / MODEL_PATCH_SIZE_IN_PIXELS) * math.ceil(height / MODEL_PATCH_SIZE_IN_PIXELS)


def source_tile_size(region_width: int) -> int:
    return max(MODEL_PATCH_SIZE_IN_PIXELS, math.ceil(MODEL_PATCH_SIZE_IN_PIXELS * region_width / MAX_OUTPUT_WIDTH_IN_PIXELS))


class ScreenVision:
    def __init__(self, output_folder: Path) -> None:
        self.output_folder = output_folder
        self.last_region: ScreenRegion | None = None
        self.last_gray: numpy.ndarray | None = None
        self.flicker_mask: numpy.ndarray | None = None
        self.flicker_region: ScreenRegion | None = None

    def shot(self, region: ScreenRegion, wants_full: bool) -> str:
        frame = capture_bgra(region)
        tile_size = source_tile_size(region.width)
        plan = self.plan(region, to_gray(frame), tile_size, wants_full)
        if plan.kind is FramePlanKind.UNCHANGED:
            return "="
        image = scaled_image(frame, tile_size)
        full_tokens = model_tokens(*image.size)
        if plan.kind is FramePlanKind.FULL:
            path = self.save(image, "screen.png")
            return f"{path} full {image.width}x{image.height} ~{full_tokens}tok scale {MODEL_PATCH_SIZE_IN_PIXELS / tile_size:.3f} origin {region.left},{region.top}"
        sheet = compose_sheet(image, plan)
        path = self.save(sheet, "screen-delta.png")
        lines = [f"{path} delta {len(plan.placed_boxes)} regions ~{model_tokens(*sheet.size)}tok (full ~{full_tokens}) scale {MODEL_PATCH_SIZE_IN_PIXELS / tile_size:.3f}"]
        lines += [describe_placement(index, placed, region, tile_size) for index, placed in enumerate(plan.placed_boxes, start=1)]
        return "\n".join(lines)

    def plan(self, region: ScreenRegion, gray: numpy.ndarray, tile_size: int, wants_full: bool) -> FramePlan:
        is_new_view = wants_full or region != self.last_region or self.last_gray is None
        previous_gray, self.last_gray, self.last_region = self.last_gray, gray, region
        if is_new_view:
            rows, columns = math.ceil(region.height / tile_size), math.ceil(region.width / tile_size)
            return FramePlan(FramePlanKind.FULL, sheet_rows=rows, sheet_columns=columns)
        dirty = find_changed_tiles(previous_gray, gray, tile_size)
        if self.flicker_region == region and self.flicker_mask is not None and self.flicker_mask.shape == dirty.shape:
            dirty &= ~self.flicker_mask
        return plan_frame(dirty)

    def zoom(self, region: ScreenRegion) -> str:
        image = Image.fromarray(bgra_to_rgb(capture_bgra(region)))
        path = self.save(image, "zoom.png")
        return f"{path} {image.width}x{image.height} ~{model_tokens(*image.size)}tok origin {region.left},{region.top} scale 1"

    def mark(self, region: ScreenRegion, labelled_points: dict[str, tuple[int, int]]) -> str:
        frame = capture_bgra(region)
        tile_size = source_tile_size(region.width)
        image = scaled_image(frame, tile_size)
        scale = MODEL_PATCH_SIZE_IN_PIXELS / tile_size
        draw = ImageDraw.Draw(image)
        for label, (x, y) in labelled_points.items():
            left, top = (x - region.left) * scale, (y - region.top) * scale
            draw.rectangle((left - 1, top - 7, left + 7 * len(label) + 2, top + 6), fill=MARK_COLOR)
            draw.text((left + 1, top - 7), label, fill=(255, 255, 255))
        path = self.save(image, "marks.png")
        return f"{path} {image.width}x{image.height} ~{model_tokens(*image.size)}tok {len(labelled_points)} marks; click <mark>"

    def wait_until_still(self, region: ScreenRegion) -> str:
        tile_size = source_tile_size(region.width)
        two_back_gray, previous_gray = None, to_gray(capture_bgra(region))
        calm_samples, deadline = 0, time.monotonic() + STILL_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            control.sleep(STILL_SAMPLE_SECONDS)
            gray = to_gray(capture_bgra(region))
            dirty = find_changed_tiles(previous_gray, gray, tile_size)
            self.remember_flicker(region, dirty, gray, two_back_gray, tile_size)
            calm_samples = calm_samples + 1 if not (dirty & ~self.flicker_mask).any() else 0
            if calm_samples >= STILL_REQUIRED_CALM_SAMPLES:
                return ""
            two_back_gray, previous_gray = previous_gray, gray
        raise TimeoutError("screen kept changing")

    def wait_change(self, region: ScreenRegion, timeout: float, min_tiles: int = 1) -> tuple[float, tuple[int, int, int, int]]:
        """Block until pixels in the region change. Returns milliseconds waited and the changed box (x y w h)."""
        started = time.monotonic()
        baseline = coarse_gray(capture_bgra(region))
        while True:
            control.sleep(CHANGE_SAMPLE_SECONDS)
            current = coarse_gray(capture_bgra(region))
            rows, cols = find_changed_tiles(baseline, current, CHANGE_TILE_SIZE).nonzero()
            if len(rows) >= min_tiles:
                cell = CHANGE_TILE_SIZE * SETTLE_DOWNSAMPLE_STEP
                x, y = int(cols.min()) * cell, int(rows.min()) * cell
                right = min(region.width, (int(cols.max()) + 1) * cell)
                bottom = min(region.height, (int(rows.max()) + 1) * cell)
                return (time.monotonic() - started) * 1000, (region.left + x, region.top + y, right - x, bottom - y)
            # Keep comparing with the first frame, so a slow fade still counts once it crosses the threshold.
            if time.monotonic() - started >= timeout:
                raise TimeoutError("screen did not change")

    def settle(self, region: ScreenRegion) -> float:
        first, quiet, maximum = {
            "fast": (.075, .04, .85),
            "balanced": (SETTLE_FIRST_CHANGE_SECONDS, SETTLE_QUIET_SECONDS, SETTLE_MAXIMUM_SECONDS),
            "deliberate": (.35, .18, 3),
        }[control.option("speed")]
        started = time.monotonic()
        previous = coarse_gray(capture_bgra(region))
        has_changed, quiet_since = False, started
        while time.monotonic() - started < maximum:
            control.sleep(SETTLE_SAMPLE_SECONDS)
            current = coarse_gray(capture_bgra(region))
            now = time.monotonic()
            if find_changed_tiles(previous, current, SETTLE_TILE_SIZE).sum() > SETTLE_ALLOWED_CHANGED_TILES:
                has_changed, quiet_since = True, now
            previous = current
            if now - quiet_since >= quiet and (has_changed or now - started >= first):
                return now - started
        return time.monotonic() - started

    def remember_flicker(self, region: ScreenRegion, dirty: numpy.ndarray, gray: numpy.ndarray,
                         two_back_gray: numpy.ndarray | None, tile_size: int) -> None:
        if self.flicker_region != region or self.flicker_mask is None or self.flicker_mask.shape != dirty.shape:
            self.flicker_mask, self.flicker_region = numpy.zeros_like(dirty), region
        if two_back_gray is not None:
            changed_since_two_back = find_changed_tiles(two_back_gray, gray, tile_size)
            self.flicker_mask = update_flicker_mask(self.flicker_mask, dirty, changed_since_two_back)

    def save(self, image: Image.Image, file_name: str) -> Path:
        self.output_folder.mkdir(parents=True, exist_ok=True)
        path = self.output_folder / file_name
        image.save(path, compress_level=2 if control.option("speed") == "fast" else 6)
        return path


def coarse_gray(frame_bgra: numpy.ndarray) -> numpy.ndarray:
    return to_gray(frame_bgra[::SETTLE_DOWNSAMPLE_STEP, ::SETTLE_DOWNSAMPLE_STEP])


def scaled_image(frame_bgra: numpy.ndarray, tile_size: int) -> Image.Image:
    image = Image.fromarray(bgra_to_rgb(frame_bgra))
    if tile_size == MODEL_PATCH_SIZE_IN_PIXELS:
        return image
    scale = MODEL_PATCH_SIZE_IN_PIXELS / tile_size
    return image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)


def compose_sheet(image: Image.Image, plan: FramePlan) -> Image.Image:
    patch = MODEL_PATCH_SIZE_IN_PIXELS
    sheet = Image.new("RGB", (plan.sheet_columns * patch, plan.sheet_rows * patch), (0, 0, 0))
    draw = ImageDraw.Draw(sheet)
    for placed in plan.placed_boxes:
        box = placed.box
        crop = image.crop((box.left * patch, box.top * patch, box.right * patch, box.bottom * patch))
        position = (placed.sheet_left * patch, placed.sheet_top * patch)
        sheet.paste(crop, position)
        draw.rectangle((position[0], position[1], position[0] + crop.width - 1, position[1] + crop.height - 1), outline=REGION_BORDER_COLOR)
    return sheet


def describe_placement(index: int, placed, region: ScreenRegion, tile_size: int) -> str:
    box, patch = placed.box, MODEL_PATCH_SIZE_IN_PIXELS
    screen_left, screen_top = region.left + box.left * tile_size, region.top + box.top * tile_size
    width, height = (box.right - box.left) * tile_size, (box.bottom - box.top) * tile_size
    return f"r{index} screen {screen_left},{screen_top} {width}x{height} -> image {placed.sheet_left * patch},{placed.sheet_top * patch}"
