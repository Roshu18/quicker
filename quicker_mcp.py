import json
import sys

from q import send_with_autostart

PROTOCOL_VERSION = "2025-06-18"
TOOL_NAME = "computer"
TOOL = {
    "name": TOOL_NAME,
    "description": ("Use this Windows PC: apps, desktop UI, browser, terminal, files and app APIs. "
                    "Send Quicker commands separated by ';'. Call with script 'help' once to learn the commands."),
    "inputSchema": {
        "type": "object",
        "properties": {"script": {"type": "string", "description": "Quicker commands, e.g. 'focus notepad; type hello; see'"}},
        "required": ["script"],
    },
}


def respond(message_id, result: dict | None = None, error: dict | None = None) -> None:
    reply = {"jsonrpc": "2.0", "id": message_id}
    reply.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(reply) + "\n")
    sys.stdout.flush()


def handle(message: dict) -> None:
    method, message_id = message.get("method"), message.get("id")
    if message_id is None:
        return
    if method == "initialize":
        respond(message_id, {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                             "serverInfo": {"name": "quicker", "version": "1.0.0"}})
    elif method == "tools/list":
        respond(message_id, {"tools": [TOOL]})
    elif method == "tools/call":
        respond(message_id, call_tool(message.get("params", {})))
    elif method == "ping":
        respond(message_id, {})
    else:
        respond(message_id, error={"code": -32601, "message": f"unknown method {method}"})


def call_tool(params: dict) -> dict:
    if params.get("name") != TOOL_NAME:
        return {"content": [{"type": "text", "text": f"unknown tool {params.get('name')}"}], "isError": True}
    reply = send_with_autostart(params.get("arguments", {}).get("script", "help"))
    is_error = reply.startswith("!") or "\n!" in reply
    return {"content": [{"type": "text", "text": reply}], "isError": is_error}


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        if line.strip():
            handle(json.loads(line))


if __name__ == "__main__":
    main()
