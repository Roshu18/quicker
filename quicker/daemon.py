import secrets
import socket
import sys
import threading
import win32event
from quicker import control

from quicker.adapters.screen_capture import enable_physical_pixel_coordinates
from quicker.command_runner import CommandRunner
from quicker.session import QUICKER_HOME

HOST = "127.0.0.1"
PORT = 47321
TOKEN_FILE = QUICKER_HOME / "token"
RECEIVE_CHUNK_IN_BYTES = 65536
STOP_SCRIPT = "__stop__"


def create_token() -> str:
    QUICKER_HOME.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(16)
    TOKEN_FILE.write_text(token, encoding="utf-8")
    return token


def receive_all(connection: socket.socket) -> bytes:
    chunks: list[bytes] = []
    while chunk := connection.recv(RECEIVE_CHUNK_IN_BYTES):
        chunks.append(chunk)
    return b"".join(chunks)


def serve() -> None:
    enable_physical_pixel_coordinates()
    with socket.create_server((HOST, PORT)) as server:
        # Only the process that obtained the port can publish a new token.
        token = create_token()
        runner = CommandRunner()
        active = win32event.CreateEvent(None,True,False,control.ACTIVE)
        win32event.ResetEvent(active)
        threading.Thread(target=control.monitor, args=(active,), daemon=True).start()
        while True:
            connection, _ = server.accept()
            with connection:
                try:
                    connection.settimeout(10)
                    should_stop = handle_connection(connection, token, runner, active)
                except (OSError, ValueError):
                    continue
            if should_stop:
                return


def handle_connection(connection: socket.socket, token: str, runner: CommandRunner, active=None) -> bool:
    received_token, _, script = receive_all(connection).decode("utf-8", errors="replace").partition("\n")
    if not secrets.compare_digest(received_token.strip(), token):
        connection.sendall(b"!auth: bad token")
        return False
    if script.strip() == STOP_SCRIPT:
        connection.sendall(b"stopped")
        return True
    if active is not None:
        win32event.SetEvent(active)
    try:
        connection.sendall(runner.run_script(script).encode("utf-8"))
    finally:
        if active is not None:
            win32event.ResetEvent(active)
    return False


if __name__ == "__main__":
    sys.exit(serve())
