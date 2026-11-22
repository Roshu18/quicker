import json
import subprocess
import sys
import time
from pathlib import Path

import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from q import send_with_autostart
from quicker.command_runner import CHEAT_SHEET

ENCODING = tiktoken.get_encoding("cl100k_base")
PAGES = {"https://en.wikipedia.org/wiki/Model_Context_Protocol": "Anthropic", "https://github.com/microsoft/playwright-mcp": "Issues"}


def count_tokens(text: str) -> int:
    return len(ENCODING.encode(text))


class PlaywrightMcpClient:
    def __init__(self, cli_path: Path) -> None:
        self.process = subprocess.Popen(["node", str(cli_path), "--headless", "--isolated", "--browser", "chrome"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, encoding="utf-8")
        self.next_id = 1
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "benchmark", "version": "1"}})
        self.notify("notifications/initialized")

    def notify(self, method: str) -> None:
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict) -> dict:
        message_id = self.next_id
        self.next_id += 1
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": message_id, "method": method, "params": params}) + "\n")
        self.process.stdin.flush()
        while True:
            reply = json.loads(self.process.stdout.readline())
            if reply.get("id") == message_id:
                return reply.get("result", reply)

    def call(self, tool: str, arguments: dict) -> tuple[str, float]:
        started = time.perf_counter()
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        text = "\n".join(part.get("text", "") for part in result.get("content", []))
        return text, time.perf_counter() - started

    def close(self) -> None:
        self.process.kill()


def first_link_ref(snapshot_text: str, link_name: str) -> str:
    for line in snapshot_text.splitlines():
        if f'link "{link_name}' in line and "[ref=" in line:
            return line.split("[ref=")[1].split("]")[0]
    raise LookupError("no link ref in snapshot")


def first_quicker_link(page_text: str, link_name: str) -> str:
    for line in page_text.splitlines():
        if line.startswith("w") and f" link {link_name}" in line:
            return line.split(" ")[0]
    raise LookupError("no link in quicker page")


def read_everything(first_reply: str) -> str:
    parts = [first_reply]
    while "more " in parts[-1] and parts[-1].rstrip().endswith("]"):
        handle = parts[-1].rstrip().rsplit("more ", 1)[1].rstrip("]")
        parts.append(send_with_autostart(f"more {handle}"))
    return "\n".join(parts)


def timed_quicker(script: str) -> tuple[str, float]:
    started = time.perf_counter()
    reply = send_with_autostart(script)
    return reply, time.perf_counter() - started


def main(cli_path: Path) -> None:
    client = PlaywrightMcpClient(cli_path)
    tools = client.request("tools/list", {})
    tool_definitions = json.dumps(tools.get("tools", []))
    print(f"{'measure':<46}{'playwright-mcp':>16}{'quicker':>10}")
    print(f"{'tool definitions (sent every turn)':<46}{count_tokens(tool_definitions):>16}{count_tokens(CHEAT_SHEET):>10}   ({len(tools.get('tools', []))} tools vs 1 help text)")
    for url, link_name in PAGES.items():
        navigate_text, navigate_seconds = client.call("browser_navigate", {"url": url})
        snapshot_text, snapshot_seconds = client.call("browser_snapshot", {})
        click_text, click_seconds = client.call("browser_click", {"element": "first link", "target": first_link_ref(snapshot_text, link_name)})
        quicker_open, quicker_open_seconds = timed_quicker(f"web {url}")
        quicker_full_controls = read_everything(quicker_open)
        quicker_text = read_everything(send_with_autostart("text"))
        quicker_again, quicker_again_seconds = timed_quicker("page")
        quicker_click, quicker_click_seconds = timed_quicker(f"click {first_quicker_link(quicker_full_controls, link_name)}")
        name = url.split("//")[1][:30]
        print(f"[{name}]")
        print(f"{'  navigate reply':<46}{count_tokens(navigate_text):>16}{count_tokens(quicker_open):>10}   {navigate_seconds:.2f}s vs {quicker_open_seconds:.2f}s")
        print(f"{'  full first look: controls + headings':<46}{count_tokens(snapshot_text):>16}{count_tokens(quicker_full_controls):>10}   (playwright snapshot includes text)")
        print(f"{'  full first look: controls + page text':<46}{count_tokens(snapshot_text):>16}{count_tokens(quicker_full_controls) + count_tokens(quicker_text):>10}")
        print(f"{'  look again, nothing changed':<46}{count_tokens(snapshot_text):>16}{count_tokens(quicker_again):>10}   {snapshot_seconds:.2f}s vs {quicker_again_seconds:.2f}s")
        print(f"{'  click ' + repr(link_name) + ' (reply incl. new state)':<46}{count_tokens(click_text):>16}{count_tokens(quicker_click):>10}   {click_seconds:.2f}s vs {quicker_click_seconds:.2f}s")
        print(f"{'    playwright click reply starts':<46} {click_text[:90]!r}")
    client.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
