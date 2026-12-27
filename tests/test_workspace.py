from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch
from pathlib import Path

from offline_assistant.cli import _config_root, _print_startup, _workspace_root
from offline_assistant.config import load_config
from offline_assistant.models import InstalledModel
from offline_assistant.prompting import build_answer_system_prompt, build_planner_system_prompt
from offline_assistant.tools.files import ReadFileTool, WriteFileTool


RESOURCE_DIR = Path(__file__).resolve().parents[1] / "src" / "offline_assistant" / "resources"


class WorkspaceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.workspace = Path(self.temp_dir.name) / "workspace"
        self.workspace.mkdir()
        self.outside_file = Path(self.temp_dir.name) / "outside.txt"
        self.config = load_config(RESOURCE_DIR, self.workspace)

    def test_config_and_relative_permissions_use_workspace(self) -> None:
        self.assertEqual(self.config.config_root, RESOURCE_DIR.resolve())
        self.assertEqual(self.config.workspace_root, self.workspace.resolve())
        self.assertEqual(self.config.permissions.read_roots, [str(self.workspace.resolve())])
        self.assertEqual(
            ReadFileTool(self.config)._resolve_path("src/main.py"),
            (self.workspace / "src" / "main.py").resolve(),
        )

    def test_file_tools_reject_paths_outside_workspace(self) -> None:
        write_tool = WriteFileTool(self.config)

        with self.assertRaises(PermissionError):
            write_tool.run({"path": "../outside.txt", "content": "must not be written"})
        with self.assertRaises(PermissionError):
            ReadFileTool(self.config)._resolve_path(str(self.outside_file))

        self.assertFalse(self.outside_file.exists())

    def test_system_prompts_include_active_workspace(self) -> None:
        planner_prompt = build_planner_system_prompt(self.config, "coding")
        answer_prompt = build_answer_system_prompt(self.config, "coding")

        self.assertIn(str(self.workspace.resolve()), planner_prompt)
        self.assertIn(str(self.workspace.resolve()), answer_prompt)

    def test_cli_uses_current_directory_as_workspace(self) -> None:
        with patch("offline_assistant.cli.Path.cwd", return_value=self.workspace):
            self.assertEqual(_workspace_root(), self.workspace.resolve())

    def test_startup_checks_the_configured_model_without_downloading(self) -> None:
        assistant = Mock()
        assistant.refresh_models.return_value = []
        output = io.StringIO()

        with redirect_stdout(output):
            ready = _print_startup(self.config, assistant)

        self.assertFalse(ready)
        self.assertIn("DexCode", output.getvalue())
        self.assertIn("ollama pull qwen3.5:9b", output.getvalue())

    def test_startup_reports_an_available_model(self) -> None:
        assistant = Mock()
        assistant.refresh_models.return_value = [InstalledModel(name="qwen3.5:9b")]
        output = io.StringIO()

        with redirect_stdout(output):
            ready = _print_startup(self.config, assistant)

        self.assertTrue(ready)
        self.assertIn("Selected model: qwen3.5:9b", output.getvalue())
        self.assertIn("Ollama: connected", output.getvalue())

    def test_config_directory_can_be_overridden_by_installer(self) -> None:
        with patch.dict("os.environ", {"DEXCODE_CONFIG_DIR": str(self.config.config_root)}):
            self.assertEqual(_config_root(), self.config.config_root)


if __name__ == "__main__":
    unittest.main()
