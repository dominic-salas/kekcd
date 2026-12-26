"""The window in front, and whether keys sent by this program reach it."""

import ctypes
from ctypes import wintypes

from game_ready import image_path, surely_no_game


def window_in_front() -> int:
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    return int(user32.GetForegroundWindow() or 0)


def takes_keys(window: int) -> bool | None:
    """False for the window of a program run as administrator: Windows drops keys sent to it
    by a normal program, and does not say so. None if it could be a game: to
    ask it, it would have to be opened."""
    user32 = ctypes.WinDLL("user32")
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel32, advapi32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    advapi32.OpenProcessToken.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    )
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    if pid.value and not surely_no_game(image_path(pid.value)):
        return None
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # to ask what it is, no more
    if not process:
        return False
    token = wintypes.HANDLE()
    readable = bool(advapi32.OpenProcessToken(process, 0x8, ctypes.byref(token)))
    if readable:
        kernel32.CloseHandle(token)
    kernel32.CloseHandle(process)
    return readable
