from dataclasses import dataclass

import numpy

CONTENT_GRADIENT_THRESHOLD = 14
MIN_CONTENT_PIXELS = 2
MIN_COLLAPSIBLE_GAP = 18
KEPT_GAP = 6
MAX_SPLIT_DEPTH = 8
SEAM_COLOR = (255, 0, 160)
GAP_COLOR = (236, 236, 236)
BACKGROUND_SAMPLE_STEP = 7
MIN_WORTHWHILE_SAVING = 0.10


@dataclass(frozen=True)
class Piece:
    source_left: int
    source_top: int
    width: int
    height: int
    target_left: int
    target_top: int


@dataclass(frozen=True)
class ElasticLayout:
    pieces: tuple[Piece, ...]
    width: int
    height: int

    def to_source(self, x: int, y: int) -> tuple[int, int]:
        for piece in self.pieces:
            if piece.target_left <= x < piece.target_left + piece.width and piece.target_top <= y < piece.target_top + piece.height:
                return piece.source_left + x - piece.target_left, piece.source_top + y - piece.target_top
        nearest = min(self.pieces, key=lambda piece: distance_to_piece(piece, x, y))
        clamped_x = min(max(x, nearest.target_left), nearest.target_left + nearest.width - 1)
        clamped_y = min(max(y, nearest.target_top), nearest.target_top + nearest.height - 1)
        return nearest.source_left + clamped_x - nearest.target_left, nearest.source_top + clamped_y - nearest.target_top


def distance_to_piece(piece: Piece, x: int, y: int) -> int:
    dx = max(piece.target_left - x, 0, x - (piece.target_left + piece.width - 1))
    dy = max(piece.target_top - y, 0, y - (piece.target_top + piece.height - 1))
    return dx + dy


def content_mask(gray: numpy.ndarray) -> numpy.ndarray:
    values = gray.astype(numpy.int16)
    horizontal = numpy.zeros_like(values)
    vertical = numpy.zeros_like(values)
    horizontal[:, 1:] = numpy.abs(numpy.diff(values, axis=1))
    vertical[1:, :] = numpy.abs(numpy.diff(values, axis=0))
    return (horizontal + vertical) > CONTENT_GRADIENT_THRESHOLD


def content_runs(has_content: numpy.ndarray) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    index, length = 0, len(has_content)
    while index < length:
        if not has_content[index]:
            index += 1
            continue
        start = index
        while index < length:
            gap_end = index
            while gap_end < length and not has_content[gap_end]:
                gap_end += 1
            if gap_end - index >= MIN_COLLAPSIBLE_GAP or gap_end == length:
                break
            index = gap_end
            while index < length and has_content[index]:
                index += 1
        runs.append((start, index))
    return runs


@dataclass(frozen=True)
class Region:
    top: int
    bottom: int
    left: int
    right: int


def plan_layout(mask: numpy.ndarray) -> ElasticLayout:
    tree = split_region(mask, Region(0, mask.shape[0], 0, mask.shape[1]), depth=0)
    if tree is None:
        return ElasticLayout((Piece(0, 0, 1, 1, 0, 0),), 1, 1)
    width, height = measure(tree)
    pieces: list[Piece] = []
    place(tree, 0, 0, pieces)
    return ElasticLayout(tuple(pieces), max(width, 1), max(height, 1))


def split_region(mask: numpy.ndarray, region: Region, depth: int):
    area = mask[region.top:region.bottom, region.left:region.right]
    row_runs = content_runs(area.sum(axis=1) >= MIN_CONTENT_PIXELS)
    if not row_runs:
        return None
    column_runs = content_runs(area.sum(axis=0) >= 1)
    trimmed = Region(region.top + row_runs[0][0], region.top + row_runs[-1][1], region.left + column_runs[0][0], region.left + column_runs[-1][1])
    if depth >= MAX_SPLIT_DEPTH:
        return trimmed
    if len(row_runs) > 1:
        children = [split_region(mask, Region(region.top + start, region.top + stop, trimmed.left, trimmed.right), depth + 1) for start, stop in row_runs]
        return ("rows", [child for child in children if child is not None])
    if len(column_runs) > 1:
        children = [split_region(mask, Region(trimmed.top, trimmed.bottom, region.left + start, region.left + stop), depth + 1) for start, stop in column_runs]
        return ("columns", [child for child in children if child is not None])
    if trimmed != region:
        return split_region(mask, trimmed, depth + 1)
    return trimmed


def measure(node) -> tuple[int, int]:
    if isinstance(node, Region):
        return node.right - node.left, node.bottom - node.top
    direction, children = node
    sizes = [measure(child) for child in children]
    gaps = KEPT_GAP * (len(children) - 1)
    if direction == "rows":
        return max(width for width, _ in sizes), sum(height for _, height in sizes) + gaps
    return sum(width for width, _ in sizes) + gaps, max(height for _, height in sizes)


def place(node, left: int, top: int, pieces: list[Piece]) -> None:
    if isinstance(node, Region):
        pieces.append(Piece(node.left, node.top, node.right - node.left, node.bottom - node.top, left, top))
        return
    direction, children = node
    for child in children:
        place(child, left, top, pieces)
        width, height = measure(child)
        if direction == "rows":
            top += height + KEPT_GAP
        else:
            left += width + KEPT_GAP


def background_color(frame_rgb: numpy.ndarray, mask: numpy.ndarray) -> numpy.ndarray:
    empty_pixels = frame_rgb[~mask][::BACKGROUND_SAMPLE_STEP]
    if len(empty_pixels) == 0:
        return numpy.array(GAP_COLOR, dtype=numpy.uint8)
    colors, counts = numpy.unique(empty_pixels // 8 * 8, axis=0, return_counts=True)
    return colors[counts.argmax()].astype(numpy.uint8)


def render_layout(frame_rgb: numpy.ndarray, layout: ElasticLayout, gap_color=GAP_COLOR) -> numpy.ndarray:
    canvas = numpy.empty((layout.height, layout.width, 3), dtype=numpy.uint8)
    canvas[:] = gap_color
    for piece in layout.pieces:
        canvas[piece.target_top:piece.target_top + piece.height, piece.target_left:piece.target_left + piece.width] = \
            frame_rgb[piece.source_top:piece.source_top + piece.height, piece.source_left:piece.source_left + piece.width]
    mark_seams(canvas, layout)
    return canvas


def mark_seams(canvas: numpy.ndarray, layout: ElasticLayout) -> None:
    occupied = numpy.zeros(canvas.shape[:2], dtype=bool)
    for piece in layout.pieces:
        occupied[piece.target_top:piece.target_top + piece.height, piece.target_left:piece.target_left + piece.width] = True
    for piece in layout.pieces:
        seam_x = piece.target_left + piece.width + KEPT_GAP // 2
        if seam_x < layout.width:
            rows = slice(piece.target_top, piece.target_top + piece.height)
            canvas[rows, seam_x][~occupied[rows, seam_x]] = SEAM_COLOR
        seam_y = piece.target_top + piece.height + KEPT_GAP // 2
        if seam_y < layout.height:
            columns = slice(piece.target_left, piece.target_left + piece.width)
            canvas[seam_y, columns][~occupied[seam_y, columns]] = SEAM_COLOR
