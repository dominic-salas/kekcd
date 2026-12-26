"""Play, back and skip through Windows' own media controls, which say whether it worked.
A media key says nothing, and is dropped while an administrator's window is in front."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from players import Choice, chooser, label_of

log = logging.getLogger("kekcd.media")

_LOOK_EVERY = 1.0  # seconds
_ANSWER_WITHIN = 1.0  # seconds; the board waits 1.5

_CALLS = {
    "play": "try_toggle_play_pause_async",
    "back": "try_skip_previous_async",
    "skip": "try_skip_next_async",
}


def _within(seconds: float, ask: Callable[[], bool | None]) -> bool | None:
    """False without an answer in time: a player that hangs must not hold up the deck."""
    answer: list[bool | None] = [False]

    def run() -> None:
        try:
            answer[0] = ask()
        except Exception:  # a player may fail in any way
            answer[0] = None

    thread = threading.Thread(target=run, name="media", daemon=True)
    thread.start()
    thread.join(seconds)
    return answer[0]


def control(key: str, session: Callable[[], Any] = chooser.session) -> bool | None:
    """Whether the player took it. None if Windows knows of no player."""

    def ask() -> bool | None:
        player = session()
        return bool(getattr(player, _CALLS[key])().get()) if player else None

    # Without an answer in time it may still happen, so a media key must not follow.
    return _within(_ANSWER_WITHIN, ask)


def go_back(back: Callable[[], bool] = chooser.go_back) -> bool:
    """Whether the player that was on before plays again. No window comes to the front."""
    return bool(_within(_ANSWER_WITHIN, back))


@dataclass(frozen=True)
class Song:
    """What is on, playing or paused. Without a player all of it is empty."""

    playing: bool = False
    title: str = ""
    artist: str = ""
    other: str = ""  # the player that can be gone back to


def now_on(choose: Callable[[], Choice] = chooser.choose) -> Song:
    choice = choose()
    player, playing = choice.session, choice.playing
    if not player:
        return Song()
    other = label_of(str(choice.other.source_app_user_model_id)) if choice.other else ""
    try:
        said = player.try_get_media_properties_async().get()
        return Song(playing, str(said.title or "").strip(), str(said.artist or "").strip(), other)
    except Exception:  # between two songs a player may have nothing to say
        return Song(playing, other=other)


class PlayingWatch:
    """Calls on_change whenever the song changes, or starts or stops."""

    def __init__(
        self, on_change: Callable[[Song], None], look: Callable[[], Song] = now_on
    ) -> None:
        self._on_change = on_change
        self._look = look
        self._now = Song()
        self._readable = True
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="playing", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def look(self) -> None:
        try:
            now = self._look()
            self._readable = True
        except Exception as error:
            now = Song()
            if self._readable:  # once, not every second
                log.warning("player not read: %s", type(error).__name__)
            self._readable = False
        if now != self._now:
            self._now = now
            self._on_change(now)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.look()
            self._stop.wait(_LOOK_EVERY)
