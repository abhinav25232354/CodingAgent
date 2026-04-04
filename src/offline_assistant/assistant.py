from __future__ import annotations

import json
import re
from collections.abc import Callable

from .models import AgentTurn, AppConfig, InstalledModel, ToolCall, ToolResult
from .ollama_client import OllamaClient
from .prompting import (
    build_answer_system_prompt,
    build_answer_user_prompt,
    build_planner_system_prompt,
    build_planner_user_prompt,
    build_tool_gate_prompt,
)
from .routing import candidate_model_names, choose_model
from .tools.registry import ToolRegistry
from .utils import trim_text


class OfflineAssistant:
    _URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
    _PATH_RE = re.compile(
        r"([A-Za-z]:\\[^\s]+|\.{0,2}[\\/][^\s]+|[^\s]+\.(py|txt|md|json|pdf|docx|csv|yaml|yml|toml))",
        re.IGNORECASE,
    )

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.client = OllamaClient(
            base_url=config.ollama.base_url,
            timeout_seconds=config.ollama.api_timeout_seconds,
        )
        self.tools = ToolRegistry(config)
        self.installed_models: list[InstalledModel] = []

    def refresh_models(self) -> list[InstalledModel]:
        self.installed_models = self.client.discover_models(
            prefer_api=self.config.ollama.prefer_api_for_discovery
        )
        return self.installed_models

    def available_models_text(self) -> str:
        if not self.installed_models:
            return "No models discovered yet."
        return "\n".join(f"- {model.name}" for model in self.installed_models)

    def ask(
        self,
        question: str,
        on_status: Callable[[str], None] | None = None,
        on_token: Callable[[str], None] | None = None,
        on_model: Callable[[str], None] | None = None,
    ) -> dict:
        if not self.installed_models:
            self.refresh_models()

        routed = choose_model(question, self.config, self.installed_models)
        candidates = candidate_model_names(question, self.config, self.installed_models)
        last_result: dict | None = None
        detected_signals = self._detect_tool_signals(question)

        if not detected_signals:
            model_name = candidates[0]
            if on_status:
                on_status(f"Answering with {model_name}")
            if on_model:
                on_model(model_name)
            answer = self._stream_answer(
                model_name=model_name,
                role=routed.role,
                question=question,
                tool_results=[],
                on_token=on_token,
            )
            return {
                "model": model_name,
                "role": routed.role,
                "reason": "plain text mode; no explicit tool trigger detected",
                "notes": None,
                "tool_results": [],
                "answer": answer or "No model could produce a result.",
            }

        for model_name in candidates:
            tool_results: list[ToolResult] = []
            turn_data: AgentTurn | None = None

            for _ in range(self.config.assistant.max_turns):
                if on_status:
                    on_status(f"Planning with {model_name}")

                system_prompt = build_planner_system_prompt(self.config, routed.role)
                user_prompt = "\n\n".join(
                    [
                        build_tool_gate_prompt(question, detected_signals),
                        build_planner_user_prompt(question, self.tools.schemas(), tool_results),
                    ]
                )
                raw = self.client.generate(
                    model=model_name,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    options={
                        "temperature": self.config.assistant.temperature,
                        **self.config.generation,
                    },
                )
                turn_data = self._parse_turn(raw)

                if not turn_data.needs_tools or not turn_data.tool_calls:
                    break

                if on_status:
                    on_status("Running local tools")
                tool_results = [self.tools.execute(call) for call in turn_data.tool_calls[:3]]

            if on_status:
                on_status(f"Answering with {model_name}")
            if on_model:
                on_model(model_name)
            answer = self._stream_answer(
                model_name=model_name,
                role=routed.role,
                question=question,
                tool_results=tool_results,
                on_token=on_token,
            )
            if answer.strip():
                return {
                    "model": model_name,
                    "role": routed.role,
                    "reason": routed.reason,
                    "notes": turn_data.notes if turn_data else None,
                    "tool_results": [
                        {
                            "name": result.name,
                            "ok": result.ok,
                            "content": trim_text(result.content, 1200),
                        }
                        for result in tool_results
                    ],
                    "answer": answer,
                }

            last_result = {
                "model": model_name,
                "role": routed.role,
                "reason": routed.reason,
                "notes": turn_data.notes if turn_data else None,
                "tool_results": [
                    {
                        "name": result.name,
                        "ok": result.ok,
                        "content": trim_text(result.content, 1200),
                    }
                    for result in tool_results
                ],
                "answer": "The assistant stopped before producing a final answer. Try a simpler request or adjust your configured model roles.",
            }

        return last_result or {
            "model": routed.model_name,
            "role": routed.role,
            "reason": routed.reason,
            "notes": None,
            "tool_results": [],
            "answer": "No model could produce a result.",
        }

    def _detect_tool_signals(self, question: str) -> list[str]:
        lowered = question.lower()
        signals: list[str] = []

        if self._URL_RE.search(question):
            signals.append("url_present")
        if self._PATH_RE.search(question):
            signals.append("file_path_present")

        explicit_keywords = {
            "use tool": "explicit_tool_request",
            "read file": "explicit_file_read",
            "open file": "explicit_file_read",
            "show file": "explicit_file_read",
            "list directory": "explicit_directory_request",
            "write file": "explicit_file_write",
            "modify file": "explicit_file_write",
            "replace in file": "explicit_file_write",
            "extract pdf": "explicit_pdf_request",
            "extract docx": "explicit_docx_request",
            "summarize file": "explicit_summary_request",
            "fetch url": "explicit_url_request",
            "open url": "explicit_url_request",
            "search web": "explicit_url_request",
            "search internet": "explicit_url_request",
        }
        for phrase, signal in explicit_keywords.items():
            if phrase in lowered:
                signals.append(signal)

        action_words = [
            "read ",
            "open ",
            "list ",
            "write ",
            "modify ",
            "replace ",
            "extract ",
            "summarize ",
            "save ",
            "fetch ",
            "download ",
        ]
        if any(word in lowered for word in action_words) and ("url_present" in signals or "file_path_present" in signals):
            signals.append("action_plus_target")

        return sorted(set(signals))

    def _stream_answer(
        self,
        model_name: str,
        role: str,
        question: str,
        tool_results: list[ToolResult],
        on_token: Callable[[str], None] | None = None,
    ) -> str:
        system_prompt = build_answer_system_prompt(self.config, role)
        user_prompt = build_answer_user_prompt(question, tool_results)
        pieces: list[str] = []
        for chunk in self.client.stream_text(
            model=model_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            options={
                "temperature": self.config.assistant.temperature,
                **self.config.generation,
            },
        ):
            pieces.append(chunk)
            if on_token:
                on_token(chunk)
        return "".join(pieces).strip()

    def _parse_turn(self, raw: str) -> AgentTurn:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            return AgentTurn(notes=f"Model returned invalid JSON: {exc}", needs_tools=False)

        tool_calls: list[ToolCall] = []
        for item in payload.get("tool_calls", []) or []:
            if isinstance(item, dict) and "name" in item:
                tool_calls.append(ToolCall(name=item["name"], arguments=item.get("arguments", {})))

        notes = payload.get("notes")
        if notes is not None:
            notes = str(notes)

        return AgentTurn(
            needs_tools=bool(payload.get("needs_tools", False)),
            tool_calls=tool_calls,
            notes=notes,
        )
