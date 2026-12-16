from dataclasses import dataclass
from enum import Enum

import numpy

MODEL_PATCH_SIZE_IN_PIXELS = 28
PIXEL_CHANGE_THRESHOLD = 24
MIN_CHANGED_PIXELS_PER_TILE = 3
MERGE_SLACK_IN_TILES = 6
FULL_FRAME_COST_RATIO = 0.6


class FramePlanKind(Enum):
    UNCHANGED = "unchanged"
    DELTA = "delta"
    FULL = "full"


@dataclass(frozen=True)
class TileBox:
    top: int
    left: int
    bottom: int
    right: int

    @property
    def area(self) -> int:
        return (self.bottom - self.top) * (self.right - self.left)

    def union(self, other: "TileBox") -> "TileBox":
        return TileBox(min(self.top, other.top), min(self.left, other.left), max(self.bottom, other.bottom), max(self.right, other.right))


@dataclass(frozen=True)
class PlacedBox:
    box: TileBox
    sheet_top: int
    sheet_left: int


@dataclass(frozen=True)
class FramePlan:
    kind: FramePlanKind
    placed_boxes: tuple[PlacedBox, ...] = ()
    sheet_rows: int = 0
    sheet_columns: int = 0

    @property
    def cost_in_tiles(self) -> int:
        return self.sheet_rows * self.sheet_columns


def to_gray(frame: numpy.ndarray) -> numpy.ndarray:
    # Preserve exact floor((B+G+R)/3) without allocating a float64 image.
    gray = numpy.add(frame[..., 0], frame[..., 1], dtype=numpy.int16)
    gray += frame[..., 2]
    gray //= 3
    return gray


def find_changed_tiles(previous_gray: numpy.ndarray, current_gray: numpy.ndarray, tile_size: int) -> numpy.ndarray:
    changed_pixels = numpy.abs(current_gray - previous_gray) > PIXEL_CHANGE_THRESHOLD
    rows, columns = -(-changed_pixels.shape[0] // tile_size), -(-changed_pixels.shape[1] // tile_size)
    padded = numpy.zeros((rows * tile_size, columns * tile_size), dtype=bool)
    padded[:changed_pixels.shape[0], :changed_pixels.shape[1]] = changed_pixels
    counts = padded.reshape(rows, tile_size, columns, tile_size).sum(axis=(1, 3))
    return counts >= MIN_CHANGED_PIXELS_PER_TILE


def find_regions(dirty_tiles: numpy.ndarray) -> list[TileBox]:
    unvisited = dirty_tiles.copy()
    regions: list[TileBox] = []
    for row, column in zip(*numpy.nonzero(dirty_tiles)):
        if unvisited[row, column]:
            regions.append(flood_fill_bounds(unvisited, int(row), int(column)))
    return regions


def flood_fill_bounds(unvisited: numpy.ndarray, start_row: int, start_column: int) -> TileBox:
    stack = [(start_row, start_column)]
    unvisited[start_row, start_column] = False
    top, left, bottom, right = start_row, start_column, start_row + 1, start_column + 1
    while stack:
        row, column = stack.pop()
        top, left, bottom, right = min(top, row), min(left, column), max(bottom, row + 1), max(right, column + 1)
        for neighbour_row in range(max(row - 1, 0), min(row + 2, unvisited.shape[0])):
            for neighbour_column in range(max(column - 1, 0), min(column + 2, unvisited.shape[1])):
                if unvisited[neighbour_row, neighbour_column]:
                    unvisited[neighbour_row, neighbour_column] = False
                    stack.append((neighbour_row, neighbour_column))
    return TileBox(top, left, bottom, right)


def merge_regions(regions: list[TileBox]) -> list[TileBox]:
    merged = list(regions)
    has_merged = True
    while has_merged:
        has_merged = False
        for first_index in range(len(merged)):
            for second_index in range(first_index + 1, len(merged)):
                first, second = merged[first_index], merged[second_index]
                union = first.union(second)
                if union.area <= first.area + second.area + MERGE_SLACK_IN_TILES:
                    merged[first_index] = union
                    del merged[second_index]
                    has_merged = True
                    break
            if has_merged:
                break
    return merged


def pack_regions(regions: list[TileBox], sheet_columns: int) -> tuple[tuple[PlacedBox, ...], int, int]:
    placed: list[PlacedBox] = []
    shelf_top, shelf_height, cursor_left, used_columns = 0, 0, 0, 0
    for box in sorted(regions, key=lambda region: region.bottom - region.top, reverse=True):
        width, height = box.right - box.left, box.bottom - box.top
        if cursor_left + width > sheet_columns:
            shelf_top, shelf_height, cursor_left = shelf_top + shelf_height, 0, 0
        placed.append(PlacedBox(box, shelf_top, cursor_left))
        cursor_left += width
        used_columns = max(used_columns, cursor_left)
        shelf_height = max(shelf_height, height)
    return tuple(placed), shelf_top + shelf_height, used_columns


def plan_frame(dirty_tiles: numpy.ndarray) -> FramePlan:
    if not dirty_tiles.any():
        return FramePlan(FramePlanKind.UNCHANGED)
    rows, columns = dirty_tiles.shape
    regions = merge_regions(find_regions(dirty_tiles))
    widest = max(region.right - region.left for region in regions)
    placed, sheet_rows, sheet_columns = pack_regions(regions, max(widest, columns // 2))
    if sheet_rows * sheet_columns >= FULL_FRAME_COST_RATIO * rows * columns:
        return FramePlan(FramePlanKind.FULL, sheet_rows=rows, sheet_columns=columns)
    return FramePlan(FramePlanKind.DELTA, placed, sheet_rows, sheet_columns)


def update_flicker_mask(flicker_mask: numpy.ndarray, changed_since_previous: numpy.ndarray,
                        changed_since_two_back: numpy.ndarray) -> numpy.ndarray:
    returned_to_earlier_state = changed_since_previous & ~changed_since_two_back
    return flicker_mask | returned_to_earlier_state
