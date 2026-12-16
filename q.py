import socket
import subprocess
import sys
import time
from pathlib import Path

HOST = "127.0.0.1"
PORT = 47321
TOKEN_FILE = Path.home() / ".quicker" / "token"
PROJECT_FOLDER = Path(__file__).resolve().parent
STARTUP_TIMEOUT_SECONDS = 8
RETRY_INTERVAL_SECONDS = 0.1
RECEIVE_CHUNK_IN_BYTES = 65536
DETACHED_PROCESS_FLAGS = 0x00000008 | 0x00000200


def send_script(script: str) -> str:
    with socket.create_connection((HOST, PORT)) as connection:
        connection.sendall(TOKEN_FILE.read_text(encoding="utf-8").encode() + b"\n" + script.encode("utf-8"))
        connection.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := connection.recv(RECEIVE_CHUNK_IN_BYTES):
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", errors="replace")


def start_daemon() -> None:
    interpreter = Path(sys.executable)
    windowless = interpreter.with_name("pythonw.exe")
    subprocess.Popen([str(windowless if windowless.exists() else interpreter), "-m", "quicker.daemon"],
                     cwd=PROJECT_FOLDER, creationflags=DETACHED_PROCESS_FLAGS, close_fds=True)


def send_with_autostart(script: str) -> str:
    if script.strip().lower() == "stop":
        from quicker.control import stop
        stop()
        return "stop requested"
    try:
        return send_script(script)
    except (ConnectionRefusedError, FileNotFoundError):
        start_daemon()
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        time.sleep(RETRY_INTERVAL_SECONDS)
        try:
            return send_script(script)
        except (ConnectionRefusedError, FileNotFoundError):
            continue
    return "!daemon did not start"


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    script_text = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()
    print(send_with_autostart(script_text))
