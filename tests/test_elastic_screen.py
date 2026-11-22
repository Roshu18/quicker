import unittest

import numpy

from quicker.elastic_screen import KEPT_GAP, content_mask, content_runs, plan_layout, render_layout


def sparse_screen() -> numpy.ndarray:
    gray = numpy.full((600, 800), 240, dtype=numpy.uint8)
    gray[20:50, 30:200] = 20
    gray[20:50, 600:700] = 20
    gray[500:540, 300:420] = 20
    return gray


class ContentRunsTest(unittest.TestCase):
    def test_small_gaps_stay_inside_a_run(self) -> None:
        flags = numpy.array([True] * 5 + [False] * 4 + [True] * 5)
        self.assertEqual(content_runs(flags), [(0, 14)])

    def test_large_gaps_split_runs(self) -> None:
        flags = numpy.array([True] * 5 + [False] * 40 + [True] * 5)
        self.assertEqual(content_runs(flags), [(0, 5), (45, 50)])


class LayoutTest(unittest.TestCase):
    def test_empty_space_is_removed(self) -> None:
        layout = plan_layout(content_mask(sparse_screen()))
        self.assertLess(layout.width * layout.height, 800 * 600 * 0.15)
        self.assertEqual(len(layout.pieces), 3)

    def test_every_piece_maps_back_to_its_source(self) -> None:
        layout = plan_layout(content_mask(sparse_screen()))
        for piece in layout.pieces:
            center_x, center_y = piece.target_left + piece.width // 2, piece.target_top + piece.height // 2
            self.assertEqual(layout.to_source(center_x, center_y), (piece.source_left + piece.width // 2, piece.source_top + piece.height // 2))

    def test_rendered_pixels_match_source(self) -> None:
        gray = sparse_screen()
        rgb = numpy.stack([gray] * 3, axis=2)
        layout = plan_layout(content_mask(gray))
        image = render_layout(rgb, layout)
        piece = layout.pieces[0]
        self.assertTrue(numpy.array_equal(image[piece.target_top + 5, piece.target_left + 5], rgb[piece.source_top + 5, piece.source_left + 5]))

    def test_point_in_a_gap_snaps_to_nearest_piece(self) -> None:
        layout = plan_layout(content_mask(sparse_screen()))
        first = layout.pieces[0]
        x, y = layout.to_source(first.target_left + first.width + KEPT_GAP // 2, first.target_top)
        self.assertTrue(0 <= x < 800 and 0 <= y < 600)


if __name__ == "__main__":
    unittest.main()
