from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from game_ready import Proc
from players import Chooser, Heard, family, label_of, names_of

TIDAL, ASSISTANT, CHROME = "com.squirrel.TIDAL.TIDAL", "Assistant_1a2b3c4d5e6f7!Assistant", "Chrome"
FIREFOX, APPLE = "308046B0AF4A39CB", "AppleInc.AppleMusicWin_1a2b3c4d5e6f7!App"
ZUNE = "Microsoft.ZuneMusic_1a2b3c4d5e6f7!Microsoft.ZuneMusic"


class Session:
    def __init__(self, name: str, status: int = 4, at: float = 10, end: float = 200) -> None:
        self.source_app_user_model_id = name
        self.status = status
        self.takes = True
        self.at, self.end, self.since = at, end, 0.0

    def _turn(self, status: int) -> Any:
        if self.takes:
            self.status = status
        return SimpleNamespace(get=lambda: self.takes)

    def try_play_async(self) -> Any:
        return self._turn(4)

    def try_pause_async(self) -> Any:
        return self._turn(5)

    def get_playback_info(self) -> Any:
        return SimpleNamespace(playback_status=self.status)

    def get_timeline_properties(self) -> Any:
        return SimpleNamespace(
            end_time=timedelta(seconds=self.end),
            position=timedelta(seconds=self.at),
            last_updated_time=datetime.now(UTC) - timedelta(seconds=self.since),
        )


class Desk:
    """What Windows says, first the one it calls current, and what is heard."""

    def __init__(self, *sessions: Session) -> None:
        self.sessions = list(sessions)
        self.sounds: dict[str, bool] = {}
        self.broken = False
        self.now = 0.0
        self.chooser = Chooser(lambda: self, self.listen, lambda: self.now)

    def get_current_session(self) -> Session | None:
        return self.sessions[0] if self.sessions else None

    def get_sessions(self) -> list[Session]:
        return self.sessions

    def listen(self) -> list[Heard]:
        if self.broken:
            raise OSError
        return [Heard(i, frozenset({n}), on) for i, (n, on) in enumerate(self.sounds.items(), 1)]

    def name(self, later: float = 1) -> tuple[str, bool]:
        self.now += later
        choice = self.chooser.choose()
        got = choice.session.source_app_user_model_id if choice.session else ""
        return got, choice.playing


def test_the_one_that_is_heard_beats_the_one_windows_names() -> None:
    desk = Desk(Session(ASSISTANT), Session(TIDAL))
    desk.sounds = {"assistant": False, "tidal": True}
    assert desk.name() == (TIDAL, True)
    assert desk.chooser.choose().pid == 2


def test_one_that_went_quiet_no_longer_plays_and_does_not_come_back() -> None:
    desk = Desk(Session(ASSISTANT), Session(TIDAL))
    desk.sounds = {"assistant": False, "tidal": True}
    desk.name()
    desk.sessions[1].status = 5  # paused, and the assistant still says it plays
    desk.sounds["tidal"] = False
    assert [desk.name(3) for _ in range(3)][-1] == (TIDAL, False)  # Play goes back to it
    del desk.sounds["assistant"]  # its channel closes some time later
    assert desk.name() == (TIDAL, False)


def test_the_quiet_between_two_songs_changes_nothing() -> None:
    desk = Desk(Session(TIDAL))
    desk.sounds = {"tidal": True}
    desk.name()
    desk.sounds["tidal"] = False
    assert desk.name(3) == (TIDAL, True)
    desk.sounds["tidal"] = True
    assert desk.name() == (TIDAL, True)


def test_a_player_that_cannot_be_heard_is_believed_until_its_end() -> None:
    desk = Desk(Session("Odd.Player"))
    assert [desk.name(5) for _ in range(4)][-1] == ("Odd.Player", True)
    desk.sessions[0].since = 300
    assert desk.name() == ("Odd.Player", False)


def test_without_the_sound_channels_windows_is_believed() -> None:
    desk = Desk(Session(CHROME), Session(TIDAL))
    desk.sounds = {"chrome": False, "tidal": True}
    desk.name()
    desk.broken = True
    assert [desk.name(5) for _ in range(3)][-1] == (CHROME, True)


def test_nothing_on_is_nothing() -> None:
    assert Desk().name() == ("", False)


def test_names() -> None:
    assert {"tidal"} <= names_of(TIDAL) and "assistant" in names_of(ASSISTANT)
    assert "spotify" in names_of("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify")


def test_one_that_cannot_be_asked_does_not_hide_the_others() -> None:
    class Closing(Session):
        def get_playback_info(self) -> Any:
            raise OSError

    desk = Desk(Closing(ASSISTANT), Session(TIDAL))
    desk.sounds = {"tidal": True}
    assert desk.name() == (TIDAL, True)


def test_the_music_is_one_tap_away_while_something_else_plays() -> None:
    chrome, tidal = Session(CHROME), Session(TIDAL, 5)
    desk = Desk(chrome, tidal)
    desk.sounds = {"chrome": True, "tidal": False}
    assert desk.name() == (CHROME, True)
    assert desk.chooser.choose().other is tidal
    assert desk.chooser.go_back()
    assert (tidal.status, chrome.status) == (4, 5)
    desk.sounds = {"chrome": False, "tidal": True}
    assert desk.name() == (TIDAL, True)
    assert desk.chooser.choose().other is chrome  # and back again
    desk.name(700)
    assert desk.chooser.choose().other is None  # but not for ever


def test_nothing_is_paused_when_the_other_one_does_not_play() -> None:
    chrome, tidal = Session(CHROME), Session(TIDAL, 5)
    tidal.takes = False
    desk = Desk(chrome, tidal)
    desk.sounds = {"chrome": True}
    desk.name()
    assert not desk.chooser.go_back() and chrome.status == 4
    desk.sessions = [chrome]
    desk.name()
    assert desk.chooser.choose().other is None and not desk.chooser.go_back()


def test_what_a_player_is_called() -> None:
    assert [
        label_of(n) for n in (TIDAL, CHROME, ASSISTANT, "msedge.exe", FIREFOX, APPLE, ZUNE)
    ] == [
        "TIDAL",
        "Chrome",
        "Assistant",
        "Edge",
        "Firefox",
        "Apple Music",
        "Media Player",
    ]
    assert "applemusic" in names_of(APPLE)


def test_a_music_player_that_never_played_does_not_take_the_place_of_what_did() -> None:
    chrome, tidal, spotify = Session(CHROME), Session(TIDAL, 5), Session("Spotify.exe", 5)
    desk = Desk(chrome, tidal, spotify)
    desk.sounds = {"chrome": True}
    desk.name()
    chrome.status, tidal.status = 5, 4
    desk.sounds = {"tidal": True}
    assert desk.name() == (TIDAL, True)
    assert desk.chooser.choose().other is chrome


def test_a_player_that_does_not_answer_the_pause_holds_up_nothing() -> None:
    class Hangs(Session):
        def try_pause_async(self) -> Any:
            return SimpleNamespace(get=lambda: pytest.fail("waited for"))

    chrome, tidal = Hangs(CHROME), Session(TIDAL, 5)
    desk = Desk(chrome, tidal)
    desk.sounds = {"chrome": True}
    desk.name()
    assert desk.chooser.go_back() and tidal.status == 4


class RefusesPlay(Session):
    """While it plays, TIDAL tells Windows that Play is not available."""

    def try_play_async(self) -> Any:
        return SimpleNamespace(get=lambda: False)


def test_the_other_app_is_paused_when_the_music_never_stopped() -> None:
    chrome, tidal = Session(CHROME), RefusesPlay(TIDAL)
    desk = Desk(chrome, tidal)
    desk.sounds = {"chrome": True, "tidal": True}
    assert desk.name() == (CHROME, True)
    assert desk.chooser.choose().other is tidal
    assert desk.chooser.go_back()
    assert (tidal.status, chrome.status) == (4, 5)


def test_music_that_only_says_it_plays_does_not_pause_the_other_app() -> None:
    chrome, tidal = Session(CHROME), RefusesPlay(TIDAL)
    desk = Desk(chrome, tidal)
    desk.sounds = {"chrome": True, "tidal": False}
    desk.name()
    assert not desk.chooser.go_back() and chrome.status == 4


def test_the_music_is_still_offered_after_hours_and_after_a_restart() -> None:
    chrome, tidal = Session(CHROME), Session(TIDAL, 5)
    desk = Desk(chrome, tidal)
    desk.sounds = {"chrome": True}
    desk.name()
    desk.name(6 * 3600)
    assert desk.chooser.choose().other is tidal
    desk.sessions = [chrome]  # TIDAL is closed
    desk.name()
    assert desk.chooser.choose().other is None
    again = Session(TIDAL, 5)
    desk.sessions = [chrome, again]
    desk.name()
    assert desk.chooser.choose().other is again


def test_a_program_goes_by_its_own_name_and_those_that_started_it() -> None:
    running = {
        1: Proc(1, 0, 10, "explorer.exe", 0),
        2: Proc(2, 1, 20, "TIDAL.exe", 0),
        3: Proc(3, 2, 30, "Player.exe", 0),
        4: Proc(4, 3, 5, "old.exe", 0),  # older than 3, so 3 did not start it
    }
    assert family(3, running) == {"player", "tidal", "explorer"}
    assert family(4, running) == {"old"}
    assert family(9, running) == frozenset()
