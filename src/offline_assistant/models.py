from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class AssistantSettings:
    name: str = "dexcode"
    max_turns: int = 8
    stream: bool = False
    temperature: float = 0.2
    context_window_chars: int = 24000
    backup_on_write: bool = True


@dataclass(slots=True)
class OllamaSettings:
    base_url: str = "http://127.0.0.1:11434"
    discover_models_on_start: bool = True
    prefer_api_for_discovery: bool = True
    api_timeout_seconds: int = 180


@dataclass(slots=True)
class ModelSelectionSettings:
    mode: str = "fixed"
    active_model: str = ""
    allow_multi_model_fallback: bool = False
    default_role: str = "general"


@dataclass(slots=True)
class PermissionSettings:
    mode: str = "manual"
    read_roots: list[str] = field(default_factory=lambda: ["."])
    write_roots: list[str] = field(default_factory=lambda: ["."])
    deny_patterns: list[str] = field(default_factory=list)
    max_file_read_bytes: int = 1_048_576
    max_directory_items: int = 500
    terminal_timeout_seconds: int = 120


@dataclass(slots=True)
class UISettings:
    theme: str = "blue"
    animations: bool = True
    verbosity: str = "normal"


@dataclass(slots=True)
class ToolPolicy:
    allow_directory_listing: bool = True
    allow_file_read: bool = True
    allow_file_write: bool = True
    allow_file_replace: bool = True
    allow_pdf_extraction: bool = True
    allow_docx_extraction: bool = True
    allow_summarization: bool = True
    allow_url_fetch: bool = True


@dataclass(slots=True)
class AppConfig:
    assistant: AssistantSettings
    ollama: OllamaSettings
    model_selection: ModelSelectionSettings
    models: dict[str, str]
    routing_rules: dict[str, list[str]]
    permissions: PermissionSettings
    ui: UISettings
    tool_policy: ToolPolicy
    generation: dict[str, Any]
    system_prompts: dict[str, str]
    config_root: Path
    workspace_root: Path


@dataclass(slots=True)
class InstalledModel:
    name: str
    size: str | None = None
    modified_at: str | None = None
    digest: str | None = None
    family: str | None = None


@dataclass(slots=True)
class RoutedModel:
    role: str
    model_name: str
    reason: str


@dataclass(slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class ToolResult:
    name: str
    ok: bool
    content: str


@dataclass(slots=True)
class AgentTurn:
    needs_tools: bool = False
    tool_calls: list[ToolCall] = field(default_factory=list)
    notes: str | None = None
