"""What the settings window reads from config.toml and how it writes it back.

Only what was changed is written, so comments, order and everything else in the file stay. What
would be written is read again first, by the same code as the PC program, and must mean exactly
what the window shows; otherwise nothing is written.
"""

import contextlib
import os
import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import Array

from config import MAX_SOURCES, Config, ConfigError, Limits, Source, parse

_HEADER = re.compile(r"\s*\[\[\s*ai\s*\.\s*source\s*\]\]")
_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
NAME_LENGTH = 24  # as much as the board shows


@dataclass(frozen=True)
class Ai:
    source: Source
    was: int = -1  # its place in the file, -1 for a new one


@dataclass(frozen=True)
class Values:
    ais: tuple[Ai, ...] = ()
    port: int = Config.port
    settle: float = Config.settle
    unsure_after: float = Config.unsure_after
    disks: tuple[str, ...] = ()
    heavy: tuple[str, ...] = ()
    limits: Limits = field(default_factory=Limits)
    hotkey: str = "win+d"
    song: bool = True
    flip: bool | None = None


@dataclass(frozen=True)
class Problem:
    where: str  # a field's name, "port" or "ai"
    words: str
    ai: int = -1  # its index in Values.ais


class ChangedElsewhere(Exception):
    """config.toml is not the file that was read any more."""


class Store:
    def __init__(self, path: Path, backup: Path) -> None:
        self.path = path
        self._backup = backup
        self._read: bytes | None = None

    def load(self) -> Values:
        """Raises ConfigError with what is wrong in the file."""
        try:
            self._read = self._bytes()
            text = _text(self._read)
            data = tomllib.loads(text)
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise ConfigError(f"config.toml cannot be read: {error}") from None
        return _values(data)

    def save(self, new: Values) -> Values:
        """Writes what differs and returns what the file says now.

        Raises ChangedElsewhere, ConfigError or OSError, and then the file is as it was."""
        before = self._bytes()
        if before != self._read:
            raise ChangedElsewhere
        text = _text(before)
        old = _values(tomllib.loads(text))
        changed = text
        result = None
        with contextlib.suppress(tomllib.TOMLDecodeError, TOMLKitError):
            changed = _write_ais(_write_plain(text, old, new), old, new)
            with contextlib.suppress(ConfigError):
                result = _values(tomllib.loads(changed))
        if result is None or _meaning(result) != _meaning(new):
            raise ConfigError(
                "config.toml is written in a way that this window cannot change. Nothing was "
                "saved. Change it in a text editor instead"
            )
        if changed == text:
            return result
        if b"\r\n" in (before or b""):
            changed = changed.replace("\n", "\r\n")
        after = changed.encode("utf-8")
        if before is not None:
            self._backup.parent.mkdir(exist_ok=True)
            self._backup.write_bytes(before)
        fresh = self.path.with_suffix(".toml.new")
        fresh.write_bytes(after)
        os.replace(fresh, self.path)
        self._read = after
        return result

    def _bytes(self) -> bytes | None:
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None


def problem(values: Values) -> Problem | None:
    """The first thing that config.py would refuse, in words for the window."""
    ids: set[str] = set()
    ports = {values.port}
    if len(values.ais) > MAX_SOURCES:
        return Problem("ai", f"The board has room for {MAX_SOURCES} AIs.")
    if not _port(values.port):
        return Problem("port", "A port is a number from 1024 to 65535.")
    for index, ai in enumerate(values.ais):
        source = ai.source

        def wrong(where: str, words: str, index: int = index) -> Problem:
            return Problem(where, words, index)

        if not source.name.strip():
            return wrong("name", "Give it a name for the board.")
        if not _ID.fullmatch(source.id):
            return wrong("id", "Use 1 to 32 letters, digits, - or _.")
        if source.id in ids:
            return wrong("id", "Another AI has this ID already.")
        ids.add(source.id)
        if source.url and not _address(source.url, ("http", "https")):
            return wrong("url", "A page starts with http:// or https://.")
        if not source.server and not source.listen:
            continue
        parts = _address(source.server, ("http",))
        if not parts or parts.path not in ("", "/") or parts.query:
            return wrong("server", "Write it as http://address:port, with nothing after it.")
        if not _port(source.listen):
            return wrong("listen", "A port is a number from 1024 to 65535.")
        if parts.hostname in ("127.0.0.1", "localhost") and parts.port == source.listen:
            return wrong("listen", "Choose another port than the server's own.")
        if source.listen in ports:
            return wrong("listen", "This port is in use by another AI or for reports.")
        ports.add(source.listen)
    return None


def new_ai(values: Values, source: Source) -> Ai:
    """With an ID and a port that no other AI has."""
    ids = {ai.source.id for ai in values.ais}
    ports = {values.port, *(ai.source.listen for ai in values.ais)}
    name, number = source.id, 2
    while source.id in ids:
        source = replace(source, id=f"{name}-{number}")
        number += 1
    while source.listen and source.listen in ports:
        source = replace(source, listen=source.listen + 1)
    return Ai(source)


def _port(value: int) -> bool:
    return 1024 <= value <= 65535


def _address(value: str, schemes: Sequence[str]) -> Any:
    try:
        parts = urlsplit(value)
        return parts if parts.scheme in schemes and parts.hostname and parts.port != 0 else None
    except ValueError:
        return None


def _text(data: bytes | None) -> str:
    # utf-8-sig, because Notepad and PowerShell may put a mark in front
    return (data or b"").decode("utf-8-sig").replace("\r\n", "\n")


def _values(data: dict[str, Any]) -> Values:
    config = parse(data)
    return Values(
        tuple(Ai(source, index) for index, source in enumerate(config.sources)),
        config.port,
        config.settle,
        config.unsure_after,
        config.disks,
        config.heavy,
        config.limits,
        data.get("board", {}).get("hotkey", "win+d"),
        config.song,
        config.flip,
    )


def _meaning(values: Values) -> Values:
    ais = tuple(Ai(replace(ai.source, name=ai.source.name.strip())) for ai in values.ais)
    return replace(values, ais=ais)


def _write_plain(text: str, old: Values, new: Values) -> str:
    """Everything but the AIs. The tables are added when they are not there."""
    document = tomlkit.parse(text)
    pairs: list[tuple[str, str, Any, Any]] = [
        ("ai", "port", old.port, new.port),
        ("ai", "settle_seconds", old.settle, new.settle),
        ("ai", "unsure_after_minutes", old.unsure_after, new.unsure_after),
        ("pc", "disks", old.disks, new.disks),
        ("pc", "heavy_programs", old.heavy, new.heavy),
        ("board", "hotkey", old.hotkey, new.hotkey),
        ("board", "song", old.song, new.song),
        ("board", "flip", old.flip, new.flip),
    ]
    for name in Limits.__dataclass_fields__:
        pairs.append(("game", name, getattr(old.limits, name), getattr(new.limits, name)))
    wrote = False
    for table, key, before, after in pairs:
        if before == after:
            continue
        wrote = True
        if table not in document:
            document[table] = tomlkit.table()
        section: Any = document[table]
        if after is None:
            del section[key]
        else:
            _put(section, key, _plain(after))
    return tomlkit.dumps(document) if wrote else text


def _put(section: Any, key: str, value: Any) -> None:
    """A list that is there already is changed item by item, which keeps the comments in it."""
    there = section.get(key)
    if isinstance(value, list) and isinstance(there, Array):
        for item in [item for item in there if item not in value]:
            there.remove(item)
        for item in value:
            if item not in there:
                there.append(item)
        if list(there) == value:
            return
    section[key] = value


def _plain(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return list(value) if isinstance(value, tuple) else value


def _blocks(lines: list[str]) -> list[tuple[int, int]]:
    """First line and end of each [[ai.source]], without the comments that follow it."""
    found = []
    for first, line in enumerate(lines):
        if not _HEADER.match(line):
            continue
        end = first + 1
        while end < len(lines) and not lines[end].lstrip().startswith("["):
            end += 1
        while end > first + 1 and lines[end - 1].lstrip()[:1] in ("", "#"):
            end -= 1
        found.append((first, end))
    return found


def _write_ais(text: str, old: Values, new: Values) -> str:
    kept = {ai.was: ai.source for ai in new.ais if ai.was >= 0}
    added = [ai.source for ai in new.ais if ai.was < 0]
    changed = [i for i, ai in enumerate(old.ais) if kept.get(i) != ai.source]
    if not changed and not added:
        return text
    lines = _lines(text)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    blocks = _blocks(lines)
    if len(blocks) != len(old.ais):  # written another way, such as source = [{...}]
        raise ConfigError(
            "The AIs in config.toml are not each under their own [[ai.source]], so this window "
            "cannot change them. Nothing was saved"
        )
    at = blocks[-1][1] if blocks else len(lines)
    extra = [line for source in added for line in ("\n", "[[ai.source]]\n", *_entry("", source))]
    lines[at:at] = extra
    for index in reversed(changed):
        first, end = blocks[index]
        source = kept.get(index)
        if source is None:
            del lines[first:end]
        else:
            lines[first + 1 : end] = _entry("".join(lines[first + 1 : end]), source)
    return "".join(lines)


def _entry(text: str, source: Source) -> list[str]:
    """The lines below [[ai.source]], changed where they differ."""
    table: Any = tomlkit.parse(text)
    wanted = {
        "id": (source.id, ""),
        "name": (source.name.strip(), source.id),
        "icon": (source.icon, "ai"),
        "url": (source.url, ""),
        "server": (source.server, ""),
        "listen": (source.listen, 0),
    }
    for key, (value, unsaid) in wanted.items():
        if value == table.get(key, unsaid):
            continue
        if key in table and value in ("", 0):
            del table[key]
        else:
            table[key] = value
    return _lines(tomlkit.dumps(table))


def _lines(text: str) -> list[str]:
    # not splitlines(), which also splits at characters that may stand inside a name
    return re.findall(r"[^\n]*\n|[^\n]+", text)
