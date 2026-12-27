from __future__ import annotations

import os
import re
import shlex
from enum import Enum
from pathlib import Path


class CommandRisk(str, Enum):
    READ_ONLY = "read-only"
    WORKSPACE_MODIFICATION = "workspace modification"
    DESTRUCTIVE = "destructive"
    SYSTEM_LEVEL = "system-level"
    UNKNOWN = "unknown risk"


_READ_COMMANDS = {
    "cat", "type", "get-content", "gc", "head", "tail", "less", "more",
    "ls", "dir", "get-childitem", "gci", "get-command", "get-item", "test-path",
    "pwd", "get-location", "rg", "grep", "findstr", "select-string", "where",
    "which", "stat", "file", "du", "tree", "realpath", "wc", "git",
}
_WRITE_COMMANDS = {
    "new-item", "mkdir", "md", "touch", "set-content", "sc", "add-content",
    "out-file", "copy", "copy-item", "cp", "move", "move-item", "mv",
    "write-file", "replace-in-file",
}
_DELETE_COMMANDS = {
    "remove-item", "ri", "rm", "del", "erase", "rmdir", "rd", "unlink",
}
_BUILD_COMMANDS = {
    "python", "python3", "py", "pytest", "tox", "nox", "npm", "npx",
    "yarn", "pnpm", "node", "go", "cargo", "rustc", "dotnet", "msbuild",
    "make", "cmake", "ninja", "gcc", "g++", "clang", "clang++", "cl",
    "javac", "gradle", "mvn", "tsc", "pip", "pip3", "uv",
}
_SYSTEM_COMMANDS = {
    "sudo", "su", "runas", "reg", "regedit", "diskpart", "format",
    "shutdown", "reboot", "systemctl", "service", "sc.exe", "net",
    "set-executionpolicy", "winget", "choco", "brew", "apt", "apt-get",
    "yum", "dnf", "pacman",
}
_SHELL_SYNTAX = re.compile(
    r"&&|\|\||[|;<>\r\n`()\[\]{}]|(?:\$\(|\$\{)|(?<!\\)&|"
    r"\$[A-Za-z_]|%[^%]+%"
)
_PATH_OPTIONS = {
    "-o", "/fo", "-fo", "-out", "-outfile", "-literalpath", "-path", "/out",
    "-i", "/i", "-l", "/libpath", "-c", "-b", "--rootdir", "--root", "--dir",
    "--path", "--prefix", "--basetemp",
    "--config", "--config-file", "--directory", "--cwd", "--work-tree",
    "--git-dir", "--project", "--output", "--out",
}


def _tokens(command: str) -> list[str]:
    try:
        return shlex.split(command, posix=os.name != "nt")
    except ValueError:
        return []


def _clean_token(token: str) -> str:
    return token.strip("\"'")


def _command_name(token: str) -> str:
    return Path(_clean_token(token).replace("\\", "/")).name.lower().removesuffix(".exe")


def classify_command(command: str) -> CommandRisk:
    """Classify only simple, parseable commands; shell composition stays unknown."""
    if not command.strip() or _SHELL_SYNTAX.search(command):
        return CommandRisk.UNKNOWN
    tokens = [_clean_token(token) for token in _tokens(command)]
    if not tokens:
        return CommandRisk.UNKNOWN

    name = _command_name(tokens[0])
    args = [token for token in tokens[1:] if token]
    lowered_args = [arg.lower() for arg in args]
    version_flags = {"--version", "-version", "-v", "-h", "--help"}
    if (
        len(lowered_args) == 1
        and (lowered_args[0] in version_flags or (name == "go" and lowered_args[0] == "version"))
    ):
        return CommandRisk.READ_ONLY
    if name == "sc" and _clean_token(tokens[0]).lower().endswith("sc.exe"):
        return CommandRisk.SYSTEM_LEVEL
    if name in {"pip", "pip3", "uv"} and any(
        arg in {"install", "uninstall", "sync", "tool"} for arg in lowered_args
    ):
        return CommandRisk.SYSTEM_LEVEL
    if name in {"python", "python3", "py"} and len(lowered_args) >= 3:
        if lowered_args[0] == "-m" and lowered_args[1] in {"pip", "ensurepip"}:
            return CommandRisk.SYSTEM_LEVEL
    if name in _SYSTEM_COMMANDS:
        return CommandRisk.SYSTEM_LEVEL
    if name == "npx":
        return CommandRisk.SYSTEM_LEVEL
    if name in _DELETE_COMMANDS:
        return CommandRisk.DESTRUCTIVE
    if name == "git":
        if any(arg in {"push", "pull", "fetch", "clone", "submodule"} for arg in lowered_args):
            return CommandRisk.UNKNOWN
        if any(arg in {"clean", "reset", "checkout", "restore", "rm"} for arg in lowered_args):
            return CommandRisk.DESTRUCTIVE
        if any(arg in {"add", "commit", "mv", "branch", "worktree"} for arg in lowered_args):
            return CommandRisk.WORKSPACE_MODIFICATION
        if any(arg in {"status", "diff", "log", "show", "rev-parse", "ls-files"} for arg in lowered_args):
            return CommandRisk.READ_ONLY
        return CommandRisk.UNKNOWN
    if name in _READ_COMMANDS:
        return CommandRisk.READ_ONLY
    if name in _WRITE_COMMANDS:
        return CommandRisk.WORKSPACE_MODIFICATION
    if name in _BUILD_COMMANDS:
        if name in {"npm", "yarn", "pnpm"} and any(
            arg in {"install", "ci", "add", "update", "uninstall", "remove", "exec"} for arg in lowered_args
        ):
            return CommandRisk.SYSTEM_LEVEL
        if name in {"python", "python3", "py", "node"} and any(
            arg in {"-c", "-e", "--eval"} for arg in lowered_args
        ):
            return CommandRisk.UNKNOWN
        if name in {"go", "cargo"} and any(arg in {"install", "get", "publish", "push"} for arg in lowered_args):
            return CommandRisk.SYSTEM_LEVEL
        if name in {"cargo", "go"} and "--offline" not in lowered_args:
            return CommandRisk.SYSTEM_LEVEL
        if name == "dotnet" and any(
            arg in {"restore", "build", "test", "publish"} for arg in lowered_args
        ) and "--no-restore" not in lowered_args:
            return CommandRisk.SYSTEM_LEVEL
        if name in {"gradle", "mvn"} and not any(arg in {"--offline", "-o"} for arg in lowered_args):
            return CommandRisk.SYSTEM_LEVEL
        return CommandRisk.WORKSPACE_MODIFICATION
    return CommandRisk.UNKNOWN


def command_stays_in_workspace(command: str, workspace_root: Path) -> bool:
    tokens = [_clean_token(token) for token in _tokens(command)]
    if not tokens:
        return False
    root = workspace_root.resolve()
    path_values: list[str] = []
    skip_next = False
    for token in tokens[1:]:
        if skip_next:
            path_values.append(token)
            skip_next = False
            continue
        if "=" in token:
            option, value = token.split("=", 1)
            if option.lower() in _PATH_OPTIONS or any(
                marker in value for marker in ("/", "\\", ":", "..", "~")
            ):
                path_values.append(value)
                continue
        lowered = token.lower()
        attached_prefixes = (
            "-outfile", "-out", "/libpath:", "/out:", "/fo", "/fe", "-o", "-i", "-l", "-b", "/i",
        )
        prefix = next(
            (candidate for candidate in attached_prefixes if lowered.startswith(candidate) and lowered != candidate),
            None,
        )
        if prefix:
            path_values.append(token[len(prefix):])
            continue
        if token.lower() in _PATH_OPTIONS:
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        if token.startswith("/"):
            if os.name != "nt" or token == "/" or token.startswith("//") or "/" in token[1:]:
                path_values.append(token)
            continue
        if token.startswith((".", "~")) or "\\" in token or "/" in token or re.match(r"^[A-Za-z]:", token):
            path_values.append(token)
        elif Path(token).suffix:
            path_values.append(token)

    if skip_next:
        return False
    for raw_path in path_values:
        if any(character in raw_path for character in "*?[]{}$%"):
            return False
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            candidate.resolve().relative_to(root)
        except (OSError, ValueError):
            return False
    return True


def needs_confirmation(mode: str, risk: CommandRisk, in_workspace: bool) -> bool:
    if mode == "manual":
        return True
    if mode == "auto":
        return risk != CommandRisk.READ_ONLY or not in_workspace
    if mode == "all":
        return risk in {CommandRisk.SYSTEM_LEVEL, CommandRisk.UNKNOWN} or not in_workspace
    return True
