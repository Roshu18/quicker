"""A manual desktop task window. No prompt, reply or screen content is persisted."""

import json
import os
import time
from quicker import control

FILE = control.HOME / "task.json"


def store(state):
    control.HOME.mkdir(exist_ok=True, parents=True)
    tmp = FILE.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state), encoding="ascii")
    tmp.replace(FILE)


def start():
    store(
        dict(
            start=time.time(),
            calls=0,
            last="Awaiting AI",
            limit=control.preferences()["turns"],
            generation=control.generation(),
        )
    )


def read():
    try:
        state = json.loads(FILE.read_text(encoding="ascii"))
        if (
            isinstance(state["last"], str)
            and type(state["limit"]) is int
            and type(state["calls"]) is int
            and time.time() - state["start"] < 1800
            and state["generation"] == control.generation()
        ):
            return state
    except (OSError, ValueError, TypeError, KeyError):
        pass


def count(verb):
    from quicker.review import confirm

    state = read()
    if not state or "end" in state:
        return
    # Bypass mode ("Allow always") also skips the call-limit prompt.
    if state["calls"] >= state["limit"] and control.preferences()["review"] != "always":
        try:
            confirm("Quicker call limit reached", "Continue this desktop task for another block of Quicker calls?")
        except Exception:
            control.stop()
            raise
        state["limit"] += control.preferences()["turns"]
    state["calls"] += 1
    state["last"] = verb
    store(state)


def finish():
    state = read()
    if state:
        state.update(end=time.time(), last="Answered")
        store(state)
