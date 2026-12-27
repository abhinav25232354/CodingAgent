from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from offline_assistant.assistant import OfflineAssistant
from offline_assistant.cli import _confirm_saved_all_mode, _permission_command
from offline_assistant.config import load_config, save_permission_mode
from offline_assistant.models import ToolCall, ToolResult
from offline_assistant.permissions import (
    CommandRisk,
    classify_command,
    command_stays_in_workspace,
    needs_confirmation,
)
from offline_assistant.tools.registry import ToolRegistry
from offline_assistant.tools.terminal import TerminalExecutionTool, detect_shell


RESOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "offline_assistant" / "resources"


class PermissionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.workspace = Path(self.temp_dir.name).resolve()

    def test_command_risk_accounts_for_effects_and_shell_syntax(self) -> None:
        self.assertEqual(classify_command('Get-Content -LiteralPath "file with spaces.txt"'), CommandRisk.READ_ONLY)
        self.assertEqual(classify_command("Remove-Item -LiteralPath test.cpp"), CommandRisk.DESTRUCTIVE)
        self.assertEqual(classify_command("python -m pip install package"), CommandRisk.SYSTEM_LEVEL)
        self.assertEqual(classify_command("Get-Content file.txt; Remove-Item file.txt"), CommandRisk.UNKNOWN)
        self.assertEqual(classify_command("Get-Content $env:USERPROFILE\\secret.txt"), CommandRisk.UNKNOWN)

    def test_confirmation_rules_cover_each_mode(self) -> None:
        self.assertTrue(needs_confirmation("manual", CommandRisk.READ_ONLY, True))
        self.assertFalse(needs_confirmation("auto", CommandRisk.READ_ONLY, True))
        self.assertTrue(needs_confirmation("auto", CommandRisk.READ_ONLY, False))
        self.assertTrue(needs_confirmation("auto", CommandRisk.WORKSPACE_MODIFICATION, True))
        self.assertFalse(needs_confirmation("all", CommandRisk.DESTRUCTIVE, True))
        self.assertTrue(needs_confirmation("all", CommandRisk.UNKNOWN, True))
        self.assertTrue(needs_confirmation("all", CommandRisk.READ_ONLY, False))

    def test_workspace_scope_checks_relative_and_absolute_paths(self) -> None:
        self.assertTrue(command_stays_in_workspace("Get-Content src/main.cpp", self.workspace))
        self.assertTrue(
            command_stays_in_workspace(
                'Get-Content -LiteralPath "file with spaces.txt"',
                self.workspace,
            )
        )
        self.assertFalse(command_stays_in_workspace("Get-Content ../outside.cpp", self.workspace))
        self.assertFalse(
            command_stays_in_workspace("pytest --rootdir=../outside", self.workspace)
        )
        self.assertFalse(
            command_stays_in_workspace(
                f'Get-Content "{self.workspace.parent / "outside file.txt"}"',
                self.workspace,
            )
        )
        if os.name == "nt":
            self.assertTrue(command_stays_in_workspace("cl /EHsc main.cpp /Foapp.obj", self.workspace))
            self.assertFalse(command_stays_in_workspace("cl main.cpp /FoC:\\outside\\app.obj", self.workspace))

    def test_file_modifications_are_gated_in_manual_and_auto_modes(self) -> None:
        config = load_config(RESOURCE_DIR, self.workspace)
        registry = ToolRegistry(config)
        registry.permission_handler = Mock(return_value=False)
        call = ToolCall("write_file", {"path": "new.txt", "content": "text"})

        self.assertFalse(registry.execute(call).ok)
        registry.permission_handler.assert_called_once()
        self.assertFalse((self.workspace / "new.txt").exists())

        config.permissions.mode = "all"
        registry.permission_handler.reset_mock()
        self.assertTrue(registry.execute(call).ok)
        registry.permission_handler.assert_not_called()

    def test_terminal_execution_permission_is_enforced_by_registry(self) -> None:
        config = load_config(RESOURCE_DIR, self.workspace)
        registry = ToolRegistry(config)
        terminal = Mock()
        terminal.run.return_value = ToolResult("run_command", True, "{}")
        registry._tools["run_command"] = terminal
        registry.permission_handler = Mock(return_value=False)

        self.assertFalse(
            registry.execute(ToolCall("run_command", {"command": "python --version"})).ok
        )
        terminal.run.assert_not_called()
        registry.permission_handler.assert_called_once()

        config.permissions.mode = "auto"
        registry.permission_handler.reset_mock()
        self.assertTrue(
            registry.execute(ToolCall("run_command", {"command": "python --version"})).ok
        )
        terminal.run.assert_called_once()
        registry.permission_handler.assert_not_called()

        registry.permission_handler.reset_mock()
        self.assertFalse(
            registry.execute(ToolCall("run_command", {"command": "python main.py"})).ok
        )
        registry.permission_handler.assert_called_once()

        config.permissions.mode = "all"
        registry.permission_handler.reset_mock()
        self.assertTrue(
            registry.execute(ToolCall("run_command", {"command": "python main.py"})).ok
        )
        registry.permission_handler.assert_not_called()

    def test_permission_mode_persists_in_settings(self) -> None:
        with tempfile.TemporaryDirectory() as config_dir:
            root = Path(config_dir)
            shutil.copy(RESOURCE_DIR / "settings.json", root / "settings.json")
            shutil.copy(RESOURCE_DIR / "system_prompts.json", root / "system_prompts.json")
            config = load_config(root, self.workspace)
            save_permission_mode(config, "auto")
            self.assertEqual(config.permissions.mode, "auto")
            self.assertEqual(
                json.loads((root / "settings.json").read_text(encoding="utf-8"))["permissions"]["mode"],
                "auto",
            )

    def test_agent_routes_terminal_tasks_to_the_planner(self) -> None:
        config = load_config(RESOURCE_DIR, self.workspace)
        assistant = OfflineAssistant(config)

        self.assertIn("terminal_request", assistant._detect_tool_signals("Compile main.cpp"))
        self.assertIn("terminal_request", assistant._detect_tool_signals("Check Python version"))
        self.assertIn("file_path_present", assistant._detect_tool_signals("Read main.cpp"))

    def test_permission_slash_commands_and_saved_all_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as config_dir:
            root = Path(config_dir)
            shutil.copy(RESOURCE_DIR / "settings.json", root / "settings.json")
            shutil.copy(RESOURCE_DIR / "system_prompts.json", root / "system_prompts.json")
            config = load_config(root, self.workspace)

            with patch("builtins.input", return_value="2"):
                _permission_command(config, "/permission")
            self.assertEqual(config.permissions.mode, "auto")

            with patch("builtins.input", side_effect=["3", "y"]):
                _permission_command(config, "/permissions")
            self.assertEqual(config.permissions.mode, "all")

            config.permissions.mode = "all"
            with patch("builtins.input", return_value="n"), redirect_stdout(io.StringIO()):
                _confirm_saved_all_mode(config)
            self.assertEqual(config.permissions.mode, "manual")


class TerminalExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.workspace = Path(self.temp_dir.name).resolve()
        self.config = load_config(RESOURCE_DIR, self.workspace)

    def test_shell_detection_returns_a_supported_shell(self) -> None:
        self.assertIsNotNone(detect_shell())

    def test_command_captures_structured_output_and_exit_code(self) -> None:
        tool = TerminalExecutionTool(self.config)
        result = tool.run({"command": "python --version"})
        payload = json.loads(result.content)

        self.assertTrue(result.ok)
        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["exit_code"], 0)
        self.assertIn(str(self.workspace), payload["working_directory"])
        self.assertIn("Python", payload["stdout"])
        self.assertEqual(len(tool.history), 1)

    def test_command_handles_workspace_paths_with_spaces(self) -> None:
        script = self.workspace / "print value.py"
        script.write_text("print('path worked')\n", encoding="utf-8")
        result = TerminalExecutionTool(self.config).run({"command": 'python "print value.py"'})

        self.assertTrue(result.ok)
        self.assertIn("path worked", json.loads(result.content)["stdout"])

    def test_command_reports_nonzero_exit_and_timeout(self) -> None:
        tool = TerminalExecutionTool(self.config)
        failed = tool.run({"command": 'python -c "raise SystemExit(4)"'})
        failed_result = json.loads(failed.content)
        self.assertFalse(failed.ok)
        self.assertEqual(failed_result["exit_code"], 4)

        timed_out = tool.run(
            {"command": 'python -c "import time; time.sleep(20)"', "timeout_seconds": 1}
        )
        timeout_result = json.loads(timed_out.content)
        self.assertFalse(timed_out.ok)
        self.assertEqual(timeout_result["status"], "timed_out")
        self.assertEqual(len(tool.history), 2)

    def test_command_captures_stderr_and_missing_file_failure(self) -> None:
        tool = TerminalExecutionTool(self.config)
        stderr = tool.run(
            {"command": 'python -c "import sys; print(\'diagnostic\', file=sys.stderr)"'}
        )
        self.assertTrue(stderr.ok)
        self.assertIn("diagnostic", json.loads(stderr.content)["stderr"])

        missing = tool.run({"command": 'python -c "open(\'missing.txt\')" '})
        missing_result = json.loads(missing.content)
        self.assertFalse(missing.ok)
        self.assertNotEqual(missing_result["exit_code"], 0)
        self.assertIn("FileNotFoundError", missing_result["stderr"])

    def test_command_output_capture_is_bounded_and_marked(self) -> None:
        tool = TerminalExecutionTool(self.config)
        result = tool.run({"command": 'python -c "print(\'x\' * 200000)"'})
        payload = json.loads(result.content)

        self.assertTrue(result.ok)
        self.assertLessEqual(len(payload["stdout"]), tool._OUTPUT_LIMIT_CHARS)
        self.assertTrue(payload["stdout_truncated"])

    def test_timeout_validation_rejects_invalid_values(self) -> None:
        result = TerminalExecutionTool(self.config).run({"command": "echo ok", "timeout_seconds": 0})
        self.assertFalse(result.ok)
        self.assertIn("from 1 to 3600", result.content)

    def test_unavailable_shell_is_reported(self) -> None:
        with patch("offline_assistant.tools.terminal.detect_shell", return_value=None):
            result = TerminalExecutionTool(self.config).run({"command": "echo ok"})
        self.assertFalse(result.ok)
        self.assertIn("No supported terminal shell", result.content)


if __name__ == "__main__":
    unittest.main()
