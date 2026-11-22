import json
import sys
import time
from pathlib import Path

import psutil
import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from q import send_with_autostart
from quicker.command_runner import CHEAT_SHEET
from quicker.daemon import PORT

ENCODING = tiktoken.get_encoding("cl100k_base")
LATENCY_SAMPLES = 20
MCP_TOOL_TEMPLATE = {"name": "", "description": "", "inputSchema": {"type": "object", "properties": {}, "required": []}}
VERB_ARGUMENTS = {
    "powershell": ["command"], "cmd": ["command"], "change_directory": ["path"], "print_directory": [],
    "list_directory": ["path"], "read_file": ["path", "start_line", "line_count"], "write_file": ["path", "content"],
    "find_files": ["pattern", "root"], "open": ["target"], "list_windows": [], "focus_window": ["title"],
    "snapshot_desktop": ["full"], "click": ["ref", "x", "y", "button", "double"], "fill": ["ref", "text"],
    "type_text": ["text"], "paste_text": ["text"], "press_keys": ["keys"], "scroll": ["amount"], "screenshot": [],
    "navigate": ["url"], "snapshot_page": ["full"], "page_text": [], "evaluate": ["expression"], "go_back": [],
    "browser_type": ["text"], "browser_key": ["key"], "wait": ["seconds", "kind", "text"], "more": ["handle"],
}


def count_tokens(text: str) -> int:
    return len(ENCODING.encode(text))


def mcp_style_tool_definitions() -> str:
    tools = []
    for name, arguments in VERB_ARGUMENTS.items():
        tool = json.loads(json.dumps(MCP_TOOL_TEMPLATE))
        tool["name"] = name
        tool["description"] = f"Use this tool to {name.replace('_', ' ')} on the user's computer. Returns the result as JSON."
        for argument in arguments:
            tool["inputSchema"]["properties"][argument] = {"type": "string", "description": f"The {argument.replace('_', ' ')} to use."}
        tool["inputSchema"]["required"] = arguments[:1]
        tools.append(tool)
    return json.dumps({"tools": tools}, indent=2)


def mcp_style_snapshot(compact_snapshot: str) -> str:
    nodes = []
    for line in compact_snapshot.splitlines()[1:]:
        ref, _, rest = line.partition(" ")
        role, _, name = rest.partition(" ")
        nodes.append({"ref": ref, "role": role, "name": name, "enabled": True, "focusable": True, "bounds": {"x": 0, "y": 0, "width": 0, "height": 0}})
    return json.dumps({"content": [{"type": "text", "text": json.dumps({"snapshot": nodes}, indent=2)}]}, indent=2)


def measure_latency(script: str) -> float:
    started = time.perf_counter()
    for _ in range(LATENCY_SAMPLES):
        send_with_autostart(script)
    return (time.perf_counter() - started) / LATENCY_SAMPLES * 1000


def daemon_memory_in_megabytes() -> float:
    for connection in psutil.net_connections(kind="tcp"):
        if connection.laddr and connection.laddr.port == PORT and connection.status == psutil.CONN_LISTEN:
            return psutil.Process(connection.pid).memory_info().rss / 1_048_576
    return 0.0


def print_row(label: str, mcp_tokens: int, quicker_tokens: int) -> None:
    saving = 100 * (1 - quicker_tokens / mcp_tokens) if mcp_tokens else 0
    print(f"{label:<44}{mcp_tokens:>10}{quicker_tokens:>10}{saving:>9.1f}%")


def run_calculator_task() -> tuple[int, int, int]:
    send_with_autostart("focus calculator; click Clear; see!")
    full = send_with_autostart("see!")
    steps = ["click Seven", "click Plus", "click Five", "click Equals"]
    mcp_tokens = sum(count_tokens(json.dumps({"content": [{"type": "text", "text": "Clicked."}]})) + count_tokens(mcp_style_snapshot(full)) for _ in steps)
    batched = send_with_autostart("; ".join(steps) + "; see")
    return mcp_tokens, count_tokens(batched), len(steps)


def main() -> None:
    print(f"{'measure':<44}{'MCP-style':>10}{'quicker':>10}{'saved':>10}")
    print_row("tool definitions sent every turn", count_tokens(mcp_style_tool_definitions()), count_tokens(CHEAT_SHEET))
    full_page = send_with_autostart("web http://127.0.0.1:5500")
    print_row("page observation (first look)", count_tokens(mcp_style_snapshot(full_page)), count_tokens(full_page))
    print_row("page observation (nothing changed)", count_tokens(mcp_style_snapshot(full_page)), count_tokens(send_with_autostart("page")))
    mcp_tokens, quicker_tokens, step_count = run_calculator_task()
    print_row(f"calculator 7+5= ({step_count} actions + observe)", mcp_tokens, quicker_tokens)
    print(f"\nround trips for calculator task: MCP-style {step_count}, quicker 1")
    print(f"latency per call, warm (pwd): {measure_latency('pwd'):.1f} ms")
    print(f"latency per call, desktop delta see: {measure_latency('focus calculator; see'):.1f} ms")
    print(f"latency per call, browser delta page: {measure_latency('page'):.1f} ms")
    print(f"daemon memory (RSS): {daemon_memory_in_megabytes():.1f} MB")


if __name__ == "__main__":
    main()
