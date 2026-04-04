from __future__ import annotations

import argparse
import itertools
import threading
import time
import sys
from pathlib import Path

from .assistant import OfflineAssistant
from .config import config_as_json, load_config


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Offline Ollama assistant")
    parser.add_argument("--ask", help="Ask a single question and exit.")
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


def _handle_question(assistant: OfflineAssistant, question: str) -> None:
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

    result = assistant.ask(question, on_status=on_status, on_token=on_token, on_model=on_model)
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


def repl() -> int:
    config = load_config(_project_root())
    assistant = OfflineAssistant(config)

    try:
        assistant.refresh_models()
    except Exception as exc:
        print(f"Model discovery warning: {exc}")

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
            config = load_config(_project_root())
            assistant = OfflineAssistant(config)
            try:
                assistant.refresh_models()
            except Exception as exc:
                print(f"Model discovery warning: {exc}")
            print("Configuration reloaded.")
            continue
        if raw.startswith("ask "):
            _handle_question(assistant, raw[4:].strip())
            continue

        _handle_question(assistant, raw)


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.ask:
        config = load_config(_project_root())
        assistant = OfflineAssistant(config)
        try:
            assistant.refresh_models()
        except Exception as exc:
            print(f"Model discovery warning: {exc}", file=sys.stderr)
        _handle_question(assistant, args.ask)
        return 0

    return repl()


if __name__ == "__main__":
    raise SystemExit(main())
