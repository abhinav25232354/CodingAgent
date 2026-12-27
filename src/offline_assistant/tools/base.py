from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from ..models import AppConfig, ToolResult


class Tool(ABC):
    name: str
    description: str
    schema: dict

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    @abstractmethod
    def run(self, arguments: dict) -> ToolResult:
        raise NotImplementedError

    def _resolve_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        if not path.is_absolute():
            path = (self.config.workspace_root / path).resolve()
        else:
            path = path.resolve()
        if not self._check_root(path, [str(self.config.workspace_root)]):
            raise PermissionError(f"Path is outside the active workspace: {path}")
        return path

    def _is_denied(self, path: Path) -> bool:
        normalized = path.as_posix().lower()
        for pattern in self.config.permissions.deny_patterns:
            if pattern.lower().strip("/") in normalized:
                return True
        return False

    def _check_root(self, path: Path, roots: list[str]) -> bool:
        for root in roots:
            root_path = Path(root).resolve()
            try:
                path.relative_to(root_path)
                return True
            except ValueError:
                continue
        return False

    def ensure_read_allowed(self, path: Path) -> None:
        if self._is_denied(path) or not self._check_root(path, self.config.permissions.read_roots):
            raise PermissionError(f"Read access denied: {path}")

    def ensure_write_allowed(self, path: Path) -> None:
        if self._is_denied(path) or not self._check_root(path, self.config.permissions.write_roots):
            raise PermissionError(f"Write access denied: {path}")
