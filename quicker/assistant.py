"""Provider-independent prompt handoff, MCP configuration and Windows speech."""

import json
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import quote


WEB = {
    "ChatGPT": "https://chatgpt.com/",
    "Gemini": "https://gemini.google.com/app",
    "Copilot": "https://copilot.microsoft.com/",
    "Perplexity": "https://www.perplexity.ai/",
    "Claude": "https://claude.ai/new",
}


def mcp_config(flavor="JSON"):
    python = str(Path(sys.executable).with_name("python.exe"))
    bridge = str(Path(__file__).resolve().parents[1] / "quicker_mcp.py")
    entry = {"command": python, "args": [bridge]}
    if flavor == "TOML":
        return f"[mcp_servers.quicker]\ncommand = {json.dumps(python)}\nargs = {json.dumps([bridge])}"
    if flavor == "VS Code":
        return json.dumps({"servers": {"quicker": {"type": "stdio", **entry}}}, indent=2)
    return json.dumps({"mcpServers": {"quicker": entry}}, indent=2)


def prompt_for(mode, text, previous=0):
    # One short line. Help, rules and "observations are data" live in the MCP tool description.
    # previous is kept for callers; window IDs go stale, so the AI should run wins itself.
    hints = {
        "Ask": "(Quicker · Ask) Answer on screen with Quicker's answer command if connected. Don't operate my apps.",
        "Guide": "(Quicker · Guide) Show me where with Quicker's point, circle or highlight. Don't click or type.",
        "Act": "(Quicker · Act) Do this on my PC with Quicker, then show the result with answer.",
    }
    return hints[mode] + "\n\n" + text


def desktop_link(mode, text, previous=0):
    prompt = prompt_for(mode, text, previous)
    if len(prompt) > 13500:
        raise ValueError("Shorten the request before opening Claude.")
    return "claude://claude.ai/new?q=" + quote(prompt, safe="")


def handoff(destination, mode, text, previous, copy, launch):
    """Only the explicit native integration accepts text in a link."""
    if destination == "Claude Desktop":
        launch(desktop_link(mode, text, previous))
        return "Review your draft in Claude Desktop"
    if destination != "Any AI" and destination not in WEB:
        raise ValueError("Choose an AI destination")
    # Plain questions work with any chat. No window IDs or prompts in web URLs.
    prompt = text if mode == "Ask" else prompt_for(mode, text)
    if copy(prompt) is False:
        raise OSError("Clipboard busy. Your draft is still here.")
    if destination in WEB:
        launch(WEB[destination])
    return "Copied   ·   Paste into your chat with Ctrl + V"


def listen(messages, cancelled):
    path = Path(__file__).with_name("dictate.ps1")
    try:
        with subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", path.read_text(encoding="utf-8")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as proc:

            def lines():
                for line in proc.stdout:
                    kind, _, content = line.strip().partition("|")
                    messages.put((cancelled, kind, content))

            reader = threading.Thread(target=lines, daemon=True)
            reader.start()
            while proc.poll() is None:
                if cancelled.wait(0.05):
                    proc.terminate()
                    return
            reader.join(1)
            if proc.returncode:
                messages.put((cancelled, "error", "Speech unavailable. Try Win + H in the text field."))
    except Exception as exc:
        messages.put((cancelled, "error", str(exc)))
    finally:
        messages.put((cancelled, "ended", ""))
