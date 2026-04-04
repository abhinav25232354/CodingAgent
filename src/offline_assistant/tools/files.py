from __future__ import annotations

from ..models import ToolResult
from ..utils import create_backup, ensure_parent, normalize_newlines, trim_text
from .base import Tool


class ListDirectoryTool(Tool):
    name = "list_directory"
    description = "List files and folders in a directory."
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
            return ToolResult(self.name, False, f"Directory does not exist: {path}")
        if not path.is_dir():
            return ToolResult(self.name, False, f"Path is not a directory: {path}")

        items = sorted(path.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
        max_items = self.config.permissions.max_directory_items
        lines = []
        for item in items[:max_items]:
            kind = "DIR " if item.is_dir() else "FILE"
            lines.append(f"{kind} {item.name}")
        if len(items) > max_items:
            lines.append(f"... truncated {len(items) - max_items} more items")
        return ToolResult(self.name, True, "\n".join(lines))


class ReadFileTool(Tool):
    name = "read_file"
    description = "Read a text file safely."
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
            return ToolResult(self.name, False, f"File does not exist: {path}")
        if path.is_dir():
            return ToolResult(self.name, False, f"Path is a directory, not a file: {path}")
        max_bytes = self.config.permissions.max_file_read_bytes
        data = path.read_bytes()
        content = data[:max_bytes].decode("utf-8", errors="replace")
        if len(data) > max_bytes:
            content += f"\n\n[TRUNCATED {len(data) - max_bytes} BYTES]"
        return ToolResult(self.name, True, content)


class WriteFileTool(Tool):
    name = "write_file"
    description = "Write full text content to a file."
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "path": "string",
            "content": "string"
        },
    }

    def run(self, arguments: dict) -> ToolResult:
        path = self._resolve_path(arguments["path"])
        self.ensure_write_allowed(path)
        ensure_parent(path)
        if path.exists() and self.config.assistant.backup_on_write:
            backup = create_backup(path)
            backup_note = f" Backup created: {backup.name}."
        else:
            backup_note = ""
        text = normalize_newlines(str(arguments["content"]))
        path.write_text(text, encoding="utf-8")
        return ToolResult(self.name, True, f"Wrote {len(text)} characters to {path}.{backup_note}")


class ReplaceInFileTool(Tool):
    name = "replace_in_file"
    description = "Replace exact text inside a file."
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "path": "string",
            "old_text": "string",
            "new_text": "string"
        },
    }

    def run(self, arguments: dict) -> ToolResult:
        path = self._resolve_path(arguments["path"])
        self.ensure_read_allowed(path)
        self.ensure_write_allowed(path)
        if not path.exists():
            return ToolResult(self.name, False, f"File does not exist: {path}")

        content = path.read_text(encoding="utf-8", errors="replace")
        old_text = str(arguments["old_text"])
        new_text = str(arguments["new_text"])

        if old_text not in content:
            return ToolResult(self.name, False, "Target text was not found in the file.")

        if self.config.assistant.backup_on_write:
            create_backup(path)

        updated = content.replace(old_text, new_text)
        path.write_text(updated, encoding="utf-8")
        preview = trim_text(updated, 1200)
        return ToolResult(self.name, True, f"Replacement applied successfully.\n\nPreview:\n{preview}")
