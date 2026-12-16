"""Review sensitive commands locally. This layer cannot sandbox arbitrary code."""

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from quicker import control

RISK = re.compile(
    r"\b(send|submit|publish|post|purchase|pay|buy|order now|delete|remove|erase|trash|"
    r"empty recycle bin|format|rm|del|rmdir|unlink|drop|wipe|transfer|confirm|commit|push)\b",
    re.I,
)
ALLOW_ALWAYS = 2  # review card exit code for "Allow always"
ACTIVATE = {"click", "rclick", "dclick", "press", "iclick"}
CODE = {"ps", "sh", "py", "js"}
INPUT = ACTIVATE | {"key", "wkey", "type", "paste", "fill", "set", "scroll", "open", "focus", "filepick", "wtype"}


def reason(session, command):
    verb = command.verb.rstrip("!")
    args = command.arguments
    if verb in CODE:
        return "Run code with your permissions"
    if verb == "attach" and args and args[-1].lower() == "restart":
        return "Restart app; unsaved work may be lost"
    if verb == "write" and args and session.resolve_path(args[0]).exists():
        return "Overwrite a file"
    if verb == "filepick" and args and args[0].lower() == "save":
        return "Save a file"
    if verb in ("key", "wkey"):
        if any(re.search(r"(^|\+)(enter|return|del|delete)$|^ctrl\+shift\+s$", x, re.I) for x in args):
            if any(re.search(r"(^|\+)(del|delete)$", x, re.I) for x in args):
                return "This key may delete the selected item."
            return "This shortcut may submit a form or confirm an action."
    if verb in ("type", "paste", "fill", "wtype") and any("\n" in x or "\r" in x for x in args):
        return "Multi-line input may submit a message"
    if verb in ACTIVATE and args:
        if verb == "iclick" or (len(args) >= 2 and args[0].lstrip("-").isdigit()):
            return "Click at screen coordinates"
        for store in (
            session.desktop_snapshots,
            session.page_snapshots,
            session.ocr_snapshots,
            session.box_snapshots,
        ):
            label = store.previous.lines_by_ref.get(args[0])
            if label:
                if store is session.box_snapshots or RISK.search(label):
                    return f"Activate {label[:120]}"
                return ""
        if RISK.search(" ".join(args)):
            return "Sensitive control"
    if (
        verb == "open"
        and args
        and (
            Path(args[0]).suffix.lower() in {".bat", ".cmd", ".ps1", ".vbs", ".lnk", ".py", ".js"}
            or ":" in args[0]
            and not re.match(r"(?i)^(https?://|[a-z]:[\\/])", args[0])
        )
    ):
        return "Open a script or protocol"
    return ""


def confirm(title, details):
    with subprocess.Popen(
        [sys.executable, "-m", "quicker.review"],
        cwd=Path(__file__).resolve().parents[1],
        stdin=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as proc:
        try:
            proc.stdin.write(json.dumps([title, details]).encode())
            proc.stdin.close()
            while proc.poll() is None:
                control.sleep(0.05)
            if proc.returncode == ALLOW_ALWAYS:
                # The user chose bypass mode on the card: stop asking until they switch it back.
                values = control.preferences()
                values["review"] = "always"
                control.save(values)
                if hasattr(control.local, "options"):
                    control.local.options["review"] = "always"
            elif proc.returncode != 0:
                raise PermissionError("review declined or expired")
        finally:
            if proc.poll() is None:
                proc.kill()


def audit(command, status, started):
    # Arguments may contain private text. Keep only the verb and execution metadata.
    control.HOME.mkdir(exist_ok=True, parents=True)
    path = control.HOME / "actions.jsonl"
    if path.exists() and path.stat().st_size > 2_000_000:
        path.replace(path.with_suffix(".previous.jsonl"))
    row = dict(
        time=time.time(), verb=command.verb[:32], status=status, ms=round((time.monotonic() - started) * 1000, 1)
    )
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(row) + "\n")


def prompt():
    from quicker.review_card import ask

    return ask(*json.loads(sys.stdin.buffer.read()))


if __name__ == "__main__":
    sys.exit(prompt())
