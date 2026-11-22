import comtypes

from quicker.adapters.desktop_ui import BOUNDING_RECTANGLE_PROPERTY, NAME_PROPERTY, TREE_SCOPE_DESCENDANTS, ScreenPoint, automation

INVOKE_PATTERN_ID = 10000
EXPAND_COLLAPSE_PATTERN_ID = 10005
SELECTION_ITEM_PATTERN_ID = 10010
TOGGLE_PATTERN_ID = 10015
LEGACY_ACCESSIBLE_PATTERN_ID = 10018
VALUE_PATTERN_ID = 10002
EXPANDED_STATE = 1


class PatternUnavailable(LookupError):
    pass


def find_live_element(client, window_handle: int, point: ScreenPoint):
    if not point.expected_name:
        return client.ElementFromPoint(automation.tagPOINT(point.x, point.y))
    root = client.ElementFromHandle(window_handle)
    condition = client.CreatePropertyCondition(NAME_PROPERTY, point.expected_name)
    found = root.FindAll(TREE_SCOPE_DESCENDANTS, condition)
    candidates = [found.GetElement(index) for index in range(found.Length)]
    if not candidates:
        raise LookupError(f"{point.expected_name!r} is gone; look again")
    return min(candidates, key=lambda element: distance_to(element, point))


def distance_to(element, point: ScreenPoint) -> int:
    rectangle = element.GetCurrentPropertyValue(BOUNDING_RECTANGLE_PROPERTY)
    if not rectangle or len(rectangle) < 4:
        return 10 ** 9
    center_x, center_y = rectangle[0] + rectangle[2] / 2, rectangle[1] + rectangle[3] / 2
    return int(abs(center_x - point.x) + abs(center_y - point.y))


def pattern(element, pattern_id: int, interface):
    raw = element.GetCurrentPattern(pattern_id)
    return raw.QueryInterface(interface) if raw else None


def press_element(element) -> str:
    if invoke := pattern(element, INVOKE_PATTERN_ID, automation.IUIAutomationInvokePattern):
        invoke.Invoke()
        return "invoked"
    if toggle := pattern(element, TOGGLE_PATTERN_ID, automation.IUIAutomationTogglePattern):
        toggle.Toggle()
        return "toggled"
    if selection := pattern(element, SELECTION_ITEM_PATTERN_ID, automation.IUIAutomationSelectionItemPattern):
        selection.Select()
        return "selected"
    if expander := pattern(element, EXPAND_COLLAPSE_PATTERN_ID, automation.IUIAutomationExpandCollapsePattern):
        expander.Collapse() if expander.CurrentExpandCollapseState == EXPANDED_STATE else expander.Expand()
        return "expanded/collapsed"
    if legacy := pattern(element, LEGACY_ACCESSIBLE_PATTERN_ID, automation.IUIAutomationLegacyIAccessiblePattern):
        legacy.DoDefaultAction()
        return "default action"
    raise PatternUnavailable("control has no press action; use click")


def set_element_value(element, text: str) -> None:
    value = pattern(element, VALUE_PATTERN_ID, automation.IUIAutomationValuePattern)
    if value is None:
        raise PatternUnavailable("control has no settable value; use fill")
    try:
        value.SetValue(text)
    except comtypes.COMError as error:
        raise PatternUnavailable(f"value is read-only ({error.args[0]:#x}); use fill") from error
