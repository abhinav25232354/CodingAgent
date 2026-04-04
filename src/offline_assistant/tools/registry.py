from __future__ import annotations

from ..models import AppConfig, ToolCall, ToolResult
from .documents import ExtractDocxTextTool, ExtractPdfTextTool
from .files import ListDirectoryTool, ReadFileTool, ReplaceInFileTool, WriteFileTool
from .textops import SummarizeTextTool
from .web import FetchUrlTool


class ToolRegistry:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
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

    def schemas(self) -> list[dict]:
        return [tool.schema for tool in self._tools.values()]

    def execute(self, call: ToolCall) -> ToolResult:
        tool = self._tools.get(call.name)
        if tool is None:
            return ToolResult(call.name, False, f"Unknown or disabled tool: {call.name}")
        try:
            return tool.run(call.arguments)
        except Exception as exc:
            return ToolResult(call.name, False, f"{type(exc).__name__}: {exc}")
