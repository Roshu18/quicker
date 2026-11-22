from comtypes import COMError

TREE_SCOPE_DESCENDANTS = 4
CONTROL_TYPE_PROPERTY = 30003
NAME_PROPERTY = 30005
CONTAINER_CONTROL_TYPES = (50008, 50028, 50023, 50036)
ITEM_CONTAINER_PATTERN_ID = 10019
VIRTUALIZED_ITEM_PATTERN_ID = 10020
SCROLL_ITEM_PATTERN_ID = 10017
MAX_SCANNED_ITEMS = 20000


def reveal_item(client, automation, window_handle: int, wanted: str) -> str:
    for container in item_containers(client, window_handle):
        item = find_item(automation, container, wanted)
        if item is not None:
            bring_into_view(automation, item)
            return item.CurrentName
    raise LookupError(f"no list item named {wanted!r} in any virtualized list")


def item_containers(client, window_handle: int) -> list:
    root = client.ElementFromHandle(window_handle)
    conditions = [client.CreatePropertyCondition(CONTROL_TYPE_PROPERTY, control_type) for control_type in CONTAINER_CONTROL_TYPES]
    any_container = conditions[0]
    for condition in conditions[1:]:
        any_container = client.CreateOrCondition(any_container, condition)
    found = root.FindAll(TREE_SCOPE_DESCENDANTS, any_container)
    return [found.GetElement(index) for index in range(found.Length)]


def item_container_pattern(automation, container):
    raw = container.GetCurrentPattern(ITEM_CONTAINER_PATTERN_ID)
    return raw.QueryInterface(automation.IUIAutomationItemContainerPattern) if raw else None


def find_item(automation, container, wanted: str):
    pattern = item_container_pattern(automation, container)
    if pattern is None:
        return None
    try:
        exact = pattern.FindItemByProperty(None, NAME_PROPERTY, wanted)
        if exact:
            return exact
    except COMError:
        pass
    return scan_for_partial_match(pattern, wanted.lower())


def scan_for_partial_match(pattern, needle: str):
    item = None
    for _ in range(MAX_SCANNED_ITEMS):
        try:
            item = pattern.FindItemByProperty(item, 0, None)
        except COMError:
            return None
        if not item:
            return None
        try:
            if needle in (item.CurrentName or "").lower():
                return item
        except COMError:
            continue
    return None


def bring_into_view(automation, item) -> None:
    virtualized = item.GetCurrentPattern(VIRTUALIZED_ITEM_PATTERN_ID)
    if virtualized:
        virtualized.QueryInterface(automation.IUIAutomationVirtualizedItemPattern).Realize()
    scroll = item.GetCurrentPattern(SCROLL_ITEM_PATTERN_ID)
    if scroll:
        scroll.QueryInterface(automation.IUIAutomationScrollItemPattern).ScrollIntoView()
