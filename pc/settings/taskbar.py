"""The window's own button on the taskbar, with its logo, and its entry in the Start menu.

The window belongs to pythonw, so Windows has to be told what starts it again, under which name
and with which icon; otherwise a pin would start a bare Python.
"""

import contextlib
import ctypes
import os
import subprocess
import sys
import uuid
from ctypes import wintypes
from pathlib import Path

NAME, APP_ID = "kekcd settings", "kekcd.settings"
_HERE = Path(__file__).resolve().parent
ICON = _HERE / "images" / "kekcd.ico"
# System.AppUserModel: one format id, and the numbers of its properties.
_FORMAT = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
_COMMAND, _ICON, _NAME, _ID = 2, 3, 4, 5
_PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_TEXT, _READ_WRITE = 31, 2


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str) -> "_Guid":
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _Key(ctypes.Structure):
    _fields_ = [("format", _Guid), ("id", ctypes.c_ulong)]


class _Value(ctypes.Structure):
    # The type, three reserved words, then the value: 24 bytes on 64-bit Windows.
    _fields_ = [
        ("type", ctypes.c_ushort),
        ("reserved", ctypes.c_ushort * 3),
        ("text", ctypes.c_wchar_p),
        ("padding", ctypes.c_void_p),
    ]


def program() -> Path:
    return Path(sys.prefix) / "Scripts" / "pythonw.exe"


def start_menu() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs" / f"{NAME}.lnk"


def show_open_window() -> bool:
    """Bring the window to the front if it is open already."""
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.IsIconic.argtypes = user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    window = user32.FindWindowW(None, NAME)
    if not window:
        return False
    if user32.IsIconic(window):
        user32.ShowWindow(window, 9)  # restore
    user32.SetForegroundWindow(window)
    return True


def name_process() -> None:
    with contextlib.suppress(OSError):
        ctypes.OleDLL("shell32").SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))


def name_window(window: int) -> None:
    """What a pin made from the window starts. The id goes last, or the others do not count."""
    store = ctypes.c_void_p()
    interface = _Guid.of(_PROPERTY_STORE)
    with contextlib.suppress(OSError):
        ctypes.OleDLL("shell32").SHGetPropertyStoreForWindow(
            ctypes.c_void_p(window), ctypes.byref(interface), ctypes.byref(store)
        )
        command = subprocess.list2cmdline([str(program()), str(_HERE)])
        _write(store, ((_COMMAND, command), (_NAME, NAME), (_ICON, f"{ICON},0"), (_ID, APP_ID)))


def make_shortcut(at: Path | None = None) -> Path:
    """An entry in the Start menu that has the window's own id."""
    from comtypes.client import CreateObject

    path = at or start_menu()
    link = CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(path))
    link.TargetPath = str(program())
    link.Arguments = subprocess.list2cmdline([str(_HERE)])
    link.WorkingDirectory = str(_HERE.parent)
    link.IconLocation = f"{ICON},0"
    link.Description = "Change what kekcd shows and does"
    link.Save()
    store = ctypes.c_void_p()
    interface = _Guid.of(_PROPERTY_STORE)
    ctypes.OleDLL("shell32").SHGetPropertyStoreFromParsingName(
        ctypes.c_wchar_p(str(path)),
        None,
        _READ_WRITE,
        ctypes.byref(interface),
        ctypes.byref(store),
    )
    _write(store, ((_ID, APP_ID),))
    return path


def _write(store: ctypes.c_void_p, values: tuple[tuple[int, str], ...]) -> None:
    """Set and save properties, then let go of the store. Raises OSError."""
    methods = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    set_value = ctypes.WINFUNCTYPE(
        ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(_Key), ctypes.POINTER(_Value)
    )(methods[6] or 0)
    commit = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(methods[7] or 0)
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(methods[2] or 0)
    try:
        for number, text in values:
            key = _Key(_Guid.of(_FORMAT), number)
            value = _Value(type=_TEXT, text=text)
            set_value(store, ctypes.byref(key), ctypes.byref(value))
        commit(store)
    finally:
        release(store)
