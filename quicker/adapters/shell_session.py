import base64
import queue
import subprocess
import threading
import uuid
from pathlib import Path

DEFAULT_TIMEOUT_SECONDS = 60
POWERSHELL_COMMAND = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "-"]


class ShellTimeout(TimeoutError):
    pass


class PersistentPowerShell:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.output_lines: queue.Queue[str] = queue.Queue()

    def run(self, command: str, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> str:
        process = self.ensure_process()
        sentinel = f"__quicker_done_{uuid.uuid4().hex}"
        encoded = base64.b64encode(command.encode("utf-8")).decode("ascii")
        script_block = f"[scriptblock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}')))"
        wrapped = f"try {{ & ({script_block}) 2>&1 | Out-String -Width 160 -Stream }} catch {{ \"error: $_\" }}; '{sentinel}'\n"
        process.stdin.write(wrapped)
        process.stdin.flush()
        return self.collect_until(sentinel, timeout_seconds)

    def collect_until(self, sentinel: str, timeout_seconds: float) -> str:
        lines: list[str] = []
        while True:
            try:
                line = self.output_lines.get(timeout=timeout_seconds)
            except queue.Empty:
                self.stop()
                raise ShellTimeout(f"no finish after {timeout_seconds}s; shell restarted")
            if line.rstrip("\r\n") == sentinel:
                return "".join(lines).rstrip()
            lines.append(line)

    def ensure_process(self) -> subprocess.Popen:
        if self.process and self.process.poll() is None:
            return self.process
        self.output_lines = queue.Queue()
        self.process = subprocess.Popen(POWERSHELL_COMMAND, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self.pump_output, args=(self.process, self.output_lines), daemon=True).start()
        return self.process

    @staticmethod
    def pump_output(process: subprocess.Popen, lines: queue.Queue) -> None:
        for line in process.stdout:
            lines.put(line)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.kill()
        self.process = None


def run_command_prompt(command: str, working_directory: Path, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> str:
    completed = subprocess.run(command, shell=True, cwd=working_directory, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=timeout_seconds,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    output = (completed.stdout + completed.stderr).rstrip()
    return output if completed.returncode == 0 else f"{output}\n(exit {completed.returncode})".lstrip()
