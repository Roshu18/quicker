from dataclasses import dataclass

import cv2
import numpy

MIN_BOX_SIDE = 12
MAX_BOX_SIDE = 420
MAX_ASPECT_RATIO = 12
OVERLAP_THRESHOLD = 0.6
MAX_CONTAINED_CHILDREN = 2
EDGE_LOW, EDGE_HIGH = 40, 120
CLOSE_KERNEL_SIZE = 5


@dataclass(frozen=True)
class Box:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def area(self) -> int:
        return self.width * self.height

    @property
    def center(self) -> tuple[int, int]:
        return self.left + self.width // 2, self.top + self.height // 2

    def contains(self, other: "Box") -> bool:
        return self.left <= other.left and self.top <= other.top and self.right >= other.right and self.bottom >= other.bottom

    def overlap_ratio(self, other: "Box") -> float:
        width = min(self.right, other.right) - max(self.left, other.left)
        height = min(self.bottom, other.bottom) - max(self.top, other.top)
        if width <= 0 or height <= 0:
            return 0.0
        return width * height / min(self.area, other.area)


def detect_boxes(gray: numpy.ndarray) -> list[Box]:
    edges = cv2.Canny(gray, EDGE_LOW, EDGE_HIGH)
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, numpy.ones((CLOSE_KERNEL_SIZE, CLOSE_KERNEL_SIZE), numpy.uint8))
    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    candidates = [Box(*cv2.boundingRect(contour)) for contour in contours]
    return drop_containers(suppress_overlaps([box for box in candidates if is_control_sized(box)]))


def is_control_sized(box: Box) -> bool:
    if min(box.width, box.height) < MIN_BOX_SIDE or max(box.width, box.height) > MAX_BOX_SIDE:
        return False
    return max(box.width, box.height) / min(box.width, box.height) <= MAX_ASPECT_RATIO


def suppress_overlaps(boxes: list[Box]) -> list[Box]:
    kept: list[Box] = []
    for box in sorted(boxes, key=lambda candidate: candidate.area, reverse=True):
        if all(box.overlap_ratio(existing) < OVERLAP_THRESHOLD for existing in kept):
            kept.append(box)
    return kept


def drop_containers(boxes: list[Box]) -> list[Box]:
    return [box for box in boxes if sum(1 for other in boxes if other is not box and box.contains(other)) <= MAX_CONTAINED_CHILDREN]


def label_boxes(boxes: list[Box], text_lines: list[tuple[str, Box]]) -> list[tuple[Box, str]]:
    labelled: list[tuple[Box, str]] = []
    covered_text = set()
    for box in boxes:
        inside = [text for text, text_box in text_lines if box.overlap_ratio(text_box) > 0.5]
        if inside:
            covered_text.update(inside)
            labelled.append((box, "box " + " ".join(inside)[:60]))
        else:
            labelled.append((box, f"box [icon] {box.width}x{box.height} {describe_neighbour(box, text_lines)}".rstrip()))
    labelled += [(text_box, "txt " + text) for text, text_box in text_lines if text not in covered_text]
    return sorted(drop_nested_duplicates(labelled), key=lambda item: (item[0].top // 20, item[0].left))


def drop_nested_duplicates(labelled: list[tuple[Box, str]]) -> list[tuple[Box, str]]:
    kept: list[tuple[Box, str]] = []
    for box, description in sorted(labelled, key=lambda item: item[0].area):
        is_duplicate = any(description == other_description and (box.contains(other_box) or other_box.contains(box))
                           for other_box, other_description in kept)
        if not is_duplicate:
            kept.append((box, description))
    return kept


def describe_neighbour(box: Box, text_lines: list[tuple[str, Box]]) -> str:
    if not text_lines:
        return ""
    center_x, center_y = box.center
    text, text_box = min(text_lines, key=lambda line: abs(line[1].center[0] - center_x) + 2 * abs(line[1].center[1] - center_y))
    distance = abs(text_box.center[0] - center_x) + abs(text_box.center[1] - center_y)
    return f"near {text[:30]}" if distance < 4 * max(box.width, box.height, 40) else ""
