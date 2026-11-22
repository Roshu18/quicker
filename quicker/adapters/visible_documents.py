import time

from comtypes import COMError

TREE_SCOPE_DESCENDANTS = 4
CONTROL_TYPE_PROPERTY = 30003
DOCUMENT_CONTROL_TYPE = 50030
RUNTIME_ID_PROPERTY = 30000
WINDOW_SAMPLE_FRACTIONS = ((0.5, 0.5), (0.25, 0.3), (0.75, 0.3), (0.25, 0.8), (0.75, 0.8))
MAX_ANCESTOR_STEPS = 120
DESCENDANT_CACHE_SECONDS = 10


def runtime_id(element) -> tuple:
    value = element.GetCachedPropertyValue(RUNTIME_ID_PROPERTY)
    return tuple(value) if value else ()


def hidden_document_runtime_ids(client, make_point, window_handle: int, cache: dict) -> set[tuple]:
    root = client.ElementFromHandle(window_handle)
    documents = root.FindAll(TREE_SCOPE_DESCENDANTS, client.CreatePropertyCondition(CONTROL_TYPE_PROPERTY, DOCUMENT_CONTROL_TYPE))
    if documents.Length < 2:
        return set()
    by_id = {tuple(documents.GetElement(index).GetRuntimeId()): documents.GetElement(index) for index in range(documents.Length)}
    visible = documents_under_sample_points(client, make_point, root, set(by_id))
    hidden: set[tuple] = set()
    for document_id, document in by_id.items():
        if document_id not in visible:
            hidden |= cached_descendant_ids(client, document, cache)
    return hidden


def documents_under_sample_points(client, make_point, root, document_ids: set[tuple]) -> set[tuple]:
    rectangle = root.CurrentBoundingRectangle
    width, height = rectangle.right - rectangle.left, rectangle.bottom - rectangle.top
    walker = client.ControlViewWalker
    found: set[tuple] = set()
    for fraction_x, fraction_y in WINDOW_SAMPLE_FRACTIONS:
        element = client.ElementFromPoint(make_point(int(rectangle.left + width * fraction_x), int(rectangle.top + height * fraction_y)))
        for _ in range(MAX_ANCESTOR_STEPS):
            if not element:
                break
            try:
                identifier = tuple(element.GetRuntimeId())
                element = walker.GetParentElement(element)
            except (COMError, ValueError):
                break
            if identifier in document_ids:
                found.add(identifier)
    return found


def cached_descendant_ids(client, document, cache: dict) -> set[tuple]:
    key = tuple(document.GetRuntimeId())
    stored = cache.get(key)
    if stored and time.monotonic() - stored[0] < DESCENDANT_CACHE_SECONDS:
        return stored[1]
    identifiers = descendant_runtime_ids(client, document)
    cache[key] = (time.monotonic(), identifiers)
    return identifiers


def descendant_runtime_ids(client, document) -> set[tuple]:
    request = client.CreateCacheRequest()
    request.AddProperty(RUNTIME_ID_PROPERTY)
    found = document.FindAllBuildCache(TREE_SCOPE_DESCENDANTS, client.CreateTrueCondition(), request)
    identifiers = {runtime_id(found.GetElement(index)) for index in range(found.Length)}
    identifiers.add(tuple(document.GetRuntimeId()))
    return identifiers


def visible_document_titles(client, make_point, window_handle: int) -> list[str]:
    root = client.ElementFromHandle(window_handle)
    documents = root.FindAll(TREE_SCOPE_DESCENDANTS, client.CreatePropertyCondition(CONTROL_TYPE_PROPERTY, DOCUMENT_CONTROL_TYPE))
    by_id = {tuple(documents.GetElement(index).GetRuntimeId()): documents.GetElement(index) for index in range(documents.Length)}
    visible = documents_under_sample_points(client, make_point, root, set(by_id))
    return [by_id[identifier].CurrentName for identifier in visible if by_id[identifier].CurrentName]
