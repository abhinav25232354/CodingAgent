from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import (
    AppConfig,
    AssistantSettings,
    ModelSelectionSettings,
    OllamaSettings,
    PermissionSettings,
    ToolPolicy,
)


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _resolve_roots(project_root: Path, items: list[str]) -> list[str]:
    resolved: list[str] = []
    for item in items:
        resolved.append(str((project_root / item).resolve()) if item == "." else str(Path(item).resolve()))
    return resolved


def load_config(project_root: Path) -> AppConfig:
    settings_path = project_root / "settings" / "settings.json"
    prompts_path = project_root / "settings" / "system_prompts.json"

    raw_settings = _load_json(settings_path)
    prompts = _load_json(prompts_path)

    permissions = PermissionSettings(**raw_settings["permissions"])
    permissions.read_roots = _resolve_roots(project_root, permissions.read_roots)
    permissions.write_roots = _resolve_roots(project_root, permissions.write_roots)

    return AppConfig(
        assistant=AssistantSettings(**raw_settings["assistant"]),
        ollama=OllamaSettings(**raw_settings["ollama"]),
        model_selection=ModelSelectionSettings(**raw_settings["model_selection"]),
        models=raw_settings["models"],
        routing_rules=raw_settings["routing_rules"],
        permissions=permissions,
        tool_policy=ToolPolicy(**raw_settings["tool_policy"]),
        generation=raw_settings["generation"],
        system_prompts=prompts,
        project_root=project_root.resolve(),
    )


def config_as_json(config: AppConfig) -> str:
    payload = {
        "assistant": asdict(config.assistant),
        "ollama": asdict(config.ollama),
        "model_selection": asdict(config.model_selection),
        "models": config.models,
        "routing_rules": config.routing_rules,
        "permissions": asdict(config.permissions),
        "tool_policy": asdict(config.tool_policy),
        "generation": config.generation,
        "system_prompts": config.system_prompts,
        "project_root": str(config.project_root),
    }
    return json.dumps(payload, indent=2)
