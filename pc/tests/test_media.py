import threading
from types import SimpleNamespace
from typing import Any

import media
from players import Choice


class Answer:
    def __init__(self, value: Any) -> None:
        self.value = value

    def get(self) -> Any:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class Player:
    def __init__(self, value: Any) -> None:
        self.value = value
        self.asked: list[str] = []

    def __getattr__(self, name: str) -> Any:
        def call() -> Answer:
            self.asked.append(name)
            return Answer(self.value)

        return call


def test_the_players_own_answer_counts() -> None:
    for value in (True, False):
        player = Player(value)
        assert media.control("skip", lambda player=player: player) is value
        assert player.asked == ["try_skip_next_async"]


def test_no_player_or_a_failing_one_is_unknown() -> None:
    assert media.control("play", lambda: None) is None
    assert media.control("play", lambda: Player(OSError("gone"))) is None


def test_a_player_that_hangs_is_a_failure_and_no_key_follows(monkeypatch: Any) -> None:
    monkeypatch.setattr(media, "_ANSWER_WITHIN", 0.05)
    hang = threading.Event()
    assert media.control("play", lambda: hang.wait(5)) is False
    hang.set()


def test_the_watch_tells_only_changes_and_an_unreadable_player_is_nothing() -> None:
    song = media.Song(True, "Song", "Someone")
    answers: list[Any] = [media.Song(), song, song, OSError("gone"), OSError("gone"), song]
    told: list[media.Song] = []

    def look() -> media.Song:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    watch = media.PlayingWatch(told.append, look)
    for _ in range(6):
        watch.look()
    assert told == [song, media.Song(), song]


def test_a_song_without_details_still_plays() -> None:
    class Quiet:
        def try_get_media_properties_async(self) -> Answer:
            return Answer(OSError("between songs"))

    other = SimpleNamespace(source_app_user_model_id="com.squirrel.TIDAL.TIDAL")
    assert media.now_on(lambda: Choice(Quiet(), True)) == media.Song(True)
    assert media.now_on(lambda: Choice(Quiet(), True, other=other)) == media.Song(
        True, other="TIDAL"
    )
    assert media.now_on(Choice) == media.Song()


def test_going_back_is_only_done_when_the_player_plays(monkeypatch: Any) -> None:
    def fails() -> bool:
        raise OSError

    assert media.go_back(lambda: True)
    assert not media.go_back(lambda: False) and not media.go_back(fails)
    monkeypatch.setattr(media, "_ANSWER_WITHIN", 0.05)
    hang = threading.Event()
    assert not media.go_back(lambda: hang.wait(5))
    hang.set()
