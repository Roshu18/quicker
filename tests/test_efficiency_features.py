import unittest
from dataclasses import dataclass

from quicker.action_followup import Surface, surface_acted_on
from quicker.icon_naming import name_icons_by_neighbours
from quicker.observation import ObservedElement
from quicker.script_parser import parse_script


@dataclass(frozen=True)
class Point:
    x: int
    y: int
    expected_name: str = ""


def element(description: str, x: int, y: int, name: str = "") -> ObservedElement:
    return ObservedElement(description, description, Point(x, y, name))


class IconNamingTest(unittest.TestCase):
    def test_icon_is_named_by_nearest_neighbour_on_same_row(self) -> None:
        elements = [element("btn [icon]", 40, 700), element("btn Undo", 90, 700, "Undo"), element("btn Bold", 350, 700, "Bold")]
        self.assertEqual(name_icons_by_neighbours(elements)[0].description, "btn [icon] left of Undo")

    def test_icon_without_row_neighbour_uses_above_or_below(self) -> None:
        elements = [element("btn [icon]", 40, 100), element("edit Title", 45, 300, "Title")]
        self.assertEqual(name_icons_by_neighbours(elements)[0].description, "btn [icon] above Title")


class ActionSurfaceTest(unittest.TestCase):
    def surface_of(self, script: str) -> Surface:
        return surface_acted_on(parse_script(script)[0])

    def test_desktop_and_browser_actions_are_told_apart(self) -> None:
        self.assertIs(self.surface_of("click 12"), Surface.DESKTOP)
        self.assertIs(self.surface_of("click w12"), Surface.PAGE)
        self.assertIs(self.surface_of("wkey enter"), Surface.PAGE)

    def test_observations_are_not_actions(self) -> None:
        self.assertIs(self.surface_of("see"), Surface.NONE)
        self.assertIs(self.surface_of("done"), Surface.NONE)


if __name__ == "__main__":
    unittest.main()
