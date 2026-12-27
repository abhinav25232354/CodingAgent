from __future__ import annotations

import json
import os
import platform
import shutil
import signal
import subprocess
import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..models import AppConfig, ToolResult
from .base import Tool


class TerminalExecutionTool(Tool):
    _OUTPUT_LIMIT_CHARS = 100_000
    name = "run_command"
    description = (
        "Execute a terminal command in the active workspace after permission checks. "
        "Use this for builds, tests, compiler checks, and commands that cannot be handled by file tools."
    )
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "command": "string",
            "timeout_seconds": "integer (optional; default 120, maximum 3600)",
        },
    }

    def __init__(
        self,
        config: AppConfig,
        on_output: Callable[[str, str], None] | None = None,
    ) -> None:
        super().__init__(config)
        self.on_output = on_output
        self.history: list[dict[str, Any]] = []

    def run(self, arguments: dict) -> ToolResult:
        command = arguments.get("command")
        if not isinstance(command, str) or not command.strip():
            return ToolResult(self.name, False, "A non-empty command string is required.")

        timeout = arguments.get("timeout_seconds", self.config.permissions.terminal_timeout_seconds)
        if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 3600:
            return ToolResult(self.name, False, "timeout_seconds must be an integer from 1 to 3600.")

        shell = detect_shell()
        if shell is None:
            return ToolResult(self.name, False, "No supported terminal shell is available on this system.")

        argv = shell_command(shell, command)
        windows = platform.system().lower() == "windows"
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0
        try:
            process = subprocess.Popen(
                argv,
                cwd=self.config.workspace_root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                shell=False,
                start_new_session=not windows,
                creationflags=creationflags,
            )
        except FileNotFoundError as exc:
            return ToolResult(self.name, False, f"Shell unavailable: {exc}")
        except PermissionError as exc:
            return ToolResult(self.name, False, f"Permission denied starting the shell: {exc}")
        except OSError as exc:
            return ToolResult(self.name, False, f"Could not start terminal command: {type(exc).__name__}: {exc}")

        streams: dict[str, deque[str]] = {"stdout": deque(), "stderr": deque()}
        stream_lengths = {"stdout": 0, "stderr": 0}
        truncated_streams: set[str] = set()

        def collect(name: str, handle: Any) -> None:
            for line in iter(handle.readline, ""):
                streams[name].append(line)
                stream_lengths[name] += len(line)
                overflow = stream_lengths[name] - self._OUTPUT_LIMIT_CHARS
                while overflow > 0 and streams[name]:
                    first = streams[name][0]
                    if len(first) <= overflow:
                        streams[name].popleft()
                        stream_lengths[name] -= len(first)
                        overflow -= len(first)
                    else:
                        streams[name][0] = first[overflow:]
                        stream_lengths[name] -= overflow
                        overflow = 0
                    truncated_streams.add(name)
                if self.on_output:
                    self.on_output(name, line)
            handle.close()

        readers = [
            threading.Thread(target=collect, args=("stdout", process.stdout), daemon=True),
            threading.Thread(target=collect, args=("stderr", process.stderr), daemon=True),
        ]
        for reader in readers:
            reader.start()

        status = "completed"
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            status = "timed_out"
            _stop_process(process, windows)
        except KeyboardInterrupt:
            status = "cancelled"
            _stop_process(process, windows)
        finally:
            for reader in readers:
                reader.join(timeout=3)
            if process.poll() is None:
                _stop_process(process, windows)

        stdout = "".join(streams["stdout"])
        stderr = "".join(streams["stderr"])
        exit_code = process.returncode
        result = {
            "command": command,
            "shell": shell["name"],
            "working_directory": str(self.config.workspace_root),
            "status": status,
            "exit_code": exit_code,
            "stdout": stdout[-100_000:],
            "stderr": stderr[-100_000:],
            "stdout_truncated": "stdout" in truncated_streams,
            "stderr_truncated": "stderr" in truncated_streams,
        }
        self.history.append(result)
        self.history = self.history[-20:]
        ok = status == "completed" and exit_code == 0
        return ToolResult(self.name, ok, json.dumps(result, ensure_ascii=False))


def detect_shell() -> dict[str, str] | None:
    if platform.system().lower() == "windows":
        candidates = [
            ("PowerShell 7", "pwsh", ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"]),
            ("Windows PowerShell", "powershell", ["-NoLogo", "-NoProfile", "-NonInteractive", "-Command"]),
            ("Windows CMD", "cmd", ["/d", "/s", "/c"]),
        ]
    else:
        candidates = []
        configured = os.environ.get("SHELL")
        if configured:
            candidates.append((Path(configured).name, configured, ["-c"]))
        candidates.extend(
            [
                ("Bash", "bash", ["--noprofile", "--norc", "-c"]),
                ("POSIX shell", "sh", ["-c"]),
            ]
        )
    seen: set[str] = set()
    for name, executable, prefix in candidates:
        if executable in seen:
            continue
        seen.add(executable)
        resolved = shutil.which(executable)
        if resolved:
            return {"name": name, "executable": resolved, "prefix": prefix}
    return None


def shell_command(shell: dict[str, Any], command: str) -> list[str]:
    if shell["name"] in {"PowerShell 7", "Windows PowerShell"}:
        command = (
            f"{command}; "
            "$commandSucceeded = $?; $commandExitCode = $LASTEXITCODE; "
            "if (-not $commandSucceeded) { "
            "if ($null -ne $commandExitCode) { exit $commandExitCode }; exit 1 "
            "}; exit 0"
        )
    return [shell["executable"], *shell["prefix"], command]


def _stop_process(process: subprocess.Popen[str], windows: bool) -> None:
    if process.poll() is not None:
        return
    try:
        if windows and hasattr(signal, "CTRL_BREAK_EVENT"):
            process.send_signal(signal.CTRL_BREAK_EVENT)
        elif not windows:
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
        process.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        if process.poll() is None:
            if not windows:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except OSError:
                    process.kill()
            else:
                process.kill()
        process.wait()
