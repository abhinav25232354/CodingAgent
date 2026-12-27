from __future__ import annotations

import argparse
import itertools
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import URLError

from . import __version__
from .assistant import OfflineAssistant
from .config import config_as_json, load_config
from .models import AppConfig
from .routing import choose_model


def _config_root() -> Path:
    configured_root = os.environ.get("DEXCODE_CONFIG_DIR")
    if configured_root:
        return Path(configured_root).expanduser().resolve()
    source_root = Path(__file__).resolve().parents[2]
    source_settings = source_root / "settings"
    if source_settings.is_dir():
        return source_settings
    return Path(__file__).resolve().parent / "resources"


def _workspace_root() -> Path:
    return Path.cwd().resolve()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="DexCode offline Ollama coding assistant")
    parser.add_argument("--ask", help="Ask a single question and exit.")
    parser.add_argument("--check", action="store_true", help="Check Ollama and the configured model, then exit.")
    parser.add_argument("--version", action="version", version=f"DexCode {__version__}")
    return parser


def _print_help() -> None:
    print("Commands:")
    print("  ask <question>      Ask the assistant a question")
    print("  show models         Show discovered models")
    print("  show config         Print active config")
    print("  reload config       Reload JSON config from disk")
    print("  help                Show this help")
    print("  exit                Quit")


class Spinner:
    def __init__(self) -> None:
        self._frames = itertools.cycle(["|", "/", "-", "\\"])
        self._status = "Thinking"
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def update(self, status: str) -> None:
        self._status = status

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            frame = next(self._frames)
            print(f"\r{frame} {self._status}...", end="", flush=True)
            time.sleep(0.1)
        print("\r" + " " * 80 + "\r", end="", flush=True)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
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


def _print_startup(config: AppConfig, assistant: OfflineAssistant) -> bool:
    mode = config.model_selection.mode.lower()
    configured_model = _configured_model(config)
    model_label = configured_model or f"automatic ({mode} routing)"

    print("=" * 48)
    print(f"DexCode {__version__}")
    print(f"Workspace: {config.workspace_root}")
    print(f"Model: {model_label}")

    try:
        models = assistant.refresh_models()
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        print("Ollama: unavailable")
        print(_ollama_error_message(config, exc))
        return False

    if not models:
        print("Ollama: connected, but no models are installed.")
        print(_ollama_error_message(config, RuntimeError("No installed Ollama models were discovered.")))
        return False

    installed_names = {model.name for model in models}
    if configured_model and configured_model not in installed_names:
        print(f"Ollama: connected; configured model '{configured_model}' is unavailable.")
        print(f"Download it manually with `ollama pull {configured_model}`; DexCode will not download models.")
        return False

    try:
        selected = choose_model("", config, models)
    except RuntimeError as exc:
        print("Ollama: connected, but no usable model is configured.")
        print(_ollama_error_message(config, exc))
        return False

    print(f"Selected model: {selected.model_name}")
    print(f"Ollama: connected ({len(models)} model(s) available)")
    print("=" * 48)
    return True


def _handle_question(assistant: OfflineAssistant, question: str) -> bool:
    spinner = Spinner()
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
        if not header_printed:
            print(_dim(f"[{display_model}]"))
            header_printed = True
        print(token, end="", flush=True)

    try:
        result = assistant.ask(question, on_status=on_status, on_token=on_token, on_model=on_model)
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        spinner.stop()
        print()
        print(f"DexCode: {_ollama_error_message(assistant.config, exc)}")
        return False

    if not started_stream:
        spinner.stop()
        print()

    if not header_printed:
        print(_dim(f"[{result['model']}]"))
    if not started_stream:
        print(result["answer"], end="")
    print("\n")

    for warning in result.get("warnings", []):
        print(f"Warning: {warning}")

    for tool_result in result.get("tool_results", []):
        if tool_result["name"] not in {"write_file", "replace_in_file"}:
            continue
        prefix = "File update" if tool_result["ok"] else "File update warning"
        print(f"{prefix}: {tool_result['content']}")

    if result.get("notes"):
        print(_dim(f"Planner note: {result['notes']}"))

    if result.get("warnings") or result.get("tool_results") or result.get("notes"):
        print()
    return True


def repl() -> int:
    workspace_root = _workspace_root()
    config = load_config(_config_root(), workspace_root)
    assistant = OfflineAssistant(config)
    _print_startup(config, assistant)

    print(f"{config.assistant.name} is ready. Type 'help' for commands.")

    while True:
        try:
            raw = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if not raw:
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
            print(config_as_json(config))
            continue
        if raw == "reload config":
            config = load_config(_config_root(), workspace_root)
            assistant = OfflineAssistant(config)
            _print_startup(config, assistant)
            print("Configuration reloaded.")
            continue
        if raw.startswith("ask "):
            _handle_question(assistant, raw[4:].strip())
            continue

        _handle_question(assistant, raw)


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.check or args.ask:
            config = load_config(_config_root(), _workspace_root())
            assistant = OfflineAssistant(config)
            ready = _print_startup(config, assistant)
            if args.check or not ready:
                return 0 if args.check and ready else 1
            return 0 if _handle_question(assistant, args.ask) else 1

        return repl()
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        print(f"DexCode error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
