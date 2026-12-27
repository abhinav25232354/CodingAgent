from __future__ import annotations

import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from offline_assistant.ollama_client import OllamaClient


class ModelDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = OllamaClient("http://127.0.0.1:11434", timeout_seconds=180)

    def test_api_model_discovery_has_a_short_timeout(self) -> None:
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"models":[]}'

        with patch("urllib.request.urlopen", return_value=response) as urlopen:
            self.client._discover_models_api()

        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)

    def test_cli_model_discovery_has_a_short_timeout(self) -> None:
        completed = SimpleNamespace(stdout="NAME ID SIZE MODIFIED\n")

        with patch("offline_assistant.ollama_client.subprocess.run", return_value=completed) as run:
            self.client._discover_models_cli()

        self.assertEqual(run.call_args.kwargs["timeout"], 5)

    def test_api_connection_failure_does_not_start_cli_fallback(self) -> None:
        with patch.object(self.client, "_discover_models_api", side_effect=ConnectionError("unavailable")):
            with patch.object(self.client, "_discover_models_cli") as cli_discovery:
                with self.assertRaises(ConnectionError):
                    self.client.discover_models(prefer_api=True)

        cli_discovery.assert_not_called()


if __name__ == "__main__":
    unittest.main()
