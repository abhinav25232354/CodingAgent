from __future__ import annotations

from ..models import ToolResult
from ..utils import trim_text
from .base import Tool


class ExtractPdfTextTool(Tool):
    name = "extract_pdf_text"
    description = "Extract text from a PDF file."
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "path": "string"
        },
    }

    def run(self, arguments: dict) -> ToolResult:
        path = self._resolve_path(arguments["path"])
        self.ensure_read_allowed(path)
        if not path.exists():
            return ToolResult(self.name, False, f"PDF does not exist: {path}")
        try:
            from pypdf import PdfReader
        except ImportError:
            return ToolResult(self.name, False, "pypdf is not installed. Run: pip install -e .[docs]")

        reader = PdfReader(str(path))
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            pages.append(f"[Page {index}]\n{page.extract_text() or ''}")
        content = "\n\n".join(pages).strip()
        return ToolResult(self.name, True, trim_text(content, self.config.assistant.context_window_chars))


class ExtractDocxTextTool(Tool):
    name = "extract_docx_text"
    description = "Extract text from a DOCX file."
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "path": "string"
        },
    }

    def run(self, arguments: dict) -> ToolResult:
        path = self._resolve_path(arguments["path"])
        self.ensure_read_allowed(path)
        if not path.exists():
            return ToolResult(self.name, False, f"DOCX does not exist: {path}")
        try:
            from docx import Document
        except ImportError:
            return ToolResult(self.name, False, "python-docx is not installed. Run: pip install -e .[docs]")

        document = Document(str(path))
        paragraphs = [para.text for para in document.paragraphs if para.text.strip()]
        content = "\n".join(paragraphs)
        return ToolResult(self.name, True, trim_text(content, self.config.assistant.context_window_chars))
