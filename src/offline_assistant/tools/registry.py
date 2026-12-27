from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..models import AppConfig, ToolCall, ToolResult
from ..permissions import CommandRisk, classify_command, command_stays_in_workspace, needs_confirmation
from .documents import ExtractDocxTextTool, ExtractPdfTextTool
from .files import ListDirectoryTool, ReadFileTool, ReplaceInFileTool, WriteFileTool
from .textops import SummarizeTextTool
from .terminal import TerminalExecutionTool
from .web import FetchUrlTool


class ToolRegistry:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.permission_handler: Callable[[str], bool] | None = None
        self.status_handler: Callable[[str], None] | None = None
        self.output_handler: Callable[[str, str], None] | None = None
        self._tools = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        policy = self.config.tool_policy
        if policy.allow_directory_listing:
            self._tools["list_directory"] = ListDirectoryTool(self.config)
        if policy.allow_file_read:
            self._tools["read_file"] = ReadFileTool(self.config)
        if policy.allow_file_write:
            self._tools["write_file"] = WriteFileTool(self.config)
        if policy.allow_file_replace:
            self._tools["replace_in_file"] = ReplaceInFileTool(self.config)
        if policy.allow_pdf_extraction:
            self._tools["extract_pdf_text"] = ExtractPdfTextTool(self.config)
        if policy.allow_docx_extraction:
            self._tools["extract_docx_text"] = ExtractDocxTextTool(self.config)
        if policy.allow_summarization:
            self._tools["summarize_text"] = SummarizeTextTool(self.config)
        if policy.allow_url_fetch:
            self._tools["fetch_url"] = FetchUrlTool(self.config)
        self._tools["run_command"] = TerminalExecutionTool(self.config, self._on_command_output)

    def schemas(self) -> list[dict]:
        return [tool.schema for tool in self._tools.values()]

    def execute(self, call: ToolCall) -> ToolResult:
        tool = self._tools.get(call.name)
        if tool is None:
            return ToolResult(call.name, False, f"Unknown or disabled tool: {call.name}")
        prompt = self._permission_prompt(call)
        if prompt is not None:
            if self.permission_handler is None or not self.permission_handler(prompt):
                return ToolResult(call.name, False, "Execution denied: user permission was not granted.")
        if self.status_handler:
            self.status_handler(self._status_for(call))
        try:
            return tool.run(call.arguments)
        except Exception as exc:
            return ToolResult(call.name, False, f"{type(exc).__name__}: {exc}")

    def _permission_prompt(self, call: ToolCall) -> str | None:
        mode = self.config.permissions.mode
        if call.name == "run_command":
            command = call.arguments.get("command")
            if not isinstance(command, str):
                return "DexCode wants to execute an invalid terminal command."
            risk = classify_command(command)
            in_workspace = command_stays_in_workspace(command, self.config.workspace_root)
            if needs_confirmation(mode, risk, in_workspace):
                limitation = ""
                if not in_workspace:
                    limitation = "\nThis command may access paths outside the active workspace."
                elif risk in {CommandRisk.SYSTEM_LEVEL, CommandRisk.UNKNOWN}:
                    limitation = "\nThe command's effects cannot be safely restricted to the workspace."
                return (
                    f"DexCode wants to execute:\n\n  {command}\n\n"
                    f"Risk: {risk.value}.{limitation}\n\nAllow execution? [y/N] "
                )
            return None

        if call.name not in {"write_file", "replace_in_file"}:
            return None
        raw_path = call.arguments.get("path")
        if not isinstance(raw_path, str):
            return "DexCode wants to modify a file with an invalid path. Allow? [y/N] "

        path = Path(raw_path)
        if not path.is_absolute():
            path = self.config.workspace_root / path
        path = path.resolve()
        try:
            path.relative_to(self.config.workspace_root.resolve())
            in_workspace = True
        except ValueError:
            in_workspace = False

        risk = CommandRisk.DESTRUCTIVE if call.name == "write_file" and path.exists() else CommandRisk.WORKSPACE_MODIFICATION
        if needs_confirmation(mode, risk, in_workspace):
            operation = "overwrite" if risk == CommandRisk.DESTRUCTIVE else "modify"
            return f"DexCode wants to {operation} file:\n\n  {path}\n\nAllow modification? [y/N] "
        return None

    def _on_command_output(self, stream: str, text: str) -> None:
        if self.output_handler:
            self.output_handler(stream, text)

    def _status_for(self, call: ToolCall) -> str:
        path = call.arguments.get("path", "")
        filename = Path(path).name if path else ""
        statuses = {
            "run_command": f"Running: {call.arguments.get('command', 'terminal command')}",
            "read_file": f"Reading {filename or 'file'}",
            "write_file": f"Editing {filename or 'file'}",
            "replace_in_file": f"Editing {filename or 'file'}",
            "list_directory": f"Exploring {filename or 'workspace'}",
            "extract_pdf_text": f"Reading {filename or 'PDF'}",
            "extract_docx_text": f"Reading {filename or 'document'}",
            "fetch_url": "Fetching URL",
            "summarize_text": "Summarizing text",
        }
        return statuses.get(call.name, "Working")

    def recent_commands(self) -> list[dict]:
        tool = self._tools.get("run_command")
        return list(tool.history) if isinstance(tool, TerminalExecutionTool) else []
