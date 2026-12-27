"""The four pages. Each reads the draft in `Draft` and changes it; nothing is saved here."""

from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config import HELD, KEYS, MAX_SOURCES, Limits, Source
from settings import look
from settings.store import NAME_LENGTH, Ai, Problem, Values, new_ai
from settings.widgets import (
    BoardPicture,
    Choices,
    Columns,
    Number,
    Panel,
    Pick,
    Slider,
    Switch,
    button,
    label,
    mark,
    note,
    rule,
)

# What people connect most: a button, what it does and the block it adds.
KINDS = (
    ("Ollama", Source("ollama", "Local model", "model", "", "http://127.0.0.1:11434", 11435)),
    ("LM Studio", Source("lmstudio", "LM Studio", "model", "", "http://127.0.0.1:1234", 1235)),
    ("llama.cpp", Source("llamacpp", "llama.cpp", "model", "", "http://127.0.0.1:8080", 8081)),
    ("Claude Code", Source("claude", "Claude")),
    ("Something else", Source("agent", "My AI")),
)


class Draft:
    """What the window shows now, and whom to tell when it changes."""

    def __init__(self, values: Values, at_sign_in: bool, changed: Callable[[], None]) -> None:
        self.values = self.saved = values
        self.at_sign_in = at_sign_in
        self._changed = changed

    def set(self, **fields: Any) -> None:
        self.values = replace(self.values, **fields)
        self._changed()

    def sign_in(self, on: bool) -> None:
        self.at_sign_in = on
        self._changed()


# ----- AIs -----


class AiCard(Panel):
    """One AI: a row to read, which opens into its settings."""

    def __init__(self, page: "AiPage", index: int, theme: look.Palette, open_: bool) -> None:
        super().__init__()
        self._page, self._index, self._theme = page, index, theme
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self.head = button("", lambda: None, "row")
        self.head.setCheckable(True)
        self.head.setChecked(open_)
        row = QHBoxLayout(self.head)
        row.setContentsMargins(20, 10, 20, 10)
        row.setSpacing(16)
        self._icon = QLabel()
        row.addWidget(self._icon)
        words = QVBoxLayout()
        words.setSpacing(0)
        self._name = label("", "name", 17, 700)
        self._line = label("", "note", 15)
        words.addWidget(self._name)
        words.addWidget(self._line)
        row.addLayout(words, 1)
        self._more = label("", "note", 15, 600)
        row.addWidget(self._more)
        for part in (self._icon, self._name, self._line, self._more):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.box.addWidget(self.head)
        self.fields: dict[str, QWidget] = {}
        self._errors: dict[str, QLabel] = {}
        self._body = self._editor()
        self.box.addWidget(self._body)
        self.head.toggled.connect(self._opened)
        self._opened(open_)
        self.refresh(None)

    @property
    def source(self) -> Source:
        return self._page.draft.values.ais[self._index].source

    def _opened(self, on: bool) -> None:
        self._body.setVisible(on)
        self._more.setText("Close" if on else "Edit")
        mark(self, "open", on)
        if on:
            self._page.opened(self._index)
        elif self._page.open == self._index:
            self._page.open = -1

    def refresh(self, problem: Problem | None) -> None:
        source = self.source
        self._icon.setPixmap(look.icon(source.icon, self._theme.text).pixmap(QSize(28, 28)))
        self._name.setText(source.name.strip() or "No name")
        if problem:
            self._line.setText(problem.words)
        elif source.server:
            self._line.setText(f"Watches {source.server.removeprefix('http://')}")
        else:
            self._line.setText("Reports by itself")
        mark(self._line, "role", "error" if problem else "note")
        self.head.setAccessibleName(f"{source.name}, {self._line.text()}")
        for name, error in self._errors.items():
            wrong = problem is not None and problem.where == name
            error.setVisible(wrong)
            mark(self.fields[name], "wrong", wrong)
            if problem and wrong:
                error.setText(problem.words)
        self._report.setText(
            f'Programs send {{"id": "{source.id}", "state": "working"}} to '
            f"http://127.0.0.1:{self._page.draft.values.port}/ai. The other states and "
            "ready-made examples are in docs\\AI.md, in the kekcd folder."
        )

    def _set(self, **fields: Any) -> None:
        ais = list(self._page.draft.values.ais)
        ai = ais[self._index]
        ais[self._index] = replace(ai, source=replace(ai.source, **fields))
        self._page.draft.set(ais=tuple(ais))

    def _editor(self) -> QWidget:
        source = self.source
        body = QWidget()
        self._grid = grid = QGridLayout(body)
        grid.setContentsMargins(20, 4, 20, 20)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, 84)
        grid.setColumnStretch(1, 1)
        self._rows = 0

        name = self._text("name", source.name)
        name.setMaxLength(max(NAME_LENGTH, len(source.name)))
        self._field("Name", name, "name")
        self._field("Icon", self._icons(source.icon))
        self._field(
            "Connection",
            Choices(("Watch a server", "It reports itself"), 0 if source.server else 1, self._way),
        )
        server = self._text("server", source.server)
        server.setPlaceholderText("http://127.0.0.1:11434")
        port = Number(
            source.listen or 11435, 1024, 65535, lambda v: self._set(listen=int(v)), "Its port here"
        )
        self.fields["listen"] = port
        self._watching = [
            self._field("Its address", server, "server"),
            self._field("New port", port, "listen"),
            self._field(
                "", note("Point your chat program at this port instead of the server's own.")
            ),
        ]
        self._report = note("")
        self._report.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._reporting = [
            self._field("ID", self._text("id", source.id), "id"),
            self._field("", self._report),
        ]
        url = self._text("url", source.url)
        url.setPlaceholderText("http://localhost:3000")
        self._field("A tap opens", url, "url")
        self._field("", note("Optional: a web page that opens on the PC."))
        self._show_way(bool(source.server))
        remove = button("Remove", lambda: self._page.remove(self._index))
        remove.setAccessibleName(f"Remove {source.name}")
        grid.addWidget(remove, self._rows, 1, Qt.AlignmentFlag.AlignLeft)
        return body

    def _text(self, field: str, value: str) -> QLineEdit:
        edit = QLineEdit(value)
        edit.setAccessibleName(field)
        edit.textEdited.connect(lambda text: self._set(**{field: text.strip()}))
        self.fields[field] = edit
        return edit

    def _field(self, name: str, widget: QWidget, error: str = "") -> list[QWidget]:
        """One row, with room below for what is wrong. Returns its widgets."""
        parts = [widget]
        if name:
            words = label(name, "note", 15)
            words.setMinimumHeight(40)
            self._grid.addWidget(words, self._rows, 0, Qt.AlignmentFlag.AlignTop)
            parts.append(words)
        fixed = isinstance(widget, Number)
        where = Qt.AlignmentFlag.AlignLeft if fixed else Qt.AlignmentFlag(0)
        self._grid.addWidget(widget, self._rows, 1, where)
        self._rows += 1
        if error:
            self._errors[error] = note("", "error")
            self._errors[error].hide()
            self._grid.addWidget(self._errors[error], self._rows, 1)
            self._rows += 1
        return parts

    def _icons(self, chosen: str) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        group = QButtonGroup(holder)
        for place, name in enumerate(look.ICON_PATHS):
            choice = button("", partial(self._set, icon=name), "icon")
            choice.setCheckable(True)
            choice.setChecked(name == chosen)
            choice.setIcon(look.icon(name, self._theme.text, 22))
            choice.setIconSize(QSize(22, 22))
            choice.setAccessibleName(f"Icon {name}")
            group.addButton(choice)
            grid.addWidget(choice, place // 8, place % 8)
        grid.setColumnStretch(8, 1)
        return holder

    def _way(self, index: int) -> None:
        if index == 0 and not self.source.server:
            usual = new_ai(self._page.draft.values, KINDS[0][1]).source
            server, port = self.fields["server"], self.fields["listen"]
            assert isinstance(server, QLineEdit) and isinstance(port, Number)
            address = server.text().strip() or usual.server
            server.setText(address)
            port.setValue(usual.listen)
            self._set(server=address, listen=usual.listen)
        elif index == 1:
            self._set(server="", listen=0)
        self._show_way(index == 0)

    def _show_way(self, watching: bool) -> None:
        for parts, shown in ((self._watching, watching), (self._reporting, not watching)):
            for row in parts:
                for part in row:
                    part.setVisible(shown)


class AiPage(Columns):
    def __init__(
        self, draft: Draft, theme: look.Palette, open_: int, rebuild: Callable[[int], None]
    ):
        super().__init__()
        self.draft, self._rebuild, self.open = draft, rebuild, open_
        self.cards: list[AiCard] = []
        self.cards = [AiCard(self, i, theme, i == open_) for i in range(len(draft.values.ais))]
        left: list[QWidget] = list(self.cards)
        if not left:
            empty = Panel("No AI yet", "Choose one to add. The AI page on the board is empty now.")
            left.append(empty)
        add = Panel("Add an AI", "Pick what you use. You can change everything about it after.")
        self.add_buttons = []
        for name, source in KINDS:
            choice = button(name, partial(self._add, source))
            choice.setEnabled(len(self.cards) < MAX_SOURCES)
            self.add_buttons.append(choice)
            add.box.addWidget(choice)
        values = draft.values
        timing = Panel("Timing")
        timing.box.addLayout(
            _number(
                "Output is ready after",
                "Seconds without a new request. An agent that makes many calls gives one flag.",
                Number(values.settle, 0, 600, lambda v: draft.set(settle=v), "Seconds", 1),
            )
        )
        timing.box.addWidget(rule())
        timing.box.addLayout(
            _number(
                "Show “Not sure” after",
                "Minutes without a word from an AI at work. 0 switches this off.",
                Number(
                    values.unsure_after,
                    0,
                    10_000,
                    lambda v: draft.set(unsure_after=v),
                    "Minutes",
                ),
            )
        )
        timing.box.addWidget(rule())
        timing.box.addLayout(
            _number(
                "Port for reports",
                "On this PC only. Change it if another program uses it.",
                Number(values.port, 1024, 65535, lambda v: draft.set(port=int(v)), "Port"),
            )
        )
        self.fill(
            "Your AIs",
            "The board shows one flag for each: working, ready, needs you or stopped. "
            "Never what they say.",
            left,
            [add, timing],
        )

    def refresh(self, problem: Problem | None) -> None:
        if len(self.cards) != len(self.draft.values.ais):
            return  # one was added or removed, and a new page comes next
        for index, card in enumerate(self.cards):
            card.refresh(problem if problem and problem.ai == index else None)

    def opened(self, index: int) -> None:
        self.open = index
        for other, card in enumerate(self.cards):
            if other != index:
                card.head.setChecked(False)

    def _add(self, source: Source) -> None:
        values = self.draft.values
        self.draft.set(ais=(*values.ais, new_ai(values, source)))
        self._rebuild(len(values.ais))

    def remove(self, index: int) -> None:
        ais: tuple[Ai, ...] = self.draft.values.ais
        self.draft.set(ais=ais[:index] + ais[index + 1 :])
        self._rebuild(-1)


def _number(name: str, words: str, field: Number) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(16)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(label(name, "name", 16, 600))
    text.addWidget(note(words))
    row.addLayout(text, 1)
    row.addWidget(field, 0, Qt.AlignmentFlag.AlignTop)
    return row


# ----- Board -----

_SHOWN = {"pageup": "Page up", "pagedown": "Page down", "esc": "Esc"}


class BoardPage(Columns):
    def __init__(self, draft: Draft) -> None:
        super().__init__()
        self._draft = draft
        values = draft.values
        home = Panel("Home", "The key with the keyboard presses a shortcut of your choice.")
        self.home = BoardPicture("home.png")
        self.home.outlined = QRectF(6, 106, 74, 42)  # homeRect(0) in app.h
        home.box.addWidget(self.home)
        parts = [part.strip().lower() for part in values.hotkey.split("+")]
        row = QHBoxLayout()
        row.setSpacing(8)
        self.held: dict[str, QPushButton] = {}
        for name in HELD:
            choice = button(name.title(), self._shortcut, "choice")
            choice.setCheckable(True)
            choice.setChecked(name in parts[:-1])
            self.held[name] = choice
            row.addWidget(choice, 1)
        home.box.addLayout(row)
        self.key = Pick()
        self.key.setAccessibleName("Key")
        self.key.addItem("No shortcut", "")
        for name in sorted(KEYS, key=lambda name: (len(name) > 1, name[:1] == "f", 0)):
            self.key.addItem(_SHOWN.get(name, name.title()), name)
        self.key.setCurrentIndex(max(0, self.key.findData(parts[-1])))
        self.key.currentIndexChanged.connect(self._shortcut)
        home.box.addWidget(self.key)

        buttons = Panel("Buttons")
        self.buttons = BoardPicture("buttons.png")
        buttons.box.addWidget(self.buttons)
        self.song = Switch("Show the song and artist", values.song, self._song)
        buttons.box.addWidget(self.song)
        buttons.box.addWidget(
            note("In a browser that can be the title of a video. Anyone at your desk can read it.")
        )
        stand = Panel("Stand")
        self.flip = Switch("USB plug on the left", bool(values.flip), self._flip)
        stand.box.addWidget(self.flip)
        stand.box.addWidget(note("Turns the picture around, for a stand that needs it that way."))
        self._draw()
        self.fill("Board", "What the display shows and does.", [home], [buttons, stand])

    def _shortcut(self) -> None:
        key = self.key.currentData()
        held = [name for name, choice in self.held.items() if choice.isChecked()]
        self._draft.set(hotkey="+".join([*held, key]) if key else "")
        self._draw()

    def _song(self, on: bool) -> None:
        self._draft.set(song=on)
        self._draw()

    def _flip(self, on: bool) -> None:
        # Without a line for it in the file, the board keeps what it has: off goes back to that.
        self._draft.set(flip=None if not on and self._draft.saved.flip is None else on)
        self._draw()

    def _draw(self) -> None:
        values = self._draft.values
        for choice in self.held.values():
            choice.setEnabled(bool(self.key.currentData()))
        self.buttons.song_hidden = not values.song
        for picture in (self.home, self.buttons):
            picture.usb_left = bool(values.flip)
            picture.update()


# ----- PC -----


class PcPage(Columns):
    def __init__(self, draft: Draft, found: list[str], rebuild: Callable[[], None]) -> None:
        super().__init__()
        self._draft, self._rebuild = draft, rebuild
        values = draft.values
        start = Panel("Start")
        self.sign_in = Switch("Start when I sign in", draft.at_sign_in, draft.sign_in)
        start.box.addWidget(self.sign_in)
        start.box.addWidget(note("It has no window, and starts again by itself if it crashes."))

        drives = Panel("Drives on the More page")
        self._drives = sorted({*found, *values.disks})
        self.every = Switch("Every drive", not values.disks, self._every)
        drives.box.addWidget(self.every)
        self.drives: dict[str, QPushButton] = {}
        grid = QGridLayout()
        grid.setSpacing(8)
        for place, letter in enumerate(self._drives):
            choice = button(f"{letter}:", self._some, "choice")
            choice.setCheckable(True)
            choice.setChecked(not values.disks or letter in values.disks)
            choice.setEnabled(bool(values.disks))
            self.drives[letter] = choice
            grid.addWidget(choice, place // 6, place % 6)
        drives.box.addLayout(grid)

        heavy = Panel(
            "Heavy programs",
            "Your own background work, by program or Python script name. Everything that runs is "
            "counted anyway: a name here also counts what it starts, and its memory. Never list "
            "a game.",
        )
        for name in values.heavy:
            row = QHBoxLayout()
            row.addWidget(label(name, "name", 16, 600), 1)
            remove = button("Remove", partial(self._remove, name), "plain")
            remove.setAccessibleName(f"Remove {name}")
            row.addWidget(remove)
            heavy.box.addLayout(row)
            heavy.box.addWidget(rule())
        row = QHBoxLayout()
        row.setSpacing(8)
        self.name = QLineEdit()
        self.name.setPlaceholderText("blender.exe")
        self.name.setAccessibleName("Program to add")
        self.name.returnPressed.connect(self._add)
        row.addWidget(self.name, 1)
        self.add = button("Add", self._add)
        row.addWidget(self.add)
        heavy.box.addLayout(row)
        self.fill("PC", "What the program on this PC looks at.", [start, drives], [heavy])

    def _every(self, on: bool) -> None:
        for choice in self.drives.values():
            choice.setEnabled(not on)
            choice.setChecked(True)
        self._draft.set(disks=() if on else tuple(self._drives))

    def _some(self) -> None:
        chosen = tuple(letter for letter, choice in self.drives.items() if choice.isChecked())
        if chosen:
            self._draft.set(disks=chosen)
        else:  # none would mean all of them to the PC program
            self.every.setChecked(True)

    def _add(self) -> None:
        name = self.name.text().strip()
        heavy = self._draft.values.heavy
        if name and name.lower() not in (known.lower() for known in heavy):
            self._draft.set(heavy=(*heavy, name))
            self._rebuild()

    def _remove(self, name: str) -> None:
        self._draft.set(heavy=tuple(n for n in self._draft.values.heavy if n != name))
        self._rebuild()


# ----- Gaming -----


LOSS = "At 20% a game would lose about one frame in five."


class GamingPage(Columns):
    def __init__(self, draft: Draft) -> None:
        super().__init__()
        limits = draft.values.limits

        def change(name: str) -> Callable[[float], None]:
            return lambda value: draft.set(limits=replace(draft.values.limits, **{name: value}))

        use = Panel("Everything else together may use")
        free = Panel("Keep free for a game")
        self.sliders: dict[str, Slider] = {}
        half_gb = (0.5, 24, 0.5)
        for panel, field, name, words, steps, unit in (
            (use, "graphics_percent", "Graphics card", LOSS, (1, 100, 1), "%"),
            (use, "processor_percent", "Processor", "Of all its cores together.", (1, 100, 1), "%"),
            (free, "game_graphics_gb", "Graphics memory", "About 7 GB at 1440p.", half_gb, " GB"),
            (free, "game_memory_gb", "Memory", "What the game itself takes.", half_gb, " GB"),
        ):  # fmt: skip
            slider = Slider(name, words, getattr(limits, field), steps, unit, change(field))
            self.sliders[field] = slider
            panel.box.addWidget(slider)
        learn = Panel(
            "It learns from you",
            "Tap the block on the board after a game and say “It ran fine” or “It lagged”. That "
            "moves these limits further, on top of what you set here. Reset, on the board, takes "
            "it back.",
        )
        usual = button("Use the usual limits", lambda: self._usual(Limits()))
        learn.box.addWidget(usual, 0, Qt.AlignmentFlag.AlignLeft)
        self.fill(
            "Gaming",
            "The block at the bottom right of the board is green while a game would run well, and "
            "yellow while other programs take more than this.",
            [use],
            [free, learn],
        )

    def _usual(self, limits: Limits) -> None:
        for field, slider in self.sliders.items():
            slider.set(getattr(limits, field))
