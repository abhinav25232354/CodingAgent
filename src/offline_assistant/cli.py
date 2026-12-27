from __future__ import annotations

import argparse
import itertools
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit

from prompt_toolkit import __version__ as prompt_toolkit_version
from prompt_toolkit.shortcuts import input_dialog, radiolist_dialog

from . import __version__
from .assistant import OfflineAssistant
from .config import config_as_json, load_config, save_permission_mode, save_settings
from .entrypoint import wait_for_double_click_exit
from .models import AppConfig
from .ollama_client import OllamaClient
from .routing import choose_model
from .terminal_ui import (
    SLASH_COMMANDS,
    InteractivePrompt,
    SlashCommand,
    TerminalTheme,
    print_startup_banner,
)


def _config_root() -> Path:
    configured_root = os.environ.get("DEXCODE_CONFIG_DIR")
    if configured_root:
        config_root = Path(configured_root).expanduser().resolve()
    elif os.name == "nt":
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        config_root = Path(appdata) / "DexCode"
    else:
        xdg_config_home = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        config_root = Path(xdg_config_home) / "dexcode"
    config_root = config_root.expanduser().resolve()
    config_root.mkdir(parents=True, exist_ok=True)

    resource_root = Path(__file__).resolve().parent / "resources"
    source_settings = Path(__file__).resolve().parents[2] / "settings"
    for filename in ("settings.json", "system_prompts.json"):
        destination = config_root / filename
        if destination.exists():
            continue
        source = source_settings / filename
        if not source.is_file():
            source = resource_root / filename
        if source.is_file():
            shutil.copy2(source, destination)
    return config_root


def _workspace_root() -> Path:
    workspace = Path.cwd().resolve()
    if not _needs_workspace_selection(workspace):
        return workspace

    print(
        "DexCode started in its installation or Windows system directory. "
        "Choose a project workspace before continuing."
    )
    while True:
        selected = input("Workspace directory: ").strip().strip('"')
        if not selected:
            raise RuntimeError("A project workspace directory is required.")
        candidate = Path(selected).expanduser().resolve()
        if candidate.is_dir():
            return candidate
        print(f"Not an existing directory: {candidate}")


def _needs_workspace_selection(workspace: Path) -> bool:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    protected_roots = [
        Path(sys.executable).resolve().parent,
        Path(os.environ.get("SystemRoot", r"C:\Windows")).resolve(),
    ]
    for protected_root in protected_roots:
        try:
            workspace.relative_to(protected_root)
            return True
        except ValueError:
            continue
    return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DexCode offline Ollama coding assistant")
    parser.add_argument("--ask", help="Ask a single question and exit.")
    parser.add_argument("--check", action="store_true", help="Check Ollama and the configured model, then exit.")
    parser.add_argument("--doctor", action="store_true", help="Show runtime, terminal, and Ollama diagnostics.")
    parser.add_argument("--debug", action="store_true", help="Show a full traceback when startup fails.")
    parser.add_argument("--version", action="version", version=f"DexCode {__version__}")
    return parser


def _print_help() -> None:
    print("Slash commands:")
    for command in SLASH_COMMANDS.values():
        usage = f" {command.argument_hint}" if command.argument_hint else ""
        print(f"  {command.name + usage:<30} {command.description}")
    print("\nType a message to chat. Use Alt+Enter to submit multiline input.")


class Spinner:
    def __init__(self, theme: TerminalTheme, enabled: bool) -> None:
        self._frames = itertools.cycle(["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"])
        self._status = "Thinking"
        self._theme = theme
        self._enabled = enabled and bool(getattr(sys.stdout, "isatty", lambda: False)())
        encoding = (getattr(sys.stdout, "encoding", None) or "").lower()
        if "utf" not in encoding:
            self._frames = itertools.cycle(["|", "/", "-", "\\"])
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def update(self, status: str) -> None:
        self._status = status

    def start(self) -> None:
        if not self._enabled:
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        waiting_messages = ("Thinking", "Planning next step", "Preparing response")
        previous_status = ""
        rotating = False
        message_index = 0
        last_rotation = time.monotonic()
        while not self._stop_event.is_set():
            if self._status != previous_status:
                previous_status = self._status
                rotating = self._status == "Thinking" or self._status.startswith(
                    ("Planning with ", "Answering with ")
                )
                message_index = 0
                last_rotation = time.monotonic()
            frame = next(self._frames)
            if rotating and time.monotonic() - last_rotation >= 1.2:
                message_index = (message_index + 1) % len(waiting_messages)
                last_rotation = time.monotonic()
            status = waiting_messages[message_index] if rotating else self._status
            line = f"\r{self._theme.paint(frame, 'accent')} {self._theme.paint(status + '...', 'blue')}"
            print(line, end="", flush=True)
            time.sleep(0.1)
        clear = "\r\033[2K" if self._theme.enabled else "\r" + " " * 80 + "\r"
        print(clear, end="", flush=True)

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop_event.set()
        self._thread.join(timeout=1)


def _dim(text: str) -> str:
    return f"\033[2m{text}\033[0m"


def _configured_model(config: AppConfig) -> str | None:
    mode = config.model_selection.mode.lower()
    if mode == "fixed":
        return (
            config.model_selection.active_model.strip()
            or config.models.get("general", "").strip()
            or None
        )
    if mode == "single":
        return config.models.get(config.model_selection.default_role, "").strip() or None
    return None


def _ollama_error_message(config: AppConfig, exc: Exception) -> str:
    if isinstance(exc, FileNotFoundError):
        return (
            "Ollama's command-line tool was not found. "
            "Install Ollama from https://ollama.com/download, start it, then run `dexcode --check`."
        )
    if isinstance(exc, subprocess.TimeoutExpired):
        return (
            "Ollama did not respond to its model check in time. "
            "Start or restart Ollama, then run `dexcode --check` again."
        )
    if isinstance(exc, subprocess.CalledProcessError):
        detail = (exc.stderr or exc.stdout or "").strip()
        message = "Ollama did not respond to `ollama list`. Start Ollama and run `dexcode --check` again."
        return f"{message} Details: {detail}" if detail else message
    if isinstance(exc, (URLError, TimeoutError, ConnectionError)):
        if shutil.which("ollama") is None:
            return (
                "Ollama is not installed or its command-line tool is not on PATH. "
                "Install it from https://ollama.com/download, then run `dexcode --check`."
            )
        return (
            f"Ollama is installed but not responding at {config.ollama.base_url}. "
            "Start Ollama, then run `dexcode --check` again."
        )

    text = str(exc)
    if "no installed ollama models" in text.lower():
        model = _configured_model(config)
        if model:
            return f"No Ollama models are installed. Download one with `ollama pull {model}`."
        return "No Ollama models are installed. Download a model with `ollama pull <model-name>`."
    if "configured model" in text.lower() and "not found" in text.lower():
        model = _configured_model(config)
        if model:
            return f"Configured model '{model}' is not installed. Download it with `ollama pull {model}`."
    return f"{type(exc).__name__}: {text}"


def _print_startup(
    config: AppConfig,
    assistant: OfflineAssistant,
    *,
    show_banner: bool = True,
) -> bool:
    theme = TerminalTheme(config)
    mode = config.model_selection.mode.lower()
    configured_model = _configured_model(config)
    model_label = configured_model or f"automatic ({mode} routing)"

    try:
        models = assistant.refresh_models()
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        if show_banner:
            print_startup_banner(config, model_label, "unavailable", theme)
        print(theme.paint("Ollama: unavailable", "error"))
        print(theme.paint(_ollama_error_message(config, exc), "warning"))
        return False

    if not models:
        if show_banner:
            print_startup_banner(config, model_label, "connected; no models installed", theme)
        print(theme.paint("Ollama: connected, but no models are installed.", "warning"))
        print(
            theme.paint(
                _ollama_error_message(config, RuntimeError("No installed Ollama models were discovered.")),
                "warning",
            )
        )
        return False

    installed_names = {model.name for model in models}
    if configured_model and configured_model not in installed_names:
        if show_banner:
            print_startup_banner(
                config,
                model_label,
                "connected; configured model unavailable",
                theme,
            )
        print(theme.paint(f"Configured model '{configured_model}' is unavailable.", "warning"))
        print(f"Download it manually with `ollama pull {configured_model}`; DexCode will not download models.")
        return False

    try:
        selected = choose_model("", config, models)
    except RuntimeError as exc:
        if show_banner:
            print_startup_banner(config, model_label, "connected; no usable model", theme)
        print(theme.paint("Ollama: connected, but no usable model is configured.", "warning"))
        print(theme.paint(_ollama_error_message(config, exc), "warning"))
        return False

    if show_banner:
        print_startup_banner(
            config,
            selected.model_name,
            f"connected ({len(models)} model(s))",
            theme,
        )
    print(theme.paint(f"Selected model: {selected.model_name}", "success"))
    print(theme.paint(f"Ollama: connected ({len(models)} model(s) available)", "success"))
    return True


def _read_input(
    prompt: InteractivePrompt | None,
    message: str,
    *,
    role: str = "prompt",
    suggestions: bool = False,
) -> str:
    if prompt is not None:
        return prompt.read(message, role=role, suggestions=suggestions)
    return input(message)


def _select_menu(
    title: str,
    text: str,
    values: list[tuple[str, str]],
    prompt: InteractivePrompt | None,
) -> str | None:
    if not values:
        return None
    if prompt is not None and prompt.interactive:
        return radiolist_dialog(
            title=title,
            text=text,
            values=values,
            style=prompt.theme.prompt_style,
        ).run()

    print(title)
    print(text)
    for index, (_, label) in enumerate(values, start=1):
        print(f"  {index}. {label}")
    try:
        choice = _read_input(prompt, "Select an option (Enter to cancel): ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not choice:
        return None
    if choice.isdigit() and 1 <= int(choice) <= len(values):
        return values[int(choice) - 1][0]
    return next((value for value, label in values if choice.lower() == label.lower()), None)


def _confirm_saved_all_mode(
    config: AppConfig,
    prompt: InteractivePrompt | None = None,
    theme: TerminalTheme | None = None,
) -> None:
    if config.permissions.mode != "all":
        return
    theme = theme or TerminalTheme(config)
    print(
        theme.paint(
            "All permission mode was saved from a previous session. "
            "It can approve workspace commands and file changes without asking.",
            "warning",
        )
    )
    try:
        enabled = _read_input(
            prompt,
            "Restore All mode for this session? [y/N] ",
            role="approval",
        ).strip().lower() == "y"
    except (EOFError, KeyboardInterrupt):
        enabled = False
    if not enabled:
        config.permissions.mode = "manual"
        print(theme.paint("Using Manual mode for this session.", "muted"))


def _set_permission_mode(
    config: AppConfig,
    mode: str,
    prompt: InteractivePrompt | None = None,
    theme: TerminalTheme | None = None,
) -> bool:
    theme = theme or TerminalTheme(config)
    if mode == "all":
        print(
            theme.paint(
                "Warning: All mode approves recognized workspace operations. "
                "Terminal execution is not sandboxed; project code can access resources available to your account.",
                "warning",
            )
        )
        try:
            if _read_input(prompt, "Enable All mode? [y/N] ", role="approval").strip().lower() != "y":
                print("Permission mode unchanged.")
                return False
        except (EOFError, KeyboardInterrupt):
            print("\nPermission mode unchanged.")
            return False
    try:
        save_permission_mode(config, mode)
    except (OSError, ValueError) as exc:
        print(theme.paint(f"Could not save permission mode: {type(exc).__name__}: {exc}", "error"))
        return False
    print(theme.paint(f"Permission mode set to {mode.title()}.", "success"))
    return True


def _permission_command(
    config: AppConfig,
    raw: str,
    prompt: InteractivePrompt | None = None,
    theme: TerminalTheme | None = None,
) -> None:
    theme = theme or TerminalTheme(config)
    pieces = raw.split()
    if not pieces or pieces[0] not in {"/permission", "/permissions"}:
        return
    if len(pieces) > 2:
        print(theme.paint("Usage: /permission [manual|auto|all]", "warning"))
        return
    if len(pieces) == 2:
        mode = pieces[1].lower()
        if mode not in {"manual", "auto", "all"}:
            print(theme.paint("Choose manual, auto, or all.", "warning"))
            return
        _set_permission_mode(config, mode, prompt, theme)
        return

    options = [
        ("manual", "Manual   Ask before executing actions"),
        ("auto", "Auto     Approve low-risk actions"),
        ("all", "All      Approve ordinary workspace actions"),
    ]
    current = config.permissions.mode.title()
    selected = _select_menu(
        "Permission mode",
        f"Current mode: {current}",
        options,
        prompt,
    )
    if selected:
        _set_permission_mode(config, selected, prompt, theme)


def _save_setting(
    config: AppConfig,
    updates: dict[str, dict[str, object]],
    theme: TerminalTheme,
) -> bool:
    try:
        save_settings(config, updates)
    except (OSError, ValueError) as exc:
        print(theme.paint(f"Could not save settings: {type(exc).__name__}: {exc}", "error"))
        return False
    return True


def _input_dialog(
    title: str,
    text: str,
    default: str,
    prompt: InteractivePrompt | None,
) -> str | None:
    if prompt is not None and prompt.interactive:
        return input_dialog(
            title=title,
            text=text,
            default=default,
            style=prompt.theme.prompt_style,
        ).run()
    try:
        value = _read_input(prompt, f"{text} [{default}] ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    return value or default


def _settings_menu(
    assistant: OfflineAssistant,
    prompt: InteractivePrompt | None,
    theme: TerminalTheme,
) -> None:
    config = assistant.config
    while True:
        settings_items = [
            ("model", "Model"),
            ("ollama_url", "Ollama URL"),
            ("stream", f"Streaming ({'on' if config.assistant.stream else 'off'})"),
            ("animations", f"Animations ({'on' if config.ui.animations else 'off'})"),
            ("theme", f"Theme ({config.ui.theme})"),
            ("verbosity", f"Verbosity ({config.ui.verbosity})"),
            ("ollama_timeout", f"Ollama timeout ({config.ollama.api_timeout_seconds}s)"),
            ("terminal_timeout", f"Terminal timeout ({config.permissions.terminal_timeout_seconds}s)"),
            ("permission", f"Permission mode ({config.permissions.mode.title()})"),
            ("back", "Back"),
        ]
        selected = _select_menu(
            "DexCode settings",
            "Choose a setting to change:",
            settings_items,
            prompt,
        )
        if selected is None or selected == "back":
            return

        if selected == "permission":
            _permission_command(config, "/permission", prompt, theme)
        elif selected == "model":
            names = [model.name for model in assistant.installed_models]
            if not names:
                print(theme.paint("No cached models are available; no Ollama request was made.", "warning"))
                continue
            model = _select_menu(
                "Active model",
                f"Current model: {_configured_model(config) or 'automatic'}",
                [(name, name) for name in names],
                prompt,
            )
            if model:
                _save_setting(
                    config,
                    {"model_selection": {"mode": "fixed", "active_model": model}},
                    theme,
                )
        elif selected == "ollama_url":
            value = _input_dialog(
                "Ollama URL",
                "Base URL (http://localhost:11434):",
                config.ollama.base_url,
                prompt,
            )
            parsed = urlsplit(value or "")
            if not value:
                continue
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                print(theme.paint("Enter a valid http:// or https:// URL.", "warning"))
                continue
            if _save_setting(config, {"ollama": {"base_url": value.rstrip("/")}}, theme):
                assistant.client = OllamaClient(
                    config.ollama.base_url,
                    timeout_seconds=config.ollama.api_timeout_seconds,
                )
                assistant.installed_models.clear()
        elif selected in {"stream", "animations"}:
            section, key = ("assistant", "stream") if selected == "stream" else ("ui", "animations")
            new_value = _select_menu(
                "Streaming" if selected == "stream" else "Animations",
                "Choose whether this feature is enabled:",
                [("true", "On"), ("false", "Off")],
                prompt,
            )
            if new_value is not None:
                _save_setting(config, {section: {key: new_value == "true"}}, theme)
        elif selected == "theme":
            value = _select_menu(
                "Theme",
                "Choose a terminal theme:",
                [("blue", "Blue (default)"), ("plain", "Plain text")],
                prompt,
            )
            if value and _save_setting(config, {"ui": {"theme": value}}, theme) and prompt:
                prompt.set_theme(TerminalTheme(config))
                theme = prompt.theme
        elif selected == "verbosity":
            value = _select_menu(
                "Verbosity",
                "Choose how much status and tool detail to show:",
                [("quiet", "Quiet"), ("normal", "Normal"), ("verbose", "Verbose")],
                prompt,
            )
            if value:
                _save_setting(config, {"ui": {"verbosity": value}}, theme)
        elif selected in {"ollama_timeout", "terminal_timeout"}:
            is_ollama = selected == "ollama_timeout"
            section, key = ("ollama", "api_timeout_seconds") if is_ollama else (
                "permissions",
                "terminal_timeout_seconds",
            )
            current = getattr(getattr(config, section), key)
            value = _input_dialog(
                "Timeout",
                "Timeout in seconds (1-3600):",
                str(current),
                prompt,
            )
            if value is None:
                continue
            try:
                seconds = int(value)
            except ValueError:
                print(theme.paint("Timeout must be a whole number.", "warning"))
                continue
            if not 1 <= seconds <= 3600:
                print(theme.paint("Timeout must be between 1 and 3600 seconds.", "warning"))
                continue
            _save_setting(config, {section: {key: seconds}}, theme)


def _handle_question(
    assistant: OfflineAssistant,
    question: str,
    prompt: InteractivePrompt | None = None,
) -> bool:
    theme = TerminalTheme(assistant.config)
    spinner = Spinner(theme, assistant.config.ui.animations)
    started_stream = False
    header_printed = False
    display_model = "model"

    def on_status(status: str) -> None:
        spinner.update(status)
        if not started_stream:
            spinner.start()

    def on_model(model_name: str) -> None:
        nonlocal display_model
        display_model = model_name

    def on_token(token: str) -> None:
        nonlocal started_stream, header_printed
        if not started_stream:
            started_stream = True
            spinner.stop()
            print()
        if not header_printed and assistant.config.ui.verbosity != "quiet":
            print(theme.paint(f"[{display_model}]", "muted"))
            header_printed = True
        print(token, end="", flush=True)

    def permission_prompt(message: str) -> bool:
        spinner.stop()
        print()
        try:
            answer = _read_input(prompt, message, role="approval").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print(theme.paint("\nPermission denied.", "warning"))
            return False
        allowed = answer == "y"
        message = "Allowed once.\n" if allowed else "Permission denied.\n"
        print(theme.paint(message, "success" if allowed else "warning"))
        return allowed

    def on_command_output(_stream: str, text: str) -> None:
        spinner.stop()
        print(text, end="", flush=True)

    assistant.tools.permission_handler = permission_prompt
    assistant.tools.status_handler = on_status
    assistant.tools.output_handler = on_command_output

    try:
        result = assistant.ask(
            question,
            on_status=on_status,
            on_token=on_token if assistant.config.assistant.stream else None,
            on_model=on_model,
        )
    except KeyboardInterrupt:
        spinner.stop()
        print(theme.paint("\nRequest cancelled.", "warning"))
        return False
    except Exception as exc:
        spinner.stop()
        print(theme.paint(f"\nDexCode error: {type(exc).__name__}: {exc}", "error"))
        return False

    spinner.stop()
    if not started_stream:
        if assistant.config.ui.verbosity != "quiet":
            print(theme.paint(f"[{result['model']}]", "muted"))
        print(result["answer"], end="")
    print("\n")

    for warning in result.get("warnings", []):
        print(theme.paint(f"Warning: {warning}", "warning"))

    for tool_result in result.get("tool_results", []):
        if assistant.config.ui.verbosity == "verbose":
            role = "success" if tool_result["ok"] else "warning"
            print(theme.paint(f"{tool_result['name']}: {tool_result['content']}", role))
        elif tool_result["name"] in {"write_file", "replace_in_file"}:
            prefix = "File update" if tool_result["ok"] else "File update warning"
            role = "success" if tool_result["ok"] else "warning"
            print(theme.paint(f"{prefix}: {tool_result['content']}", role))

    if result.get("notes") and assistant.config.ui.verbosity == "verbose":
        print(theme.paint(f"Planner note: {result['notes']}", "muted"))
    if result.get("warnings") or result.get("tool_results") or result.get("notes"):
        print()
    return True


def _model_command(assistant: OfflineAssistant, argument: str, theme: TerminalTheme) -> None:
    current = _configured_model(assistant.config) or "automatic"
    models = [model.name for model in assistant.installed_models]
    if not argument:
        print(f"Current model: {current}")
        print(assistant.available_models_text())
        return
    if models and argument not in models:
        print(theme.paint(f"Model '{argument}' is not in the cached Ollama model list.", "warning"))
        return
    if not _save_setting(
        assistant.config,
        {"model_selection": {"mode": "fixed", "active_model": argument}},
        theme,
    ):
        return
    print(theme.paint(f"Active model set to {argument}.", "success"))


def _doctor_command(
    assistant: OfflineAssistant,
    prompt: InteractivePrompt,
    theme: TerminalTheme,
) -> None:
    config = assistant.config
    try:
        models = assistant.refresh_models()
    except Exception as exc:
        models = []
        if isinstance(exc, (OSError, subprocess.SubprocessError, RuntimeError, ValueError, TypeError, KeyError)):
            ollama_status = _ollama_error_message(config, exc)
        else:
            ollama_status = f"{type(exc).__name__}: {exc}"
    else:
        ollama_status = (
            f"Connected ({len(models)} installed model(s))"
            if models
            else "Connected; no models installed"
        )

    model_name = _configured_model(config) or "automatic"
    if models:
        try:
            model_name = choose_model("", config, models).model_name
        except RuntimeError:
            model_name = f"{model_name} (unavailable)"

    terminal_type = (
        "Windows Terminal"
        if os.environ.get("WT_SESSION")
        else "VS Code integrated terminal"
        if os.environ.get("VSCODE_PID")
        else os.environ.get("TERM", "not reported")
    )
    input_available = prompt.session is not None
    output_available = prompt.session is not None
    cpr_status = (
        "yes"
        if prompt.cpr_supported is True
        else "no"
        if prompt.cpr_supported is False
        else "unavailable"
    )
    details = (
        ("Operating system", platform.platform()),
        ("Python", platform.python_version()),
        ("DexCode version", __version__),
        ("Frozen executable", str(bool(getattr(sys, "frozen", False))).lower()),
        ("Terminal", terminal_type),
        ("Interactive input", "available" if input_available else "unavailable"),
        ("Interactive output", "available" if output_available else "unavailable"),
        ("Color support", "yes" if theme.enabled and output_available else "no"),
        ("CPR support", cpr_status),
        ("prompt_toolkit", prompt_toolkit_version),
        ("Ollama", ollama_status),
        ("Selected model", model_name),
        ("Active workspace", str(config.workspace_root)),
        ("Configuration directory", str(config.config_root)),
    )
    print(theme.paint("DexCode diagnostics", "heading"))
    for label, value in details:
        print(f"{label}: {value}")
    if prompt.fallback_reason:
        print(theme.paint(f"Interactive fallback: {prompt.fallback_reason}", "warning"))


def _dispatch_slash_command(
    assistant: OfflineAssistant,
    raw: str,
    prompt: InteractivePrompt,
    theme: TerminalTheme,
) -> tuple[OfflineAssistant, bool]:
    name, _, argument = raw.partition(" ")
    spec: SlashCommand | None = SLASH_COMMANDS.get(name)
    if spec is None:
        print(theme.paint(f"Unknown command: {name}. Type /help to see available commands.", "warning"))
        return assistant, False

    if spec.handler == "help":
        _print_help()
    elif spec.handler == "settings":
        _settings_menu(assistant, prompt, theme)
    elif spec.handler == "permission":
        _permission_command(assistant.config, raw, prompt, theme)
    elif spec.handler == "model":
        _model_command(assistant, argument.strip(), theme)
    elif spec.handler == "models":
        print(assistant.available_models_text())
    elif spec.handler == "doctor":
        _doctor_command(assistant, prompt, theme)
    elif spec.handler == "workspace":
        print(f"Workspace: {assistant.config.workspace_root}")
    elif spec.handler == "tools":
        for schema in assistant.tools.schemas():
            print(f"{schema['name']}: {schema['description']}")
    elif spec.handler == "status":
        config = assistant.config
        print(f"Workspace: {config.workspace_root}")
        print(f"Model: {_configured_model(config) or 'automatic'}")
        print(f"Ollama URL: {config.ollama.base_url}")
        print(f"Permission mode: {config.permissions.mode.title()}")
        print(f"Theme: {config.ui.theme}  |  Animations: {'on' if config.ui.animations else 'off'}")
    elif spec.handler == "commands":
        commands = assistant.tools.recent_commands()
        if not commands:
            print("No terminal commands have been executed in this session.")
        for item in commands:
            role = "success" if item["status"] == "completed" and item["exit_code"] == 0 else "warning"
            line = f"[{item['status']}, exit {item['exit_code']}] {item['command']} ({item['shell']})"
            print(theme.paint(line, role))
    elif spec.handler == "reload":
        config = load_config(_config_root(), assistant.config.workspace_root)
        _confirm_saved_all_mode(config, prompt, theme)
        assistant = OfflineAssistant(config)
        print(theme.paint("Configuration reloaded. Model connection will be checked on the next request.", "success"))
    elif spec.handler == "exit":
        return assistant, True
    return assistant, False


def repl() -> int:
    workspace_root = _workspace_root()
    config = load_config(_config_root(), workspace_root)
    theme = TerminalTheme(config)
    assistant = OfflineAssistant(config)
    prompt = InteractivePrompt(
        theme,
        lambda: (model.name for model in assistant.installed_models),
    )
    if prompt.fallback_reason:
        print(theme.paint("Interactive terminal features are unavailable.", "warning"))
        print("Starting in compatibility mode.")
        print(theme.paint(f"Reason: {prompt.fallback_reason}", "muted"))
    _confirm_saved_all_mode(config, prompt, theme)
    _print_startup(config, assistant)
    print(theme.paint(f"{config.assistant.name} is ready. Type /help for commands.", "muted"))

    while True:
        try:
            raw = prompt.read("dexcode > ", multiline=True).strip()
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print(theme.paint("\nInput cancelled.", "warning"))
            continue
        if not raw:
            continue

        try:
            if raw.startswith("/"):
                assistant, should_exit = _dispatch_slash_command(assistant, raw, prompt, theme)
                if should_exit:
                    return 0
                theme = TerminalTheme(assistant.config)
                prompt.set_theme(theme)
                continue
            if raw in {"exit", "quit"}:
                return 0
            if raw == "help":
                _print_help()
                continue
            if raw == "show models":
                print(assistant.available_models_text())
                continue
            if raw == "show config":
                print(config_as_json(assistant.config))
                continue
            if raw == "reload config":
                assistant, _ = _dispatch_slash_command(assistant, "/reload", prompt, theme)
                theme = TerminalTheme(assistant.config)
                prompt.set_theme(theme)
                continue
            if raw.startswith("ask "):
                raw = raw[4:].strip()
            _handle_question(assistant, raw, prompt)
        except KeyboardInterrupt:
            print(theme.paint("\nCommand cancelled.", "warning"))
        except Exception as exc:
            print(theme.paint(f"Unexpected error: {type(exc).__name__}: {exc}", "error"))


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.doctor:
            config = load_config(_config_root(), _workspace_root())
            theme = TerminalTheme(config)
            assistant = OfflineAssistant(config)
            prompt = InteractivePrompt(
                theme,
                lambda: (model.name for model in assistant.installed_models),
            )
            _doctor_command(assistant, prompt, theme)
            return 0
        if args.check or args.ask:
            config = load_config(_config_root(), _workspace_root())
            theme = TerminalTheme(config)
            prompt = InteractivePrompt(theme, lambda: ())
            _confirm_saved_all_mode(config, prompt, theme)
            assistant = OfflineAssistant(config)
            ready = _print_startup(
                config,
                assistant,
                show_banner=os.environ.get("DEXCODE_NO_BANNER") != "1",
            )
            if args.check or not ready:
                return 0 if args.check and ready else 1
            return 0 if _handle_question(assistant, args.ask, prompt) else 1

        return repl()
    except KeyboardInterrupt:
        print("\nDexCode startup interrupted.", file=sys.stderr)
        wait_for_double_click_exit()
        return 130
    except EOFError:
        print("\nDexCode input ended before startup completed.", file=sys.stderr)
        wait_for_double_click_exit()
        return 1
    except Exception as exc:
        print(
            "DexCode startup error\n"
            f"Reason: {type(exc).__name__}: {exc}\n"
            "Use `dexcode --doctor` to inspect the runtime, or add `--debug` for a traceback.",
            file=sys.stderr,
        )
        if args.debug:
            traceback.print_exc()
        wait_for_double_click_exit()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
