import unittest

import cv2
import numpy

from quicker.visual_elements import Box, detect_boxes, label_boxes, suppress_overlaps


def screen_with_buttons() -> numpy.ndarray:
    image = numpy.full((300, 400), 255, dtype=numpy.uint8)
    cv2.rectangle(image, (20, 20), (120, 60), 0, 2)
    cv2.rectangle(image, (200, 20), (236, 56), 0, -1)
    cv2.circle(image, (320, 200), 20, 0, 2)
    return image


class DetectBoxesTest(unittest.TestCase):
    def test_finds_drawn_controls(self) -> None:
        centers = [box.center for box in detect_boxes(screen_with_buttons())]
        for expected in ((70, 40), (218, 38), (320, 200)):
            self.assertTrue(any(abs(x - expected[0]) <= 4 and abs(y - expected[1]) <= 4 for x, y in centers), expected)

    def test_blank_screen_has_no_boxes(self) -> None:
        self.assertEqual(detect_boxes(numpy.full((200, 200), 255, dtype=numpy.uint8)), [])


class MergeTest(unittest.TestCase):
    def test_overlapping_duplicates_are_suppressed(self) -> None:
        self.assertEqual(len(suppress_overlaps([Box(0, 0, 40, 40), Box(2, 2, 38, 38), Box(100, 100, 20, 20)])), 2)

    def test_box_takes_text_inside_and_icon_takes_neighbour(self) -> None:
        labelled = label_boxes([Box(0, 0, 100, 30), Box(120, 0, 24, 24)], [("Save", Box(10, 5, 50, 20)), ("Undo", Box(150, 2, 40, 20))])
        descriptions = [description for _, description in labelled]
        self.assertIn("box Save", descriptions)
        self.assertTrue(any(description.startswith("box [icon] 24x24 near Undo") for description in descriptions))


if __name__ == "__main__":
    unittest.main()
