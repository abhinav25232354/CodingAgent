from __future__ import annotations

import json
import tempfile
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
    UISettings,
)


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _resolve_roots(workspace_root: Path, items: list[str]) -> list[str]:
    resolved: list[str] = []
    for item in items:
        path = Path(item)
        if not path.is_absolute():
            path = workspace_root / path
        resolved.append(str(path.resolve()))
    return resolved


def load_config(config_root: Path, workspace_root: Path | None = None) -> AppConfig:
    config_root = config_root.resolve()
    workspace_root = (workspace_root or config_root).resolve()

    settings_path = config_root / "settings.json"
    prompts_path = config_root / "system_prompts.json"
    raw_settings = _load_json(settings_path)
    prompts = _load_json(prompts_path)

    permissions = PermissionSettings(**raw_settings["permissions"])
    if permissions.mode not in {"manual", "auto", "all"}:
        raise ValueError(f"Unsupported permission mode in settings: {permissions.mode}")
    if not 1 <= permissions.terminal_timeout_seconds <= 3600:
        raise ValueError("permissions.terminal_timeout_seconds must be from 1 to 3600.")
    permissions.read_roots = _resolve_roots(workspace_root, permissions.read_roots)
    permissions.write_roots = _resolve_roots(workspace_root, permissions.write_roots)
    ui = UISettings(**raw_settings.get("ui", {}))

    return AppConfig(
        assistant=AssistantSettings(**raw_settings["assistant"]),
        ollama=OllamaSettings(**raw_settings["ollama"]),
        model_selection=ModelSelectionSettings(**raw_settings["model_selection"]),
        models=raw_settings["models"],
        routing_rules=raw_settings["routing_rules"],
        permissions=permissions,
        ui=ui,
        tool_policy=ToolPolicy(**raw_settings["tool_policy"]),
        generation=raw_settings["generation"],
        system_prompts=prompts,
        config_root=config_root,
        workspace_root=workspace_root,
    )


def config_as_json(config: AppConfig) -> str:
    payload = {
        "assistant": asdict(config.assistant),
        "ollama": asdict(config.ollama),
        "model_selection": asdict(config.model_selection),
        "models": config.models,
        "routing_rules": config.routing_rules,
        "permissions": asdict(config.permissions),
        "ui": asdict(config.ui),
        "tool_policy": asdict(config.tool_policy),
        "generation": config.generation,
        "system_prompts": config.system_prompts,
        "config_root": str(config.config_root),
        "workspace_root": str(config.workspace_root),
    }
    return json.dumps(payload, indent=2)


def _save_settings(config: AppConfig, settings: dict[str, Any]) -> None:
    settings_path = config.config_root / "settings.json"
    encoded = json.dumps(settings, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=config.config_root, delete=False
    ) as handle:
        temporary_path = Path(handle.name)
        handle.write(encoded)
    try:
        temporary_path.replace(settings_path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise


def save_settings(config: AppConfig, updates: dict[str, dict[str, Any]]) -> None:
    allowed_sections = {"assistant", "ollama", "model_selection", "permissions", "ui", "tool_policy"}
    settings = _load_json(config.config_root / "settings.json")
    for section, values in updates.items():
        if section not in allowed_sections:
            raise ValueError(f"Unsupported settings section: {section}")
        config_section = getattr(config, section, None)
        raw_section = settings.setdefault(section, {})
        if not isinstance(raw_section, dict) or config_section is None:
            raise ValueError(f"Unsupported settings section: {section}")
        for key, value in values.items():
            if not hasattr(config_section, key):
                raise ValueError(f"Unsupported setting: {section}.{key}")
            raw_section[key] = value
    _save_settings(config, settings)
    for section, values in updates.items():
        config_section = getattr(config, section)
        for key, value in values.items():
            setattr(config_section, key, value)


def save_permission_mode(config: AppConfig, mode: str) -> None:
    if mode not in {"manual", "auto", "all"}:
        raise ValueError(f"Unsupported permission mode: {mode}")
    save_settings(config, {"permissions": {"mode": mode}})
