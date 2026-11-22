import ctypes
import json
import socket
import subprocess
import time
import urllib.request
from ctypes import wintypes

import psutil

STARTUP_TIMEOUT_SECONDS = 25
POLL_SECONDS = 0.25
PROBE_TIMEOUT_SECONDS = 1
SHUTDOWN_TIMEOUT_SECONDS = 8

user32 = ctypes.WinDLL("user32", use_last_error=True)


class AttachError(RuntimeError):
    pass


def main_process_for_window(window_handle: int) -> psutil.Process:
    process_id = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window_handle, ctypes.byref(process_id))
    process = psutil.Process(process_id.value)
    executable = process.exe().lower()
    while True:
        parent = process.parent()
        if parent is None or parent.exe().lower() != executable:
            return process
        process = parent


def app_processes(main_process: psutil.Process) -> list[psutil.Process]:
    return [main_process] + main_process.children(recursive=True)


def is_devtools_endpoint(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=PROBE_TIMEOUT_SECONDS) as response:
            return "webSocketDebuggerUrl" in json.loads(response.read())
    except (OSError, ValueError):
        return False


def existing_devtools_port(main_process: psutil.Process) -> int | None:
    for process in app_processes(main_process):
        try:
            ports = {connection.laddr.port for connection in process.net_connections(kind="tcp") if connection.status == psutil.CONN_LISTEN}
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
        for port in sorted(ports):
            if is_devtools_endpoint(port):
                return port
    return None


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def restart_with_devtools(main_process: psutil.Process) -> int:
    executable = main_process.exe()
    processes = app_processes(main_process)
    for process in processes:
        stop_quietly(process, psutil.Process.terminate)
    gone, alive = psutil.wait_procs(processes, timeout=SHUTDOWN_TIMEOUT_SECONDS)
    for process in alive:
        stop_quietly(process, psutil.Process.kill)
    return launch_with_devtools(executable)


def launch_with_devtools(executable: str) -> int:
    port = free_port()
    subprocess.Popen([executable, f"--remote-debugging-port={port}", "--remote-allow-origins=http://127.0.0.1"], close_fds=True)
    wait_for_endpoint(port)
    return port


def stop_quietly(process: psutil.Process, stop) -> None:
    try:
        stop(process)
    except psutil.NoSuchProcess:
        return


def wait_for_endpoint(port: int) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if is_devtools_endpoint(port):
            return
        time.sleep(POLL_SECONDS)
    raise AttachError("the app restarted but did not open a DevTools port; it may block remote debugging")
