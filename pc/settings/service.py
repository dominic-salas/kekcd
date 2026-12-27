"""The PC program as seen from the settings window: whether it runs, and restarting it."""

import ctypes
import subprocess
from ctypes import wintypes
from pathlib import Path

from paths import ROOT

# The project's old name, by which installed copies are found.
TASK, LOCK = "Desk deck companion", "Local\\DeskDeckCompanion"
_SYNCHRONIZE = 0x00100000


class Service:
    def __init__(self, root: Path = ROOT) -> None:
        self._script = root / "commands.ps1"

    def running(self) -> bool:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.OpenMutexW.restype = wintypes.HANDLE
        kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenMutexW(_SYNCHRONIZE, False, LOCK)
        if handle:
            kernel32.CloseHandle(handle)
        return bool(handle)

    def at_sign_in(self) -> bool:
        """Whether its task has a sign-in trigger. False without a task."""
        done = _run(["schtasks", "/query", "/tn", TASK, "/xml"])
        return done.returncode == 0 and b"<LogonTrigger" in done.stdout.replace(b"\0", b"")

    def command(self, *words: str) -> str:
        """Runs `.\\kekcd <words>` and returns what went wrong, or nothing."""
        # The message alone: PowerShell's own report of an error is cut into short lines.
        script = str(self._script).replace("'", "''")
        run = (
            f"try {{ & '{script}' {' '.join(words)} }} "
            "catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
        )
        done = _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", run])
        if done.returncode == 0:
            return ""
        lines = done.stderr.decode("oem", "replace").strip().splitlines()
        return lines[0].strip() if lines else f"it ended with {done.returncode}"


def _run(command: list[str]) -> "subprocess.CompletedProcess[bytes]":
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
