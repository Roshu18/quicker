"""Faster panel tasks: a warm Claude Code session, and record-and-replay of successful tasks.

Most agent time is model round trips (OSWorld-Human, arXiv 2506.16042). Two ways to cut them without a
custom model:
  * keep one Claude Code process running, so a task skips the ~4 s cold start and remembers context;
  * save the Quicker scripts of a task that succeeded and replay them for the same request with no model
    call, falling back to the model as soon as any step fails (SkillDroid, arXiv 2604.14872; Agentic Plan
    Caching, arXiv 2506.14852).
"""

import json
import re
import subprocess
import threading
import time
from pathlib import Path

from quicker import control

TOOL = "mcp__quicker__computer"
SKILLS = control.HOME / "skills.json"
MAX_SKILLS = 200
# Refs such as "click 12", "fill w3" or "point o4" point at one observation and go stale between runs.
STALE_REF = re.compile(r"\b(click|rclick|dclick|press|fill|set|value|point|circle|iclick|reveal)\s+[wovm]?\d+\b", re.I)
READ_ONLY = re.compile(r"^\s*(help|rules|see!?|page!?|wins!?|ocr!?|boxes!?|text|macros)\s*$", re.I)


def normalize(mode: str, text: str) -> str:
    words = re.sub(r"[^\w\s×*+\-/=.]", " ", text.lower()).split()
    return mode + "|" + " ".join(words)


def load_skills() -> dict:
    try:
        data = json.loads(SKILLS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_skills(skills: dict) -> None:
    control.HOME.mkdir(parents=True, exist_ok=True)
    if len(skills) > MAX_SKILLS:
        keep = sorted(skills.items(), key=lambda kv: kv[1].get("used", 0), reverse=True)[:MAX_SKILLS]
        skills = dict(keep)
    tmp = SKILLS.with_suffix(".tmp")
    tmp.write_text(json.dumps(skills, indent=1), encoding="utf-8")
    tmp.replace(SKILLS)


def replayable(scripts: list[str]) -> list[str] | None:
    """Scripts worth saving: at least one action, no stale refs. Pure look-ups are dropped."""
    kept = []
    for script in scripts:
        if STALE_REF.search(script):
            return None
        lines = [part for part in re.split(r";|\n", script) if part.strip()]
        if lines and all(READ_ONLY.match(part) for part in lines):
            continue
        kept.append(script)
    return kept or None


def remember(mode: str, text: str, scripts: list[str]) -> bool:
    kept = replayable(scripts)
    if not kept:
        return False
    skills = load_skills()
    skills[normalize(mode, text)] = {"scripts": kept, "saved": time.time(), "used": 0}
    save_skills(skills)
    return True


def forget(mode: str, text: str) -> None:
    skills = load_skills()
    if skills.pop(normalize(mode, text), None) is not None:
        save_skills(skills)


def replay(mode: str, text: str, send, events, cancelled) -> bool:
    """Run a saved task. Returns True when every step succeeded; False means ask the model instead."""
    skill = load_skills().get(normalize(mode, text))
    if not skill:
        return False
    events.put((cancelled, "step", "Replaying saved steps…"))
    for script in skill["scripts"]:
        if cancelled.is_set():
            return False
        try:
            reply = send(script)
        except OSError:
            return False
        if reply.startswith("!") or "\n!" in reply:
            forget(mode, text)  # the app changed; let the model redo it and save a fresh copy
            events.put((cancelled, "step", "Saved steps failed; asking Claude…"))
            return False
        events.put((cancelled, "step", script.split(";")[0].strip()[:90]))
    skill["used"] = skill.get("used", 0) + 1
    skills = load_skills()
    skills[normalize(mode, text)] = skill
    save_skills(skills)
    return True


class WarmSession:
    """One long-running Claude Code process fed tasks as stream-json messages."""

    def __init__(self, command_builder):
        self.build = command_builder
        self.proc = None
        self.model = None
        self.lock = threading.Lock()

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, model: str = "default") -> None:
        with self.lock:
            if self.alive() and self.model == model:
                return
            self.stop()
            self.proc = subprocess.Popen(
                self.build(model),
                cwd=str(Path.home()),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.model = model

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def ask(self, prompt: str, on_event, cancelled) -> dict:
        """Send one task; stream events until its result. Returns scripts run, tool errors and the result."""
        proc = self.proc
        outcome = {"kind": "failed", "text": "Claude Code stopped", "scripts": [], "errors": 0}
        if proc is None or proc.poll() is not None:
            return outcome
        try:
            proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": prompt}}) + "\n")
            proc.stdin.flush()
        except OSError:
            return outcome
        for line in proc.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            if kind == "assistant":
                for part in event.get("message", {}).get("content", []):
                    if part.get("type") == "tool_use" and part.get("name") == TOOL:
                        outcome["scripts"].append(str(part.get("input", {}).get("script", "")))
            elif kind == "user":
                for part in event.get("message", {}).get("content", []) or []:
                    if isinstance(part, dict) and part.get("type") == "tool_result" and part.get("is_error"):
                        outcome["errors"] += 1
            on_event(event)
            if kind == "result":
                text = str(event.get("result") or "").strip()
                ok = not event.get("is_error") and event.get("subtype") == "success"
                outcome.update(kind="done" if ok else "failed", text=text or str(event.get("subtype", "")))
                return outcome
        if cancelled.is_set():
            outcome["text"] = "Stopped"
        return outcome
