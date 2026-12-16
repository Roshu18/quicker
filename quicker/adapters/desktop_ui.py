from quicker import control
import importlib
from dataclasses import dataclass

import comtypes
import comtypes.client

from quicker.adapters.visible_documents import RUNTIME_ID_PROPERTY, hidden_document_runtime_ids, runtime_id, visible_document_titles
from quicker.icon_naming import ICON_MARKER, name_icons_by_neighbours
from quicker.observation import ObservedElement

comtypes.client.GetModule("UIAutomationCore.dll")
automation = importlib.import_module("comtypes.gen.UIAutomationClient")

TREE_SCOPE_DESCENDANTS = 4
NAME_PROPERTY = 30005
CONTROL_TYPE_PROPERTY = 30003
BOUNDING_RECTANGLE_PROPERTY = 30001
IS_OFFSCREEN_PROPERTY = 30022
VALUE_PROPERTY = 30045
HELP_TEXT_PROPERTY = 30013
AUTOMATION_ID_PROPERTY = 30011
MAX_FALLBACK_NAME_LENGTH = 40
MAX_NAME_LENGTH = 60
MAX_ELEMENTS = 400
PRIVATE_USE_START = 0xE000
PRIVATE_USE_END = 0xF8FF
QUERY_ATTEMPTS = 4
HIT_TEST_ANCESTOR_DEPTH = 4
MOVE_TOLERANCE_IN_PIXELS = 4
QUERY_RETRY_SECONDS = 0.25

ROLE_BY_CONTROL_TYPE = {
    50000: "btn", 50002: "check", 50003: "combo", 50004: "edit", 50005: "link",
    50007: "item", 50011: "menu", 50013: "radio", 50015: "slider", 50019: "tab",
    50020: "text", 50024: "tree", 50029: "row", 50030: "doc", 50031: "btn",
}
ROLES_WORTH_SHOWING_WITHOUT_NAME = {"edit", "doc", "combo"}
ICON_ROLES = {"btn", "menu", "item", "check", "tab", "link", "radio"}
MAX_ICON_SIZE_IN_PIXELS = 64
TEXT_PATTERN_ID = 10014
VALUE_PATTERN_ID = 10002
MAX_READ_CHARACTERS = 4000


@dataclass(frozen=True)
class ScreenPoint:
    x: int
    y: int
    expected_name: str = ""
    needs_hit_test: bool = True


class DesktopUserInterface:
    def __init__(self) -> None:
        comtypes.CoInitialize()
        self.client = comtypes.client.CreateObject(automation.CUIAutomation, interface=automation.IUIAutomation)
        self.cache_request = self.build_cache_request()
        self.condition = self.build_visible_control_condition()
        self.hidden_descendant_cache: dict = {}

    def build_cache_request(self):
        request = self.client.CreateCacheRequest()
        for property_id in (NAME_PROPERTY, CONTROL_TYPE_PROPERTY, BOUNDING_RECTANGLE_PROPERTY, VALUE_PROPERTY,
                            HELP_TEXT_PROPERTY, AUTOMATION_ID_PROPERTY, RUNTIME_ID_PROPERTY):
            request.AddProperty(property_id)
        return request

    def build_visible_control_condition(self):
        on_screen = self.client.CreatePropertyCondition(IS_OFFSCREEN_PROPERTY, False)
        role_conditions = [self.client.CreatePropertyCondition(CONTROL_TYPE_PROPERTY, control_type) for control_type in ROLE_BY_CONTROL_TYPE]
        any_role = role_conditions[0]
        for condition in role_conditions[1:]:
            any_role = self.client.CreateOrCondition(any_role, condition)
        return self.client.CreateAndCondition(on_screen, any_role)

    def observe_window(self, window_handle: int) -> list[ObservedElement]:
        found = self.find_visible_controls_with_retry(window_handle)
        hidden = self.hidden_runtime_ids(window_handle)
        raw_elements = (found.GetElement(index) for index in range(found.Length))
        on_top = (element for element in raw_elements if not hidden or runtime_id(element) not in hidden)
        elements = [described for described in map(describe_element, on_top) if described][:MAX_ELEMENTS]
        return give_unique_keys(name_icons_by_neighbours(drop_repeated_labels(elements)))

    def visible_titles(self, window_handle: int) -> list[str]:
        try:
            return visible_document_titles(self.client, lambda x, y: automation.tagPOINT(x, y), window_handle)
        except comtypes.COMError:
            return []

    def hidden_runtime_ids(self, window_handle: int) -> set[tuple]:
        try:
            return hidden_document_runtime_ids(self.client, lambda x, y: automation.tagPOINT(x, y), window_handle, self.hidden_descendant_cache)
        except comtypes.COMError:
            return set()

    def is_expected_element_at(self, point: ScreenPoint, window_handle: int) -> bool:
        if not point.needs_hit_test:
            return True
        hit = self.client.ElementFromPoint(automation.tagPOINT(point.x, point.y))
        hit_name = shorten(hit.CurrentName) if hit else ""
        if self.has_named_ancestor(hit, point.expected_name):
            return True
        if hit_name:
            return False
        return any(is_same_element_nearby(element, point) for element in self.observe_window(window_handle))

    def has_named_ancestor(self, element, expected_name: str) -> bool:
        walker = self.client.ControlViewWalker
        for _ in range(HIT_TEST_ANCESTOR_DEPTH):
            if element is None:
                return False
            if shorten(element.CurrentName) == expected_name:
                return True
            element = walker.GetParentElement(element)
        return False

    def read_text_at(self, point: ScreenPoint) -> str:
        element = self.client.ElementFromPoint(automation.tagPOINT(point.x, point.y))
        hit = element
        walker = self.client.ControlViewWalker
        for _ in range(HIT_TEST_ANCESTOR_DEPTH):
            if element is None:
                break
            text = read_element_text(element)
            if text:
                return text
            element = walker.GetParentElement(element)
        # Read-only labels (Calculator's "Display is 99") expose their text only as the name.
        name = hit.CurrentName if hit is not None else ""
        if name:
            return name
        raise LookupError("no readable text there")

    def find_visible_controls_with_retry(self, window_handle: int):
        for attempt in range(QUERY_ATTEMPTS):
            try:
                return self.find_visible_controls(window_handle)
            except comtypes.COMError:
                if attempt == QUERY_ATTEMPTS - 1:
                    raise
                control.sleep(QUERY_RETRY_SECONDS)

    def find_visible_controls(self, window_handle: int):
        root = self.client.ElementFromHandle(window_handle)
        return root.FindAllBuildCache(TREE_SCOPE_DESCENDANTS, self.condition, self.cache_request)


def is_same_element_nearby(element: ObservedElement, point: ScreenPoint) -> bool:
    target = element.target
    return target.expected_name == point.expected_name and abs(target.x - point.x) <= MOVE_TOLERANCE_IN_PIXELS and abs(target.y - point.y) <= MOVE_TOLERANCE_IN_PIXELS


def drop_repeated_labels(elements: list[ObservedElement]) -> list[ObservedElement]:
    kept: list[ObservedElement] = []
    for element in elements:
        is_label = element.description.startswith("text ")
        if is_label and kept and element.description[5:] in kept[-1].description:
            continue
        kept.append(element)
    return kept


def give_unique_keys(elements: list[ObservedElement]) -> list[ObservedElement]:
    occurrences: dict[str, int] = {}
    unique: list[ObservedElement] = []
    for element in elements:
        count = occurrences.get(element.stable_key, 0)
        occurrences[element.stable_key] = count + 1
        unique.append(ObservedElement(f"{element.stable_key}#{count}", element.description, element.target))
    return unique


def describe_element(element) -> ObservedElement | None:
    role = ROLE_BY_CONTROL_TYPE.get(element.CachedControlType, "?")
    name = shorten(element.CachedName) or fallback_name(element)
    value = shorten(read_cached_value(element))
    rectangle = element.CachedBoundingRectangle
    width, height = rectangle.right - rectangle.left, rectangle.bottom - rectangle.top
    is_icon = not name and not value and role in ICON_ROLES and 0 < width <= MAX_ICON_SIZE_IN_PIXELS and height <= MAX_ICON_SIZE_IN_PIXELS
    if width <= 0 or (not name and not value and not is_icon and role not in ROLES_WORTH_SHOWING_WITHOUT_NAME):
        return None
    center = ScreenPoint(x=(rectangle.left + rectangle.right) // 2, y=(rectangle.top + rectangle.bottom) // 2, expected_name=name)
    description = " ".join(part for part in (role, name, ICON_MARKER if is_icon else "", f"={value}" if value and value != name else "") if part)
    stable_key = f"{role}|{name}" if name else f"{role}|{center.x // 8}|{center.y // 8}"
    return ObservedElement(stable_key=stable_key, description=description, target=center)


def read_element_text(element) -> str:
    text_pattern = element.GetCurrentPattern(TEXT_PATTERN_ID)
    if text_pattern:
        return text_pattern.QueryInterface(automation.IUIAutomationTextPattern).DocumentRange.GetText(MAX_READ_CHARACTERS)
    value_pattern = element.GetCurrentPattern(VALUE_PATTERN_ID)
    if value_pattern:
        return value_pattern.QueryInterface(automation.IUIAutomationValuePattern).CurrentValue
    return ""


def fallback_name(element) -> str:
    for property_id in (HELP_TEXT_PROPERTY, AUTOMATION_ID_PROPERTY):
        try:
            value = element.GetCachedPropertyValue(property_id)
        except comtypes.COMError:
            continue
        if isinstance(value, str) and value.strip() and len(value) <= MAX_FALLBACK_NAME_LENGTH and not value.strip().isdigit():
            return shorten(value)
    return ""


def read_cached_value(element) -> str:
    try:
        value = element.GetCachedPropertyValue(VALUE_PROPERTY)
    except comtypes.COMError:
        return ""
    return value if isinstance(value, str) else ""


def shorten(text: str | None) -> str:
    visible = "".join(character for character in (text or "") if not PRIVATE_USE_START <= ord(character) <= PRIVATE_USE_END)
    cleaned = " ".join(visible.split())
    return cleaned if len(cleaned) <= MAX_NAME_LENGTH else cleaned[:MAX_NAME_LENGTH - 1] + "…"
