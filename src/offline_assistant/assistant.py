from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable
from pathlib import Path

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
        r"([A-Za-z]:\\[^\s]+|\.{0,2}[\\/][^\s]+|[^\s]+\.[A-Za-z0-9]{1,12})",
        re.IGNORECASE,
    )
    _QUOTED_PATH_RE = re.compile(r'["\']([^"\']+\.[A-Za-z0-9]{1,12})["\']', re.IGNORECASE)

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.client = OllamaClient(
            base_url=config.ollama.base_url,
            timeout_seconds=config.ollama.api_timeout_seconds,
        )
        self.tools = ToolRegistry(config)
        self.installed_models: list[InstalledModel] = []
        self.history: list[tuple[str, str]] = []
        self.last_answer_text: str = ""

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
        request_flags = self._analyze_request(question)

        direct_read_result = self._handle_direct_read_request(
            question=question,
            model_name=candidates[0],
            role=routed.role,
            request_flags=request_flags,
        )
        if direct_read_result is not None:
            self._remember_turn(question, direct_read_result["answer"])
            return direct_read_result

        direct_file_result = self._handle_direct_file_request(
            question=question,
            model_name=candidates[0],
            role=routed.role,
            request_flags=request_flags,
        )
        if direct_file_result is not None:
            self._remember_turn(question, direct_file_result["answer"])
            return direct_file_result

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
                conversation_context=self._conversation_context(),
                on_token=on_token,
            )
            warnings = self._capability_warnings(model_name, request_flags)
            result = {
                "model": model_name,
                "role": routed.role,
                "reason": "plain text mode; no explicit tool trigger detected",
                "notes": None,
                "tool_results": [],
                "warnings": warnings,
                "answer": answer or "No model could produce a result.",
            }
            self._remember_turn(question, result["answer"])
            return result

        for model_name in candidates:
            tool_results: list[ToolResult] = []
            turn_data: AgentTurn | None = None
            warnings = self._capability_warnings(model_name, request_flags)

            for _ in range(self.config.assistant.max_turns):
                if on_status:
                    on_status(f"Planning with {model_name}")

                system_prompt = build_planner_system_prompt(self.config, routed.role)
                user_prompt = "\n\n".join(
                    [
                        build_tool_gate_prompt(question, detected_signals, self._conversation_context()),
                        build_planner_user_prompt(
                            question,
                            self.tools.schemas(),
                            tool_results,
                            self._conversation_context(),
                        ),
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
                tool_results.extend(self.tools.execute(call) for call in turn_data.tool_calls[:3])

            failure_message = self._build_task_failure_message(model_name, request_flags, tool_results, turn_data)
            if failure_message:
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
                    "warnings": warnings,
                    "answer": failure_message,
                }
                continue

            if on_status:
                on_status(f"Answering with {model_name}")
            if on_model:
                on_model(model_name)
            answer = self._stream_answer(
                model_name=model_name,
                role=routed.role,
                question=question,
                tool_results=tool_results,
                conversation_context=self._conversation_context(),
                on_token=on_token,
            )
            if answer.strip():
                result = {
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
                "warnings": warnings,
                "answer": answer,
            }
                self._remember_turn(question, result["answer"])
                return result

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
                "warnings": warnings,
                "answer": "The assistant stopped before producing a final answer. Try a simpler request or adjust your configured model roles.",
            }

        final_result = last_result or {
            "model": routed.model_name,
            "role": routed.role,
            "reason": routed.reason,
            "notes": None,
            "tool_results": [],
            "warnings": [],
            "answer": "No model could produce a result.",
        }
        self._remember_turn(question, final_result["answer"])
        return final_result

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
            "run command": "terminal_request",
            "execute command": "terminal_request",
            "run tests": "terminal_request",
            "run test": "terminal_request",
            "compile ": "terminal_request",
            "build ": "terminal_request",
            "check compiler": "terminal_request",
            "compiler version": "terminal_request",
            "python version": "terminal_request",
            "version of python": "terminal_request",
            "which compiler": "terminal_request",
            "compiler installed": "terminal_request",
            "compiler availability": "terminal_request",
            "terminal command": "terminal_request",
            "install dependencies": "terminal_request",
            "delete ": "terminal_request",
            "remove ": "terminal_request",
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
            "execute ",
            "compile ",
            "build ",
            "test ",
            "run ",
            "delete ",
            "remove ",
            "rename ",
        ]
        if any(word in lowered for word in action_words) and (
            "url_present" in signals or "file_path_present" in signals or any(
                keyword in lowered for keyword in ["code", "program", "compiler", "test", "project", "command"]
            )
        ):
            signals.append("action_plus_target")

        return sorted(set(signals))

    def _stream_answer(
        self,
        model_name: str,
        role: str,
        question: str,
        tool_results: list[ToolResult],
        conversation_context: str | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> str:
        system_prompt = build_answer_system_prompt(self.config, role)
        user_prompt = build_answer_user_prompt(question, tool_results, conversation_context)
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

    def _handle_direct_file_request(
        self,
        question: str,
        model_name: str,
        role: str,
        request_flags: dict[str, bool],
    ) -> dict | None:
        path = self._extract_target_path(question)
        if path is None or not request_flags["explicit_file_write"]:
            return None

        referenced_code = self._resolve_referenced_code(question)
        if referenced_code is not None:
            write_result = self.tools.execute(
                ToolCall(
                    name="write_file",
                    arguments={
                        "path": str(path),
                        "content": referenced_code,
                    },
                )
            )
            answer = (
                f"Updated {path.name} using the code from the previous conversation turn."
                if write_result.ok
                else f"Could not write the previously generated code into {path.name}. {write_result.content}"
            )
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="conversation code handoff",
                tool_results=[write_result],
                warnings=self._capability_warnings(model_name, request_flags),
                answer=answer,
            )

        write_mode = self._classify_write_mode(question, path)
        tool_results: list[ToolResult] = []

        if write_mode in {"modify", "append"}:
            read_result = self.tools.execute(ToolCall(name="read_file", arguments={"path": str(path)}))
            tool_results.append(read_result)
            if not read_result.ok:
                return self._direct_file_response(
                    model_name=model_name,
                    role=role,
                    reason="direct file-edit flow",
                    tool_results=tool_results,
                    warnings=self._capability_warnings(model_name, request_flags),
                    answer=f"Could not read {path} before editing it. {read_result.content}",
                )
            source_text = read_result.content
        else:
            source_text = ""

        try:
            generated_text = self._generate_file_text(
                model_name=model_name,
                question=question,
                path=path,
                write_mode=write_mode,
                source_text=source_text,
            )
        except Exception as exc:
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="direct file-edit flow",
                tool_results=tool_results,
                warnings=self._capability_warnings(model_name, request_flags),
                answer=(
                    f"The model '{model_name}' could not prepare reliable file content for {path.name}. "
                    f"Reason: {type(exc).__name__}: {exc}"
                ),
            )

        generated_text = self._normalize_generated_file_text(path, generated_text)

        validation_error = self._validate_generated_file_text(
            question=question,
            path=path,
            generated_text=generated_text,
            write_mode=write_mode,
            source_text=source_text,
        )
        if validation_error:
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="direct file-edit flow",
                tool_results=tool_results,
                warnings=self._capability_warnings(model_name, request_flags),
                answer=validation_error,
            )

        write_result = self.tools.execute(
            ToolCall(
                name="write_file",
                arguments={
                    "path": str(path),
                    "content": generated_text,
                },
            )
        )
        tool_results.append(write_result)

        if not write_result.ok:
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="direct file-edit flow",
                tool_results=tool_results,
                warnings=self._capability_warnings(model_name, request_flags),
                answer=f"Generated updated content for {path.name}, but saving the file failed. {write_result.content}",
            )

        verification_result = self.tools.execute(ToolCall(name="read_file", arguments={"path": str(path)}))
        tool_results.append(verification_result)
        if not verification_result.ok:
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="direct file-edit flow",
                tool_results=tool_results,
                warnings=self._capability_warnings(model_name, request_flags),
                answer=f"Saved {path.name}, but verification read failed. {verification_result.content}",
            )

        if verification_result.content != generated_text:
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="direct file-edit flow",
                tool_results=tool_results,
                warnings=self._capability_warnings(model_name, request_flags),
                answer=f"Saved {path.name}, but the verification content did not match the generated output.",
            )

        return self._direct_file_response(
            model_name=model_name,
            role=role,
            reason="direct file-edit flow",
            tool_results=tool_results,
            warnings=self._capability_warnings(model_name, request_flags),
            answer=(
                f"Updated {path.name} successfully using the direct file-edit flow. "
                f"The file content was generated, written, and verified."
            ),
        )

    def _handle_direct_read_request(
        self,
        question: str,
        model_name: str,
        role: str,
        request_flags: dict[str, bool],
    ) -> dict | None:
        path = self._extract_target_path(question)
        if path is None or not request_flags["explicit_file_read"]:
            return None

        read_result = self.tools.execute(ToolCall(name="read_file", arguments={"path": str(path)}))
        if not read_result.ok:
            return self._direct_file_response(
                model_name=model_name,
                role=role,
                reason="direct file-read flow",
                tool_results=[read_result],
                warnings=self._capability_warnings(model_name, request_flags),
                answer=f"Could not read {path.name}. {read_result.content}",
            )

        lowered = question.lower()
        if any(phrase in lowered for phrase in ["what is the content", "tell me the content", "tell me what is inside", "show the content", "content inside"]):
            answer = f"Contents of {path.name}:\n\n{read_result.content}"
        else:
            answer = read_result.content

        return self._direct_file_response(
            model_name=model_name,
            role=role,
            reason="direct file-read flow",
            tool_results=[read_result],
            warnings=self._capability_warnings(model_name, request_flags),
            answer=answer,
        )

    def _analyze_request(self, question: str) -> dict[str, bool]:
        lowered = question.lower()
        return {
            "mentions_path": bool(self._PATH_RE.search(question)),
            "explicit_file_read": any(
                phrase in lowered
                for phrase in [
                    "read ",
                    "read the ",
                    "open ",
                    "show ",
                    "display ",
                    "tell me the content",
                    "what is inside",
                    "content inside",
                ]
            ),
            "explicit_file_write": any(
                phrase in lowered
                for phrase in [
                    "write ",
                    "write to ",
                    "save ",
                    "save to ",
                    "modify ",
                    "update ",
                    "edit ",
                    "rewrite ",
                    "replace ",
                    "append ",
                ]
            ),
            "explicit_replace": "replace " in lowered,
        }

    def _extract_target_path(self, question: str) -> Path | None:
        match = self._QUOTED_PATH_RE.search(question)
        if match:
            return Path(match.group(1))

        match = self._PATH_RE.search(question)
        if not match:
            return None
        return Path(match.group(1))

    def _classify_write_mode(self, question: str, path: Path) -> str:
        lowered = question.lower()
        if "append " in lowered:
            return "append"
        if any(word in lowered for word in ["modify ", "edit ", "update ", "rewrite ", "replace "]):
            return "modify"
        if any(word in lowered for word in ["write ", "write to ", "save ", "save to ", "create "]):
            return "write"
        return "write"

    def _generate_file_text(
        self,
        model_name: str,
        question: str,
        path: Path,
        write_mode: str,
        source_text: str,
    ) -> str:
        if path.suffix.lower() == ".py":
            system_prompt = "\n".join(
                [
                    "You generate Python source files for a local coding assistant.",
                    f"Active workspace: {self.config.workspace_root}",
                    "All local file operations must stay inside this workspace.",
                    "Return only valid Python code.",
                    "Do not add markdown fences.",
                    "Do not explain the code.",
                    "Prefer complete working scripts over placeholders.",
                    "Do not return trivial examples like print('Hello world') unless the user asked for that specifically.",
                ]
            )
        else:
            system_prompt = "\n".join(
                [
                    "You generate file contents for a local coding assistant.",
                    f"Active workspace: {self.config.workspace_root}",
                    "All local file operations must stay inside this workspace.",
                    "Return plain text only.",
                    "Do not add markdown fences.",
                    "Do not explain what you changed.",
                    "Do not refuse unless the task is impossible.",
                ]
            )

        if write_mode == "write":
            user_prompt = "\n".join(
                [
                    f"Target file: {path.name}",
                    "Task: Generate the exact file contents requested by the user.",
                    "Return only the content that should be written into the file.",
                    "If the file already exists, overwrite it completely unless the user explicitly asked to preserve parts of it.",
                    "Ignore the file destination wording and focus on the requested content itself.",
                    "",
                    "User request:",
                    self._strip_path_instruction(question, path),
                ]
            )
        elif write_mode == "append":
            user_prompt = "\n".join(
                [
                    f"Target file: {path.name}",
                    "Task: Append new content while preserving the existing file content.",
                    "Return the full final file contents after the append.",
                    "",
                    "Existing file content:",
                    source_text,
                    "",
                    "User request:",
                    self._strip_path_instruction(question, path),
                ]
            )
        else:
            user_prompt = "\n".join(
                [
                    f"Target file: {path.name}",
                    "Task: Update the existing file to satisfy the user request.",
                    "Preserve unchanged content unless the user asked to replace it.",
                    "Return the full final file contents only.",
                    "",
                    "Existing file content:",
                    source_text,
                    "",
                    "User request:",
                    self._strip_path_instruction(question, path),
                ]
            )

        return self.client.generate_text(
            model=model_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            options={
                "temperature": min(self.config.assistant.temperature, 0.2),
                **self.config.generation,
            },
        ).strip()

    def _validate_generated_file_text(
        self,
        question: str,
        path: Path,
        generated_text: str,
        write_mode: str,
        source_text: str,
    ) -> str | None:
        lowered = generated_text.lower()
        failure_markers = [
            "i can't",
            "i cannot",
            "i'm sorry",
            "i am sorry",
            "as an ai",
        ]
        if any(marker in lowered for marker in failure_markers):
            return "The model produced a conversational response instead of clean file content, so the file was not changed."

        if not generated_text.strip():
            return "The model returned empty file content, so the file was not changed."

        if any(word in question.lower() for word in ["essay", "article", "story", "paragraph"]) and len(generated_text.strip()) < 120:
            return "The model returned content that is too short for the requested writing task, so the file was not changed."

        if write_mode in {"modify", "append"} and generated_text == source_text:
            return "The model returned the original file unchanged, so the requested edit was not applied."

        if path.suffix.lower() == ".py":
            python_error = self._validate_python_output(question, generated_text)
            if python_error:
                return python_error

        return None

    def _normalize_generated_file_text(self, path: Path, generated_text: str) -> str:
        text = generated_text.strip()
        extracted_code = self._extract_code_from_text(text)
        if extracted_code:
            return extracted_code.strip()

        if path.suffix.lower() != ".py":
            return text

        lines = text.splitlines()
        code_start = None
        for index, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith(("import ", "from ", "def ", "class ", "if ", "for ", "while ", "try:", "@")):
                code_start = index
                break
            if "=" in stripped or stripped.endswith(":") or stripped.startswith("print("):
                code_start = index
                break
        if code_start is not None:
            return "\n".join(lines[code_start:]).strip()
        return text

    def _strip_path_instruction(self, question: str, path: Path) -> str:
        stripped = question.strip()
        candidates = [
            str(path),
            str(path).replace("\\", "/"),
            str(path).replace("/", "\\"),
            path.name,
        ]
        for candidate in candidates:
            patterns = [
                rf'\s+in\s+["\']?{re.escape(candidate)}["\']?\s*$',
                rf'\s+into\s+["\']?{re.escape(candidate)}["\']?\s*$',
                rf'\s+to\s+["\']?{re.escape(candidate)}["\']?\s*$',
            ]
            for pattern in patterns:
                updated = re.sub(pattern, "", stripped, flags=re.IGNORECASE)
                if updated != stripped:
                    stripped = updated.strip()
        return stripped

    def _validate_python_output(self, question: str, generated_text: str) -> str | None:
        try:
            ast.parse(generated_text)
        except SyntaxError as exc:
            return f"The model returned invalid Python code, so the file was not changed. SyntaxError: {exc.msg}"

        normalized = generated_text.strip().lower()
        if normalized in {'print("hello world")', "print('hello world')", 'print("hello, world!")', "print('hello, world!')"}:
            return "The model returned a trivial placeholder script instead of the requested Python program, so the file was not changed."

        question_lower = question.lower()
        if "sort" in question_lower and not any(token in normalized for token in ["sorted(", ".sort("]):
            return "The generated Python code does not appear to implement sorting, so the file was not changed."

        if "file" in question_lower and not any(token in normalized for token in ["pathlib", "os.listdir", "iterdir(", "glob("]):
            return "The generated Python code does not appear to work with files, so the file was not changed."

        return None

    def _direct_file_response(
        self,
        model_name: str,
        role: str,
        reason: str,
        tool_results: list[ToolResult],
        warnings: list[str],
        answer: str,
    ) -> dict:
        return {
            "model": model_name,
            "role": role,
            "reason": reason,
            "notes": None,
            "tool_results": [
                {
                    "name": result.name,
                    "ok": result.ok,
                    "content": trim_text(result.content, 1200),
                }
                for result in tool_results
            ],
            "warnings": warnings,
            "answer": answer,
        }

    def _remember_turn(self, user_text: str, assistant_text: str) -> None:
        self.history.append(("user", user_text))
        self.history.append(("assistant", assistant_text))
        self.last_answer_text = assistant_text
        max_entries = 8
        if len(self.history) > max_entries:
            self.history = self.history[-max_entries:]

    def _conversation_context(self) -> str:
        if not self.history:
            return ""
        lines = []
        for role, text in self.history[-6:]:
            label = "User" if role == "user" else "Assistant"
            lines.append(f"{label}: {trim_text(text, 800)}")
        return "\n\n".join(lines)

    def _resolve_referenced_code(self, question: str) -> str | None:
        lowered = question.lower()
        if not any(phrase in lowered for phrase in ["this code", "above code", "previous code", "that code"]):
            return None
        if not self.last_answer_text:
            return None
        code = self._extract_code_from_text(self.last_answer_text)
        if code:
            return code
        return None

    def _extract_code_from_text(self, text: str) -> str | None:
        fenced_blocks = re.findall(r"```(?:\w+)?\n(.*?)```", text, flags=re.DOTALL)
        if fenced_blocks:
            blocks = [block.strip() for block in fenced_blocks if block.strip()]
            if blocks:
                return max(blocks, key=len)
        stripped = text.strip()
        if "\n" in stripped and any(token in stripped for token in ["import ", "def ", "class ", "print(", "for ", "while "]):
            return stripped
        return None

    def _capability_warnings(self, model_name: str, request_flags: dict[str, bool]) -> list[str]:
        warnings: list[str] = []
        lowered = model_name.lower()
        if request_flags["explicit_file_write"] and any(hint in lowered for hint in ["1b", "mini", "tiny"]):
            warnings.append(
                f"Model '{model_name}' may struggle with structured file-edit tasks. "
                "If file updates are inconsistent, switch to a stronger instruction-following or coding model."
            )
        return warnings

    def _build_task_failure_message(
        self,
        model_name: str,
        request_flags: dict[str, bool],
        tool_results: list[ToolResult],
        turn_data: AgentTurn | None,
    ) -> str | None:
        if not request_flags["explicit_file_write"] or not request_flags["mentions_path"]:
            return None

        successful_write = any(
            result.ok and result.name in {"write_file", "replace_in_file"} for result in tool_results
        )
        if successful_write:
            return None

        successful_read = any(result.ok and result.name == "read_file" for result in tool_results)
        failure_lines = [
            f"The model '{model_name}' did not complete the requested file change.",
        ]
        if successful_read and not successful_write:
            failure_lines.append(
                "It was able to inspect the file, but it did not produce a reliable write operation."
            )
        else:
            failure_lines.append(
                "It did not produce a valid file-writing tool call for this request."
            )
        if turn_data and turn_data.notes:
            failure_lines.append(f"Planner note: {turn_data.notes}")
        failure_lines.append(
            "Try a clearer file-edit instruction or switch to a stronger coding/instruction-following model."
        )
        return " ".join(failure_lines)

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
