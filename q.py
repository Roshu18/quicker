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
# The daemon runs one batch at a time and sets this event while it does (see quicker.control.ACTIVE).
BATCH_ACTIVE_EVENT = r"Local\QuickerBatchActive"
BUSY_WAIT_SECONDS = 30
BUSY_POLL_SECONDS = 0.1
STOP_SCRIPT = "__stop__"


def send_script(script: str) -> str:
    with socket.create_connection((HOST, PORT)) as connection:
        # Check after connecting, so a dead daemon still autostarts. Closing before sending runs nothing.
        if script.strip() != STOP_SCRIPT and not wait_until_free():
            return (f"!busy: Quicker has been running another batch for over {BUSY_WAIT_SECONDS}s (another client, or a "
                    "long py loop); nothing was run. Retry later, or send stop to end that batch")
        connection.sendall(TOKEN_FILE.read_text(encoding="utf-8").encode() + b"\n" + script.encode("utf-8"))
        connection.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := connection.recv(RECEIVE_CHUNK_IN_BYTES):
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", errors="replace")


def daemon_busy() -> bool:
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32")  # own instance: the argtypes below stay local to this check
    except (ImportError, AttributeError, OSError):
        return False
    kernel32.OpenEventW.restype = wintypes.HANDLE
    kernel32.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenEventW(0x00100000, False, BATCH_ACTIVE_EVENT)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0
    finally:
        kernel32.CloseHandle(handle)


def wait_until_free() -> bool:
    """Wait a bounded time for another client's batch to end, instead of queuing silently behind it."""
    deadline = time.monotonic() + BUSY_WAIT_SECONDS
    while daemon_busy():
        if time.monotonic() >= deadline:
            return False
        time.sleep(BUSY_POLL_SECONDS)
    return True


def start_daemon() -> None:
    interpreter = Path(sys.executable)
    windowless = interpreter.with_name("pythonw.exe")
    subprocess.Popen([str(windowless if windowless.exists() else interpreter), "-m", "quicker.daemon"],
                     cwd=PROJECT_FOLDER, creationflags=DETACHED_PROCESS_FLAGS, close_fds=True)


def send_with_autostart(script: str) -> str:
    # A running reflex or long wait holds the daemon, so stop never queues behind it: it sets the stop signal here.
    if script.strip().lower() in ("stop", "reflex stop"):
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
