from __future__ import annotations

import json
import subprocess
import urllib.request
from collections.abc import Iterator
from typing import Any

from .models import InstalledModel


_MODEL_DISCOVERY_TIMEOUT_SECONDS = 5


class OllamaClient:
    def __init__(self, base_url: str, timeout_seconds: int = 180) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))

    def _get_json(self, path: str, timeout_seconds: int | None = None) -> dict[str, Any]:
        request = urllib.request.Request(f"{self.base_url}{path}", method="GET")
        timeout = self.timeout_seconds if timeout_seconds is None else timeout_seconds
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def discover_models(self, prefer_api: bool = True) -> list[InstalledModel]:
        if prefer_api:
            try:
                return self._discover_models_api()
            except OSError:
                raise
            except (ValueError, TypeError, KeyError, AttributeError):
                return self._discover_models_cli()
        return self._discover_models_cli()

    def _discover_models_api(self) -> list[InstalledModel]:
        timeout = max(1, min(self.timeout_seconds, _MODEL_DISCOVERY_TIMEOUT_SECONDS))
        payload = self._get_json("/api/tags", timeout_seconds=timeout)
        result: list[InstalledModel] = []
        for model in payload.get("models", []):
            details = model.get("details", {})
            result.append(
                InstalledModel(
                    name=model["name"],
                    size=str(model.get("size", "")),
                    modified_at=model.get("modified_at"),
                    digest=model.get("digest"),
                    family=details.get("family"),
                )
            )
        return result

    def _discover_models_cli(self) -> list[InstalledModel]:
        timeout = max(1, min(self.timeout_seconds, _MODEL_DISCOVERY_TIMEOUT_SECONDS))
        completed = subprocess.run(
            ["ollama", "list"],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
        if len(lines) <= 1:
            return []
        models: list[InstalledModel] = []
        for line in lines[1:]:
            parts = line.split()
            if parts:
                models.append(InstalledModel(name=parts[0]))
        return models

    def generate(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        options: dict[str, Any],
    ) -> str:
        payload = {
            "model": model,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": False,
            "format": "json",
            "options": options,
        }
        response = self._post_json("/api/generate", payload)
        text = response.get("response", "").strip()
        if not text:
            raise RuntimeError("Ollama returned an empty response.")
        return text

    def generate_text(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        options: dict[str, Any],
    ) -> str:
        payload = {
            "model": model,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": False,
            "options": options,
        }
        response = self._post_json("/api/generate", payload)
        text = response.get("response", "").strip()
        if not text:
            raise RuntimeError("Ollama returned an empty response.")
        return text

    def stream_text(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        options: dict[str, Any],
    ) -> Iterator[str]:
        payload = {
            "model": model,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": True,
            "options": options,
        }
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                chunk = json.loads(line)
                text = chunk.get("response", "")
                if text:
                    yield text
                if chunk.get("done"):
                    break
