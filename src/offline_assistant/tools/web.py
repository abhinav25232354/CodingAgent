from __future__ import annotations

import socket
import urllib.error
import urllib.request

from ..models import ToolResult
from ..utils import trim_text
from .base import Tool


class FetchUrlTool(Tool):
    name = "fetch_url"
    description = "Fetch text content from a URL with graceful no-internet handling."
    schema = {
        "name": name,
        "description": description,
        "arguments": {
            "url": "string"
        },
    }

    def run(self, arguments: dict) -> ToolResult:
        url = str(arguments["url"]).strip()
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "LocalForge/0.1"
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                content_type = response.headers.get("Content-Type", "")
                body = response.read()
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, socket.gaierror):
                return ToolResult(self.name, False, f"No internet connection or DNS unavailable for URL: {url}")
            return ToolResult(self.name, False, f"URL fetch failed: {reason}")
        except TimeoutError:
            return ToolResult(self.name, False, f"URL fetch timed out: {url}")
        except Exception as exc:
            return ToolResult(self.name, False, f"{type(exc).__name__}: {exc}")

        try:
            text = body.decode("utf-8", errors="replace")
        except Exception:
            text = body.decode(errors="replace")

        preview = f"Content-Type: {content_type}\n\n{text}"
        return ToolResult(self.name, True, trim_text(preview, self.config.assistant.context_window_chars))
