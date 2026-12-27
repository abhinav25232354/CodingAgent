from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from prompt_toolkit.input import DummyInput, create_pipe_input
from prompt_toolkit.output import DummyOutput

from offline_assistant.cli import (
    _config_root,
    _dispatch_slash_command,
    _doctor_command,
    main as cli_main,
)
from offline_assistant.config import load_config
from offline_assistant.terminal_ui import (
    InteractivePrompt,
    SlashCommandCompleter,
    TerminalTheme,
    print_startup_banner,
)


RESOURCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "offline_assistant"
    / "resources"
)


class TerminalUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        shutil.copy(RESOURCE_DIR / "settings.json", self.root / "settings.json")
        shutil.copy(
            RESOURCE_DIR / "system_prompts.json",
            self.root / "system_prompts.json",
        )
        self.config = load_config(self.root, self.root / "workspace")

    def _read_prompt(self, keys: str, *, multiline: bool = False) -> str:
        with create_pipe_input() as pipe:
            prompt = InteractivePrompt(
                TerminalTheme(self.config),
                lambda: ("qwen3.5:9b",),
                input=pipe,
                output=DummyOutput(),
                interactive=True,
            )
            pipe.send_text(keys)
            return prompt.read("dexcode > ", multiline=multiline)

    def test_completions_filter_commands_and_permission_arguments(self) -> None:
        completer = SlashCommandCompleter(lambda: ("qwen3.5:9b",))

        commands = list(
            completer.get_completions(
                Document("/per"),
                CompleteEvent(completion_requested=True),
            )
        )
        self.assertEqual(
            [completion.text for completion in commands],
            ["/permission", "/permissions"],
        )

        arguments = list(
            completer.get_completions(
                Document("/permission a"),
                CompleteEvent(completion_requested=True),
            )
        )
        self.assertEqual(
            [completion.text for completion in arguments],
            ["auto", "all"],
        )

    def test_tab_and_arrow_keys_complete_commands_and_arguments(self) -> None:
        self.assertEqual(self._read_prompt("/per\t\r"), "/permission")
        self.assertEqual(self._read_prompt("/per\x1b[B\x1b[B\r"), "/permissions")
        self.assertEqual(self._read_prompt("/permission a\t\r"), "/permission auto")

    def test_escape_dismisses_suggestions_without_changing_input(self) -> None:
        self.assertEqual(self._read_prompt("/per\x1b\r"), "/per")

    def test_multiline_and_chat_slashes_are_preserved(self) -> None:
        self.assertEqual(
            self._read_prompt("first line\rsecond line\x1b\r", multiline=True),
            "first line\nsecond line",
        )
        self.assertEqual(
            self._read_prompt("Explain /permission in a sentence\x1b\r", multiline=True),
            "Explain /permission in a sentence",
        )

    def test_single_line_approval_input_and_prompt_history(self) -> None:
        self.assertEqual(self._read_prompt("Allow? y\r"), "Allow? y")

        with create_pipe_input() as pipe:
            prompt = InteractivePrompt(
                TerminalTheme(self.config),
                lambda: (),
                input=pipe,
                output=DummyOutput(),
                interactive=True,
            )

            def send_input() -> None:
                pipe.send_text("remember this\r")
                time.sleep(0.1)
                pipe.send_text("\x1b[A\r")

            sender = threading.Thread(target=send_input, daemon=True)
            sender.start()
            self.assertEqual(prompt.read("dexcode > "), "remember this")
            self.assertEqual(prompt.read("dexcode > "), "remember this")
            sender.join(timeout=1)

    def test_control_c_cancels_and_control_d_exits_empty_prompt(self) -> None:
        with create_pipe_input() as pipe:
            prompt = InteractivePrompt(
                TerminalTheme(self.config),
                lambda: (),
                input=pipe,
                output=DummyOutput(),
                interactive=True,
            )
            pipe.send_text("\x03")
            with self.assertRaises(KeyboardInterrupt):
                prompt.read("dexcode > ")

        with create_pipe_input() as pipe:
            prompt = InteractivePrompt(
                TerminalTheme(self.config),
                lambda: (),
                input=pipe,
                output=DummyOutput(),
                interactive=True,
            )
            pipe.send_text("\x04")
            with self.assertRaises(EOFError):
                prompt.read("dexcode > ")

    def test_default_prompt_uses_prompt_toolkit_io_objects(self) -> None:
        class TtyStream(io.StringIO):
            def isatty(self) -> bool:
                return True

        with create_pipe_input() as pipe:
            toolkit_output = DummyOutput()
            with (
                patch("offline_assistant.terminal_ui.sys.stdin", TtyStream()),
                patch("offline_assistant.terminal_ui.sys.stdout", TtyStream()),
                patch(
                    "offline_assistant.terminal_ui.create_input",
                    return_value=pipe,
                ) as input_factory,
                patch(
                    "offline_assistant.terminal_ui.create_output",
                    return_value=toolkit_output,
                ) as output_factory,
            ):
                prompt = InteractivePrompt(
                    TerminalTheme(self.config),
                    lambda: (),
                )
                input_factory.assert_called_once_with()
                output_factory.assert_called_once_with()
                self.assertIsNotNone(prompt.session)
                self.assertIs(prompt.session.app.input, pipe)
                self.assertIs(prompt.session.app.output, toolkit_output)
                self.assertTrue(hasattr(prompt.session.app.output, "responds_to_cpr"))
                pipe.send_text("hello\r")
                self.assertEqual(prompt.read("dexcode > "), "hello")

    def test_missing_console_output_falls_back_to_compatibility_mode(self) -> None:
        class TtyStream(io.StringIO):
            def isatty(self) -> bool:
                return True

        with (
            patch("offline_assistant.terminal_ui.sys.stdin", TtyStream()),
            patch("offline_assistant.terminal_ui.sys.stdout", TtyStream()),
            patch(
                "offline_assistant.terminal_ui.create_input",
                return_value=DummyInput(),
            ),
            patch(
                "offline_assistant.terminal_ui.create_output",
                side_effect=OSError("No console output"),
            ),
        ):
            prompt = InteractivePrompt(TerminalTheme(self.config), lambda: ())
        self.assertFalse(prompt.interactive)
        self.assertIsNone(prompt.session)
        self.assertIn("No console output", prompt.fallback_reason or "")

    def test_banner_compacts_for_narrow_terminals(self) -> None:
        for width in (40, 120):
            output = io.StringIO()
            with redirect_stdout(output):
                print_startup_banner(
                    self.config,
                    "qwen3.5:9b",
                    "connected",
                    TerminalTheme(self.config),
                    width=width,
                )
            text = output.getvalue()
            self.assertIn("Developed by Abhinav", text)
            self.assertIn("Permission mode: Manual", text)
            self.assertLessEqual(max(map(len, text.splitlines())), width)
            if width < 62:
                self.assertIn("DEXCODE", text)
                self.assertNotIn("██████", text)

    def test_banner_uses_ascii_when_terminal_encoding_cannot_render_art(self) -> None:
        class LegacyEncodingOutput(io.StringIO):
            @property
            def encoding(self) -> str:
                return "cp1252"

        output = LegacyEncodingOutput()
        with redirect_stdout(output):
            print_startup_banner(
                self.config,
                "qwen3.5:9b",
                "connected",
                TerminalTheme(self.config),
                width=120,
            )
        text = output.getvalue()
        self.assertIn("DEXCODE", text)
        self.assertNotIn("██████", text)
        text.encode("cp1252")

    def test_no_color_disables_terminal_ansi(self) -> None:
        with (
            patch.dict(os.environ, {"NO_COLOR": "1", "TERM": "xterm"}),
            patch("offline_assistant.terminal_ui.sys.stdout") as terminal_stdout,
        ):
            terminal_stdout.isatty.return_value = True
            terminal_stdout.encoding = "utf-8"
            theme = TerminalTheme(self.config)
        self.assertFalse(theme.enabled)
        self.assertEqual(theme.paint("heading", "heading"), "heading")

    def test_default_user_settings_live_outside_the_workspace(self) -> None:
        user_config = self.root / "appdata"
        with patch.dict(
            os.environ,
            {"APPDATA": str(user_config), "DEXCODE_CONFIG_DIR": ""},
        ):
            config_root = _config_root()
        self.assertEqual(config_root, user_config / "DexCode")
        self.assertNotEqual(config_root, self.config.workspace_root)

    def test_local_settings_and_permission_commands_do_not_call_ollama(self) -> None:
        assistant = SimpleNamespace(
            config=self.config,
            installed_models=[],
            tools=SimpleNamespace(schemas=Mock(return_value=[])),
            ask=Mock(),
            client=Mock(),
        )
        prompt = InteractivePrompt(
            TerminalTheme(self.config),
            lambda: (),
            interactive=False,
        )

        with patch("offline_assistant.cli._select_menu", return_value="back"):
            assistant, should_exit = _dispatch_slash_command(
                assistant,
                "/settings",
                prompt,
                TerminalTheme(self.config),
            )
        self.assertFalse(should_exit)

        with redirect_stdout(io.StringIO()):
            assistant, should_exit = _dispatch_slash_command(
                assistant,
                "/permission auto",
                prompt,
                TerminalTheme(self.config),
            )
        self.assertFalse(should_exit)
        self.assertEqual(self.config.permissions.mode, "auto")
        saved_settings = json.loads(
            (self.root / "settings.json").read_text(encoding="utf-8")
        )
        self.assertEqual(saved_settings["permissions"]["mode"], "auto")
        assistant.ask.assert_not_called()
        assistant.client.assert_not_called()

    def test_doctor_reports_ollama_unavailable_without_crashing(self) -> None:
        assistant = SimpleNamespace(
            config=self.config,
            refresh_models=Mock(side_effect=ConnectionError("offline")),
        )
        prompt = InteractivePrompt(
            TerminalTheme(self.config),
            lambda: (),
            interactive=False,
        )
        output = io.StringIO()
        with redirect_stdout(output):
            _doctor_command(assistant, prompt, TerminalTheme(self.config))
        self.assertIn("DexCode diagnostics", output.getvalue())
        self.assertIn("Ollama:", output.getvalue())
        self.assertIn("Selected model:", output.getvalue())

    def test_doctor_cli_is_offline_safe(self) -> None:
        assistant = SimpleNamespace(
            config=self.config,
            installed_models=[],
            refresh_models=Mock(side_effect=ConnectionError("offline")),
        )
        output = io.StringIO()
        with (
            patch("offline_assistant.cli.sys.argv", ["dexcode", "--doctor"]),
            patch("offline_assistant.cli._config_root", return_value=self.root),
            patch("offline_assistant.cli.load_config", return_value=self.config),
            patch("offline_assistant.cli.OfflineAssistant", return_value=assistant),
            redirect_stdout(output),
        ):
            self.assertEqual(cli_main(), 0)
        self.assertIn("DexCode diagnostics", output.getvalue())
        self.assertIn("Ollama:", output.getvalue())
        assistant.refresh_models.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
