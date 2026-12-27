from __future__ import annotations

import os
import sys
from pathlib import Path


def wait_for_double_click_exit() -> None:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        )
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL
        process = kernel32.OpenProcess(0x1000, False, os.getppid())
        if not process:
            return
        try:
            executable = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(executable))
            if not kernel32.QueryFullProcessImageNameW(
                process,
                0,
                executable,
                ctypes.byref(size),
            ):
                return
        finally:
            kernel32.CloseHandle(process)
        if Path(executable.value).name.casefold() != "explorer.exe":
            return
    except (AttributeError, OSError, ValueError):
        return
    try:
        input("Press Enter to close this window...")
    except (EOFError, KeyboardInterrupt):
        pass


def main() -> int:
    try:
        from .cli import main as cli_main
    except ImportError as exc:
        print(
            "DexCode startup error\n"
            f"Required application dependency could not be loaded: {exc}\n"
            "From a source checkout, install DexCode with `python -m pip install .`.",
            file=sys.stderr,
        )
        wait_for_double_click_exit()
        return 1
    return cli_main()
