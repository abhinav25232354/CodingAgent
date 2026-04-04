from __future__ import annotations

from ..models import ToolResult
from ..utils import trim_text
from .base import Tool


class SummarizeTextTool(Tool):
    name = "summarize_text"
    description = "Create a deterministic extractive summary from provided text."
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "text": "string",
            "max_sentences": "integer"
        },
    }

    def run(self, arguments: dict) -> ToolResult:
        text = str(arguments["text"]).strip()
        max_sentences = int(arguments.get("max_sentences", 5))
        if not text:
            return ToolResult(self.name, False, "No text was provided.")

        normalized = text.replace("\n", " ")
        sentences = [part.strip() for part in normalized.split(".") if part.strip()]
        if not sentences:
            return ToolResult(self.name, True, trim_text(text, 1000))

        summary = ". ".join(sentences[:max_sentences]).strip()
        if summary and not summary.endswith("."):
            summary += "."
        return ToolResult(self.name, True, trim_text(summary, 4000))
