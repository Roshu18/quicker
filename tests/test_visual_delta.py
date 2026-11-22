import unittest

import numpy

from quicker.visual_delta import (FramePlanKind, TileBox, find_changed_tiles, find_regions, merge_regions,
                                  plan_frame, update_flicker_mask)

TILE = 28


def blank_frame(height: int = 280, width: int = 560) -> numpy.ndarray:
    return numpy.zeros((height, width), dtype=numpy.int16)


class ChangedTilesTest(unittest.TestCase):
    def test_identical_frames_have_no_changed_tiles(self) -> None:
        self.assertFalse(find_changed_tiles(blank_frame(), blank_frame(), TILE).any())

    def test_small_change_marks_only_its_tile(self) -> None:
        after = blank_frame()
        after[30:40, 60:70] = 200
        changed = find_changed_tiles(blank_frame(), after, TILE)
        self.assertEqual(list(zip(*numpy.nonzero(changed))), [(1, 2)])

    def test_noise_below_threshold_is_ignored(self) -> None:
        after = blank_frame() + 10
        self.assertFalse(find_changed_tiles(blank_frame(), after, TILE).any())


class RegionsTest(unittest.TestCase):
    def test_touching_tiles_form_one_region(self) -> None:
        dirty = numpy.zeros((10, 20), dtype=bool)
        dirty[2, 3] = dirty[3, 4] = True
        self.assertEqual(find_regions(dirty), [TileBox(2, 3, 4, 5)])

    def test_close_regions_merge_far_regions_stay_apart(self) -> None:
        merged = merge_regions([TileBox(0, 0, 2, 2), TileBox(0, 3, 2, 5), TileBox(8, 15, 9, 16)])
        self.assertEqual(sorted(merged, key=lambda box: box.top), [TileBox(0, 0, 2, 5), TileBox(8, 15, 9, 16)])


class PlanTest(unittest.TestCase):
    def test_no_change_is_unchanged(self) -> None:
        self.assertIs(plan_frame(numpy.zeros((10, 20), dtype=bool)).kind, FramePlanKind.UNCHANGED)

    def test_small_change_is_a_cheap_delta(self) -> None:
        dirty = numpy.zeros((26, 46), dtype=bool)
        dirty[5:8, 10:20] = True
        plan = plan_frame(dirty)
        self.assertIs(plan.kind, FramePlanKind.DELTA)
        self.assertEqual(plan.cost_in_tiles, 30)

    def test_big_change_falls_back_to_full_frame(self) -> None:
        dirty = numpy.ones((26, 46), dtype=bool)
        self.assertIs(plan_frame(dirty).kind, FramePlanKind.FULL)


class FlickerTest(unittest.TestCase):
    def test_tile_that_returns_to_earlier_state_is_flicker(self) -> None:
        changed_since_previous = numpy.array([[True, True]])
        changed_since_two_back = numpy.array([[False, True]])
        mask = update_flicker_mask(numpy.zeros((1, 2), dtype=bool), changed_since_previous, changed_since_two_back)
        self.assertEqual(mask.tolist(), [[True, False]])


if __name__ == "__main__":
    unittest.main()
