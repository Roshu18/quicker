from dataclasses import dataclass, field
from typing import Any

UNCHANGED_MARKER = "="
DEFAULT_OUTPUT_BUDGET_IN_CHARACTERS = 1500


@dataclass(frozen=True)
class ObservedElement:
    stable_key: str
    description: str
    target: Any


@dataclass
class SurfaceSnapshot:
    lines_by_ref: dict[str, str] = field(default_factory=dict)
    targets_by_ref: dict[str, Any] = field(default_factory=dict)


class SnapshotStore:
    def __init__(self, ref_prefix: str) -> None:
        self.ref_prefix = ref_prefix
        self.previous = SurfaceSnapshot()
        self.refs_by_key: dict[str, str] = {}
        self.next_ref_number = 1

    def observe(self, elements: list[ObservedElement], wants_full: bool) -> str:
        current = self.build_snapshot(elements)
        previous, self.previous = self.previous, current
        if wants_full or not previous.lines_by_ref:
            return render_full(current) or "(empty)"
        return render_delta(previous, current)

    def build_snapshot(self, elements: list[ObservedElement]) -> SurfaceSnapshot:
        snapshot = SurfaceSnapshot()
        for element in elements:
            ref = self.ref_for_key(element.stable_key)
            if ref in snapshot.lines_by_ref:
                continue
            snapshot.lines_by_ref[ref] = f"{ref} {element.description}"
            snapshot.targets_by_ref[ref] = element.target
        return snapshot

    def ref_for_key(self, stable_key: str) -> str:
        if stable_key not in self.refs_by_key:
            self.refs_by_key[stable_key] = f"{self.ref_prefix}{self.next_ref_number}"
            self.next_ref_number += 1
        return self.refs_by_key[stable_key]

    def reset(self) -> None:
        self.previous = SurfaceSnapshot()
        self.refs_by_key = {}

    def find_target(self, ref: str) -> Any:
        if ref not in self.previous.targets_by_ref:
            raise LookupError(f"unknown ref {ref}; look again first")
        return self.previous.targets_by_ref[ref]

    def has_ref(self, ref: str) -> bool:
        return ref in self.previous.targets_by_ref

    def full_text(self) -> str:
        return render_full(self.previous)


def render_full(snapshot: SurfaceSnapshot) -> str:
    return "\n".join(snapshot.lines_by_ref.values())


def render_delta(previous: SurfaceSnapshot, current: SurfaceSnapshot) -> str:
    removed = [ref for ref in previous.lines_by_ref if ref not in current.lines_by_ref]
    added = [line for ref, line in current.lines_by_ref.items() if previous.lines_by_ref.get(ref) != line]
    if not removed and not added:
        return UNCHANGED_MARKER
    removed_line = ["-" + " ".join(removed)] if removed else []
    return "\n".join(removed_line + ["+" + line for line in added])


class OutputBudget:
    def __init__(self, limit_in_characters: int = DEFAULT_OUTPUT_BUDGET_IN_CHARACTERS) -> None:
        self.limit_in_characters = limit_in_characters
        self.overflow_by_handle: dict[int, str] = {}
        self.next_handle = 1

    def fit(self, text: str) -> str:
        if len(text) <= self.limit_in_characters:
            return text
        cut_at = text.rfind("\n", 0, self.limit_in_characters)
        cut_at = cut_at if cut_at > self.limit_in_characters // 2 else self.limit_in_characters
        handle = self.store_overflow(text[cut_at:])
        return f"{text[:cut_at]}\n…[+{len(text) - cut_at} chars: more {handle}]"

    def store_overflow(self, text: str) -> int:
        handle = self.next_handle
        self.overflow_by_handle[handle] = text
        self.next_handle += 1
        return handle

    def take_overflow(self, handle: int) -> str:
        if handle not in self.overflow_by_handle:
            raise LookupError(f"no overflow {handle}")
        return self.fit(self.overflow_by_handle.pop(handle).lstrip("\n"))
