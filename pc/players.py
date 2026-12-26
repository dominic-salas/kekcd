"""Which program plays now. Windows' own answer can be one that has long gone quiet, so the
one that is really heard comes first."""

import logging
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from game_ready import Proc, snapshot

log = logging.getLogger("kekcd.players")

_PLAYING = 4  # as Windows counts them
_QUIET_AFTER = 5.0  # seconds without sound; between two songs it is quiet too
_ACTIVE = 1
_FRESH = 0.7  # seconds an answer serves everyone who asks
# Players that Windows does not name after their file.
_MUSIC = {"tidal", "spotify", "itunes", "applemusic", "deezer", "foobar2000", "musicbee", "winamp"}
_NAMES = {
    "tidal": "TIDAL",
    "msedge": "Edge",
    "vlc": "VLC",
    "applemusic": "Apple Music",
    "microsoft.media.player": "Media Player",
}
_LEFT = 600.0  # seconds that a player which is not for music can be gone back to
_FILES = {
    "308046b0af4a39cb": "firefox",
    "zunemusic": "microsoft.media.player",
    "applemusicwin": "applemusic",
}


@dataclass(frozen=True)
class Heard:
    """A program that has a sound channel open."""

    pid: int
    names: frozenset[str]  # its file and those of the programs that started it
    active: bool


@dataclass(frozen=True)
class Choice:
    session: Any = None  # None if Windows knows of no player
    playing: bool = False
    pid: int | None = None  # where its sound comes from, if known
    other: Any = None  # the player to go back to, if there is one


def names_of(player: str) -> set[str]:
    """The files a player can have, from the name Windows gives it."""
    parts = {p.lower() for p in re.split(r"[._!\\/ ]+", player) if p}
    return parts | {_FILES[p] for p in parts if p in _FILES}


def label_of(player: str) -> str:
    """What people call it."""
    parts = [p for p in re.split(r"[._!\\/ ]+", player) if p and p.lower() != "exe"]
    if len(parts) > 2 and parts[-1].lower() == "app":  # its package has the name: Maker.Name_id!App
        parts = parts[:-2]
    last = parts[-1] if parts else ""
    last = _FILES.get(last.lower(), last)
    return _NAMES.get(last.lower(), last[:1].upper() + last[1:])


def family(pid: int, all_of_them: dict[int, Proc]) -> frozenset[str]:
    """The files of a program and of those that started it. From the list of what runs, so that
    a game with sound is not touched either."""
    names, one = set(), all_of_them.get(pid)
    for _ in range(4):
        if not one:
            break
        names.add(one.name.lower().removesuffix(".exe"))
        above = all_of_them.get(one.ppid)
        one = above if above and above.created <= one.created else None  # its number is used again
    return frozenset(names)


def heard() -> list[Heard]:
    """On every speaker, not only the usual one."""
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioSessionControl2, IAudioSessionManager2

    running = {proc.pid: proc for proc in snapshot()}
    found, failed = [], None
    devices = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(0, 1)
    for i in range(devices.GetCount()):
        try:
            manager = devices.Item(i).Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
            every = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
            for k in range(every.GetCount()):
                control = every.GetSession(k).QueryInterface(IAudioSessionControl2)
                pid = control.GetProcessId()
                if pid:
                    found.append(Heard(pid, family(pid, running), control.GetState() == _ACTIVE))
        except Exception as error:  # one that is just unplugged must not hide the others
            failed = error
    if failed and not found:
        raise failed
    return found


def _manager() -> Any:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager,
    )

    return Manager.request_async().get()


def _over(session: Any) -> bool:
    """Whether it says it plays, but its end has passed."""
    try:
        line = session.get_timeline_properties()
        end, at = line.end_time.total_seconds(), line.position.total_seconds()
        since = (datetime.now(UTC) - line.last_updated_time).total_seconds()
    except Exception:  # not every player says where it is
        return False
    return bool(end > 0 and at + since > end + _QUIET_AFTER)


def _says_playing(session: Any) -> bool:
    try:
        return int(session.get_playback_info().playback_status) == _PLAYING
    except Exception:  # one that is just closing must not hide the others
        return False


class Chooser:
    def __init__(
        self,
        manager: Callable[[], Any] = _manager,
        listen: Callable[[], Iterable[Heard]] = heard,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._manager = manager
        self._listen = listen
        self._clock = clock
        self._lock = threading.Lock()
        self._last = ""  # stays the one that Play goes to while nothing plays
        self._heard_at = float("-inf")  # and when it was last heard
        self._played: dict[str, float] = {}  # when each was the one that plays
        self._known: set[str] = set()  # those whose sound can be found
        self._deaf = False
        self._choice, self._chosen_at = Choice(), float("-inf")

    def choose(self) -> Choice:
        with self._lock:
            if self._clock() - self._chosen_at >= _FRESH:
                self._choice = self._choose()
                self._chosen_at = self._clock()
            return self._choice

    def session(self) -> Any:
        return self.choose().session

    def _choose(self) -> Choice:
        manager = self._manager()
        current = manager.get_current_session()
        first = str(current.source_app_user_model_id) if current else ""
        sessions = {str(s.source_app_user_model_id): s for s in manager.get_sessions()}
        if current:
            sessions[first] = current
        says = [name for name, session in sessions.items() if _says_playing(session)]
        sources = self._sources(says)
        now = self._clock()
        if self._last in sources:
            self._heard_at = now
        playing = []
        for name in says:
            if name in sources:
                playing.append(name)
            elif name in self._known:  # silent: only between two songs does it still play
                if name == self._last and now - self._heard_at < _QUIET_AFTER:
                    playing.append(name)
            elif not _over(sessions[name]):
                playing.append(name)
        if playing:
            # Heard beats said, then Windows' own answer, then the one from before.
            best = max(playing, key=lambda n: (n in sources, n == first, n == self._last))
            if best != self._last:
                self._last, self._heard_at = best, now
            self._played[best] = now
            other = self._other(sessions, best, now)
            return Choice(sessions[best], True, sources.get(best), other)
        chosen = sessions.get(self._last, current)
        name = str(chosen.source_app_user_model_id) if chosen else ""
        return Choice(chosen, other=self._other(sessions, name, now))

    def _other(self, sessions: dict[str, Any], chosen: str, now: float) -> Any:
        """Away from the music, a music player that is still open. Else what played before."""
        left = {n: self._played.get(n, float("-inf")) for n in sessions if n != chosen}
        away = not names_of(chosen) & _MUSIC
        music = [n for n in left if names_of(n) & _MUSIC and (away or n in self._played)]
        recent = [n for n in left if now - left[n] < _LEFT]
        best = max(music or recent, key=left.__getitem__, default=None)
        return sessions[best] if best else None

    def go_back(self) -> bool:
        """Play the other one, and only once it does, pause the rest."""
        other = self.choose().other
        if not other:
            return False
        name = str(other.source_app_user_model_id)
        # One that never stopped may refuse to play, so then its sound decides.
        if not other.try_play_async().get() and not self._is_heard(name, other):
            return False
        with self._lock:
            self._last, self._heard_at = name, self._clock()
            self._chosen_at = float("-inf")
        for session in self._manager().get_sessions():
            if str(session.source_app_user_model_id) != name and _says_playing(session):
                try:
                    session.try_pause_async()  # not waited for: one may hang
                except Exception:  # it goes on beside the music, which is no reason to stop that
                    log.warning("a player could not be paused")
        return True

    def _is_heard(self, name: str, session: Any) -> bool:
        with self._lock:
            return _says_playing(session) and name in self._sources([name])

    def _sources(self, says: list[str]) -> dict[str, int]:
        """The process that each of these players is heard from."""
        if not says:
            return {}
        try:
            channels = list(self._listen())
            self._deaf = False
        except Exception as error:
            if not self._deaf:  # once, not every second
                log.warning("sound channels not read: %s", type(error).__name__)
            self._deaf = True
            self._known.clear()  # nothing may count as quiet that was only not looked at
            return {}
        found: dict[str, int] = {}
        for name in says:
            for channel in channels:
                if channel.names & names_of(name):
                    self._known.add(name)
                    if channel.active:
                        found.setdefault(name, channel.pid)
        return found


chooser = Chooser()
