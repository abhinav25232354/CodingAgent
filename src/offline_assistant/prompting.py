from __future__ import annotations

from .models import AppConfig, ToolResult
from .utils import pretty_json


def build_planner_system_prompt(config: AppConfig, role: str) -> str:
    role_map = {
        "coding": "coding_addendum",
        "general": "general_addendum",
        "summary": "summary_addendum",
        "document": "document_addendum",
        "reasoning": "general_addendum",
    }
    base = config.system_prompts["base_system_prompt"]
    addendum = config.system_prompts.get(role_map.get(role, "general_addendum"), "")

    schema = """
Return strict JSON with this shape:
{
  "notes": "short optional reasoning note",
  "needs_tools": true,
  "tool_calls": [
    {
      "name": "tool_name",
      "arguments": {
        "arg1": "value"
      }
    }
  ]
}

Rules:
- Output valid JSON only.
- This planner never speaks to the user directly.
- For casual chat, greetings, or simple knowledge questions that do not need files, URLs, or documents, return "needs_tools": false and an empty "tool_calls" list.
- Use run_command for terminal work the user requests or that is needed to verify a coding task, such as checking a compiler, building, running tests, or executing project code.
- Only use other tools when the user clearly asked for file, folder, URL, PDF, DOCX, or text transformation work.
- If the user asks to write, save, modify, or replace content in a local file, you must use a file-writing tool before the task is considered complete.
- For multi-step coding tasks, use tools iteratively: inspect, make the requested change, run relevant checks, and use their actual output to decide what to do next. Never claim a command ran unless its result confirms execution.
- Never use terminal commands to evade permission checks or workspace boundaries. Do not combine commands, use redirection, or shell expansion to disguise their effects.
- If the request includes a URL, prefer the URL tool.
- If the request includes a local file path, prefer file or document tools.
- If no clear tool signal is present, do not use any tool.
- Use at most 3 tool calls in a single turn.
- Do not invent tool names or arguments.
- If a requested file operation cannot be completed with the available tools, return "needs_tools": false and explain the limitation in "notes".
""".strip()

    workspace_context = (
        f"Active workspace: {config.workspace_root}\n"
        "All local file operations must stay inside this workspace. "
        "Resolve relative file paths from this directory."
    )
    return f"{base}\n\n{workspace_context}\n\n{addendum}\n\n{schema}"


def build_planner_user_prompt(
    user_text: str,
    available_tools: list[dict],
    tool_results: list[ToolResult],
    conversation_context: str | None = None,
) -> str:
    sections = []
    if conversation_context:
        sections.extend(
            [
                "Recent conversation context:",
                conversation_context.strip(),
                "",
            ]
        )
    sections.extend(
        [
            "User request:",
            user_text.strip(),
            "",
            "Available tools:",
            pretty_json(available_tools),
        ]
    )
    if tool_results:
        sections.extend(
            [
                "",
                "Recent tool results:",
                pretty_json(
                    [
                        {
                            "name": result.name,
                            "ok": result.ok,
                            "content": result.content,
                        }
                        for result in tool_results
                    ]
                ),
            ]
        )
    return "\n".join(sections)


def build_tool_gate_prompt(user_text: str, detected_signals: list[str], conversation_context: str | None = None) -> str:
    sections = ["Use tools only if the user clearly requested or implied them."]
    if conversation_context:
        sections.extend(
            [
                "Recent conversation context:",
                conversation_context.strip(),
                "",
            ]
        )
    sections.extend(
        [
            "Detected tool signals:",
            pretty_json(detected_signals),
            "",
            "User request:",
            user_text.strip(),
        ]
    )
    return "\n".join(sections)


def build_answer_system_prompt(config: AppConfig, role: str) -> str:
    role_map = {
        "coding": "coding_addendum",
        "general": "general_addendum",
        "summary": "summary_addendum",
        "document": "document_addendum",
        "reasoning": "general_addendum",
    }
    base = config.system_prompts["base_system_prompt"]
    addendum = config.system_prompts.get(role_map.get(role, "general_addendum"), "")
    answer_rules = """
You are now answering the user directly.
Write plain text, not JSON.
Be concise, natural, and useful.
Use tool results when present.
For terminal commands, report success only when the command result has status "completed" and exit code 0.
Do not mention internal planning, role selection, or hidden schema instructions.
""".strip()
    workspace_context = (
        f"Active workspace: {config.workspace_root}\n"
        "All local file operations must stay inside this workspace. "
        "Resolve relative file paths from this directory."
    )
    return f"{base}\n\n{workspace_context}\n\n{addendum}\n\n{answer_rules}"


def build_answer_user_prompt(
    user_text: str,
    tool_results: list[ToolResult],
    conversation_context: str | None = None,
) -> str:
    sections = []
    if conversation_context:
        sections.extend(
            [
                "Recent conversation context:",
                conversation_context.strip(),
                "",
            ]
        )
    sections.extend(["User request:", user_text.strip()])
    if tool_results:
        sections.extend(
            [
                "",
                "Tool results you must rely on if relevant:",
                pretty_json(
                    [
                        {
                            "name": result.name,
                            "ok": result.ok,
                            "content": result.content,
                        }
                        for result in tool_results
                    ]
                ),
            ]
        )
    return "\n".join(sections)
