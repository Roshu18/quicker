from quicker.observation import ObservedElement

SAME_ROW_TOLERANCE_IN_PIXELS = 12
OFF_ROW_PENALTY = 1000
ICON_MARKER = "[icon]"


def name_icons_by_neighbours(elements: list[ObservedElement]) -> list[ObservedElement]:
    named = [element for element in elements if element.target.expected_name]
    if not named:
        return elements
    return [describe_relative_to_neighbour(element, named) if ICON_MARKER in element.description else element for element in elements]


def describe_relative_to_neighbour(icon: ObservedElement, named: list[ObservedElement]) -> ObservedElement:
    neighbour = min(named, key=lambda other: neighbour_distance(icon, other))
    description = f"{icon.description} {relation(icon, neighbour)} {neighbour.target.expected_name}"
    return ObservedElement(icon.stable_key, description, icon.target)


def is_same_row(first: ObservedElement, second: ObservedElement) -> bool:
    return abs(first.target.y - second.target.y) <= SAME_ROW_TOLERANCE_IN_PIXELS


def neighbour_distance(icon: ObservedElement, other: ObservedElement) -> int:
    horizontal, vertical = abs(icon.target.x - other.target.x), abs(icon.target.y - other.target.y)
    return horizontal if is_same_row(icon, other) else OFF_ROW_PENALTY + horizontal + 2 * vertical


def relation(icon: ObservedElement, neighbour: ObservedElement) -> str:
    if is_same_row(icon, neighbour):
        return "left of" if icon.target.x < neighbour.target.x else "right of"
    return "above" if icon.target.y < neighbour.target.y else "below"
