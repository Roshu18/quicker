import secrets
import socket
import sys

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
    token = create_token()
    runner = CommandRunner()
    with socket.create_server((HOST, PORT)) as server:
        while True:
            connection, _ = server.accept()
            with connection:
                should_stop = handle_connection(connection, token, runner)
            if should_stop:
                return


def handle_connection(connection: socket.socket, token: str, runner: CommandRunner) -> bool:
    received_token, _, script = receive_all(connection).decode("utf-8", errors="replace").partition("\n")
    if not secrets.compare_digest(received_token.strip(), token):
        connection.sendall(b"!auth: bad token")
        return False
    if script.strip() == STOP_SCRIPT:
        connection.sendall(b"stopped")
        return True
    connection.sendall(runner.run_script(script).encode("utf-8"))
    return False


if __name__ == "__main__":
    sys.exit(serve())
