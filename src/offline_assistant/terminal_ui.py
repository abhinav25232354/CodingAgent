from __future__ import annotations

import os
import shutil
import sys
import textwrap
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.input import Input, create_input
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.output import Output, create_output
from prompt_toolkit.styles import Style

from . import __version__
from .models import AppConfig

_TERMINAL_SETUP_ERRORS: tuple[type[Exception], ...] = (OSError, RuntimeError)
if os.name == "nt":
    from prompt_toolkit.output.win32 import NoConsoleScreenBufferError

    _TERMINAL_SETUP_ERRORS += (NoConsoleScreenBufferError,)


@dataclass(frozen=True, slots=True)
class SlashCommand:
    name: str
    description: str
    handler: str
    argument_hint: str = ""


SLASH_COMMANDS = {
    command.name: command
    for command in (
        SlashCommand("/help", "Show available commands", "help"),
        SlashCommand("/settings", "Open interactive settings", "settings"),
        SlashCommand("/permission", "Change permission mode", "permission", "manual|auto|all"),
        SlashCommand("/permissions", "Alias for /permission", "permission", "manual|auto|all"),
        SlashCommand("/model", "Show or switch the active model", "model", "model name"),
        SlashCommand("/models", "List installed Ollama models", "models"),
        SlashCommand("/doctor", "Diagnose the local runtime", "doctor"),
        SlashCommand("/workspace", "Show the active workspace", "workspace"),
        SlashCommand("/tools", "List available tools", "tools"),
        SlashCommand("/status", "Show model, workspace, and permissions", "status"),
        SlashCommand("/commands", "Show recent terminal commands", "commands"),
        SlashCommand("/reload", "Reload configuration from disk", "reload"),
        SlashCommand("/exit", "Exit DexCode", "exit"),
    )
}


class TerminalTheme:
    _ANSI = {
        "heading": "\033[1;38;5;33m",
        "blue": "\033[38;5;33m",
        "accent": "\033[38;5;39m",
        "success": "\033[38;5;34m",
        "warning": "\033[38;5;220m",
        "error": "\033[38;5;160m",
        "muted": "\033[38;5;244m",
        "reset": "\033[0m",
    }

    def __init__(self, config: AppConfig) -> None:
        self.theme = config.ui.theme
        self.enabled = (
            self.theme == "blue"
            and "NO_COLOR" not in os.environ
            and bool(getattr(sys.stdout, "isatty", lambda: False)())
            and os.environ.get("TERM", "").lower() != "dumb"
        )

    def paint(self, text: str, role: str) -> str:
        if not self.enabled or role not in self._ANSI:
            return text
        return f"{self._ANSI[role]}{text}{self._ANSI['reset']}"

    @property
    def prompt_style(self) -> Style:
        if not self.enabled:
            return Style.from_dict({})
        return Style.from_dict(
            {
                "prompt": "bold #2878c8",
                "suggestion": "#42bde8",
                "completion-menu": "bg:#f0f6fc #24292f",
                "completion-menu.completion": "bg:#f0f6fc #24292f",
                "completion-menu.completion.current": "bg:#0969da #ffffff bold",
                "completion-menu.meta.completion": "#57606a",
                "completion-menu.meta.completion.current": "#ffffff",
                "approval": "bold #b58100",
            }
        )


class SlashCommandCompleter(Completer):
    def __init__(self, model_names: Callable[[], Iterable[str]]) -> None:
        self.model_names = model_names

    def get_completions(self, document, complete_event):
        before = document.text_before_cursor
        if not before.startswith("/") or "\n" in before:
            return
        command_text, separator, argument_text = before.partition(" ")
        if not separator:
            for command in SLASH_COMMANDS.values():
                if command.name.startswith(command_text):
                    meta = command.description
                    if command.argument_hint:
                        meta = f"{meta} ({command.argument_hint})"
                    yield Completion(
                        command.name,
                        start_position=-len(command_text),
                        display_meta=meta,
                    )
            return

        command = SLASH_COMMANDS.get(command_text)
        if command is None:
            return
        argument_prefix = argument_text.rsplit(" ", 1)[-1]
        if command.handler == "permission":
            choices = ("manual", "auto", "all")
        elif command.handler == "model":
            choices = tuple(self.model_names())
        else:
            choices = ()
        for choice in choices:
            if choice.startswith(argument_prefix):
                yield Completion(choice, start_position=-len(argument_prefix))


class InteractivePrompt:
    def __init__(
        self,
        theme: TerminalTheme,
        model_names: Callable[[], Iterable[str]],
        *,
        input: Input | None = None,
        output: Output | None = None,
        interactive: bool | None = None,
    ) -> None:
        self.theme = theme
        raw_input = sys.stdin
        raw_output = sys.stdout
        self.interactive = (
            bool(
                getattr(raw_input, "isatty", lambda: False)()
                and getattr(raw_output, "isatty", lambda: False)()
            )
            if interactive is None
            else interactive
        )
        self.session = None
        self._multiline = False
        self.fallback_reason: str | None = None
        self.cpr_supported: bool | None = None
        if self.interactive:
            bindings = KeyBindings()

            def available_completions(buffer):
                if buffer.completer is None:
                    return []
                return list(
                    buffer.completer.get_completions(
                        buffer.document,
                        CompleteEvent(completion_requested=True),
                    )
                )

            def selected_completion(buffer):
                state = buffer.complete_state
                if state is not None and state.current_completion is not None:
                    return state.current_completion
                completions = available_completions(buffer)
                return completions[0] if completions else None

            def move_completion(event, backwards: bool) -> None:
                buffer = event.current_buffer
                if buffer.complete_state is None:
                    completions = available_completions(buffer)
                    if completions:
                        # Seed suggestions synchronously so arrow keys work immediately.
                        buffer._set_completions(completions)
                if buffer.complete_state is not None:
                    if backwards:
                        buffer.complete_previous()
                    else:
                        buffer.complete_next()
                elif backwards:
                    buffer.auto_up(count=event.arg)
                else:
                    buffer.auto_down(count=event.arg)

            @bindings.add("tab")
            def complete(event) -> None:
                buffer = event.current_buffer
                completion = selected_completion(buffer)
                if completion is not None:
                    buffer.apply_completion(completion)

            @bindings.add("up")
            def previous_completion(event) -> None:
                move_completion(event, backwards=True)

            @bindings.add("down")
            def next_completion(event) -> None:
                move_completion(event, backwards=False)

            @bindings.add("enter")
            def accept_or_newline(event) -> None:
                buffer = event.current_buffer
                completion = (
                    selected_completion(buffer) if buffer.complete_state else None
                )
                if completion is not None:
                    buffer.apply_completion(completion)
                    buffer.validate_and_handle()
                    return
                if not self._multiline or buffer.text.lstrip().startswith("/"):
                    buffer.validate_and_handle()
                else:
                    buffer.insert_text("\n")

            @bindings.add("escape")
            def dismiss_completions(event) -> None:
                if event.current_buffer.complete_state is not None:
                    event.current_buffer.cancel_completion()

            bindings.add("escape", "enter")(
                lambda event: event.current_buffer.validate_and_handle()
            )
            bindings.add("c-d")(self._handle_eof)
            if os.name == "nt":
                bindings.add("c-z")(self._handle_eof)
            try:
                terminal_input = input if input is not None else create_input()
                terminal_output = output if output is not None else create_output()
                if not isinstance(terminal_input, Input):
                    raise TypeError("Terminal input must implement prompt_toolkit.Input.")
                if not isinstance(terminal_output, Output):
                    raise TypeError("Terminal output must implement prompt_toolkit.Output.")
                self.cpr_supported = terminal_output.responds_to_cpr
                self.session = PromptSession(
                    history=InMemoryHistory(),
                    completer=SlashCommandCompleter(model_names),
                    complete_while_typing=True,
                    key_bindings=bindings,
                    style=theme.prompt_style,
                    input=terminal_input,
                    output=terminal_output,
                )
            except _TERMINAL_SETUP_ERRORS as exc:
                self.interactive = False
                self.fallback_reason = str(exc)

    def _handle_eof(self, event) -> None:
        if not event.current_buffer.text:
            event.app.exit(exception=EOFError)

    def set_theme(self, theme: TerminalTheme) -> None:
        self.theme = theme
        if self.session is not None:
            self.session.style = theme.prompt_style

    def read(
        self,
        message: str,
        *,
        multiline: bool = False,
        role: str = "prompt",
        suggestions: bool = True,
    ) -> str:
        if self.session is None:
            return input(message)
        self._multiline = multiline
        prompt = FormattedText([(f"class:{role}", message)])
        return self.session.prompt(
            prompt,
            multiline=multiline,
            complete_while_typing=suggestions,
            prompt_continuation=lambda width, line_number, is_soft_wrap: " " * min(width, 4),
        )


def print_startup_banner(
    config: AppConfig,
    model_name: str,
    connection_status: str,
    theme: TerminalTheme,
    *,
    width: int | None = None,
) -> None:
    width = width or shutil.get_terminal_size(fallback=(80, 24)).columns
    art = (
        "██████╗ ███████╗██╗  ██╗ ██████╗ ██████╗ ██████╗ ███████╗",
        "██╔══██╗██╔════╝╚██╗██╔╝██╔════╝██╔═══██╗██╔══██╗██╔════╝",
        "██║  ██║█████╗   ╚███╔╝ ██║     ██║   ██║██║  ██║█████╗",
        "██║  ██║██╔══╝   ██╔██╗ ██║     ██║   ██║██║  ██║██╔══╝",
        "██████╔╝███████╗██╔╝ ██╗╚██████╗╚██████╔╝██████╔╝███████╗",
        "╚═════╝ ╚══════╝╚═╝  ╚═╝ ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝",
    )
    encoding = getattr(sys.stdout, "encoding", None)
    supports_art = True
    if encoding:
        try:
            "\n".join(art).encode(encoding)
        except (LookupError, UnicodeEncodeError):
            supports_art = False
    if width >= 62 and supports_art:
        for index, line in enumerate(art):
            role = "accent" if index in {1, 4} else "heading"
            print(theme.paint(line, role))
        print(theme.paint("              Developed by Abhinav", "muted"))
    else:
        print(theme.paint("DEXCODE", "heading"))
        print(theme.paint("Developed by Abhinav", "muted"))

    if width >= 100:
        details = (
            f"DexCode {__version__}  |  Model: {model_name}  |  Ollama: {connection_status}",
            f"Workspace: {config.workspace_root}",
            f"Permission mode: {config.permissions.mode.title()}",
        )
    else:
        details = (
            f"DexCode {__version__}",
            f"Model: {model_name}",
            f"Ollama: {connection_status}",
            f"Workspace: {config.workspace_root}",
            f"Permission mode: {config.permissions.mode.title()}",
        )
    for detail in details:
        wrapped = textwrap.wrap(
            detail,
            width=max(8, width - 2),
            break_long_words=True,
            break_on_hyphens=False,
        ) or [""]
        for index, line in enumerate(wrapped):
            print(line if index == 0 else f"  {line}")
    print()
