"""The settings window: the app's own top bar, a page at a time, and saving at the bottom."""

import json
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import ConfigError
from pc_info import fixed_disks
from settings import chrome, look
from settings.pages import AiPage, BoardPage, Draft, GamingPage, PcPage
from settings.service import Service
from settings.store import ChangedElsewhere, Store, Values, problem
from settings.widgets import Columns, Panel, button, label, mark, note

PAGES = ("AIs", "Board", "PC", "Gaming")


class Window(QWidget):
    _done = Signal(str)  # what went wrong, or nothing
    _found = Signal(bool)  # whether it starts at sign-in

    def __init__(
        self,
        store: Store,
        service: Service,
        memory: Path,
        drives: Callable[[], list[str]] = fixed_disks,
    ) -> None:
        super().__init__()
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle("kekcd settings")
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # so nothing starts out chosen
        self.setMinimumSize(QSize(700, 480))
        self.resize(1080, 760)
        self._store, self._service, self._memory = store, service, memory
        self._drives = drives()
        self._theme = look.THEMES.get(self._remembered(), look.DARK)
        self._saved: Values | None = None  # None: the file cannot be read
        self._saved_sign_in = self._asked = False
        self._broken = ""
        self._busy = self._leaving = self._elsewhere = False
        self._closing = False  # close when the command at work is done
        self._owed = False  # saved, but the restart failed
        self._then = ""  # what to say when the command at work is done
        self._said = ""  # the last result, until something changes
        self._failed = False
        self.draft = Draft(Values(), False, self._changed)
        self.pages: list[Columns] = []

        look.apply(_app(), self._theme)  # fonts first: the bars below are made once
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        header = self._header()
        box.addWidget(header)
        self.stack = QStackedWidget()
        box.addWidget(self.stack, 1)
        box.addWidget(self._footer())
        self.chrome = chrome.attach(self, header)

        self._done.connect(self._finished)
        self._found.connect(self._sign_in_found)
        self._watch = QTimer(self)
        self._watch.setInterval(2000)
        self._watch.timeout.connect(self._refresh)
        self._watch.start()
        self.read()
        threading.Thread(target=self._look_up_sign_in, daemon=True).start()

    # ----- the parts that stay -----

    def _header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(64)
        row = QHBoxLayout(header)
        row.setContentsMargins(24, 0, 12, 0)
        row.setSpacing(4)
        picture = QLabel()
        picture.setPixmap(look.logo(28, self.devicePixelRatioF()))
        row.addWidget(picture)
        row.addSpacing(6)
        row.addWidget(label("kekcd", "title", 24, 800))
        row.addSpacing(20)
        self.tabs = QButtonGroup(self)
        for index, name in enumerate(PAGES):
            tab = button(name, lambda: None, "tab")
            tab.setCheckable(True)
            self.tabs.addButton(tab, index)
            row.addWidget(tab)
        self.tabs.button(0).setChecked(True)
        self.tabs.idClicked.connect(self._turn)
        row.addStretch(1)
        self.theme_button = button(self._other_theme(), self._switch_theme, "plain")
        row.addWidget(self.theme_button)
        return header

    def _footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("footer")
        footer.setMinimumHeight(72)
        row = QHBoxLayout(footer)
        row.setContentsMargins(24, 12, 24, 12)
        row.setSpacing(12)
        self.status = note("")
        row.addWidget(self.status, 1)
        self.start = button("Start kekcd", self._start)
        self.undo = button("Undo changes", self._undo)
        self.save = button("Save", self._save, "primary")
        for part in (self.start, self.undo, self.save):
            row.addWidget(part)
        return footer

    # ----- reading and showing -----

    def read(self) -> None:
        """Take what config.toml says now."""
        self._elsewhere, self._broken = False, ""
        try:
            self._saved = self._store.load()
        except ConfigError as error:
            self._saved, self._broken = None, str(error)
        self.draft.values = self.draft.saved = self._saved or Values()
        self._build()

    def _build(self, open_ai: int = -1, show: bool = False) -> None:
        """The pages again, from the draft: after undo, another theme or a longer list.

        ``open_ai`` is the AI whose settings are open, and ``show`` scrolls to it.
        """
        at = self.tabs.checkedId()
        scrolled = [page.verticalScrollBar().value() for page in self.pages]
        while self.stack.count():
            if old := self.stack.widget(0):
                self.stack.removeWidget(old)
                old.deleteLater()
        self.pages = []
        if self._saved is None:
            self.stack.addWidget(self._broken_page())
        else:
            self.pages = [
                AiPage(self.draft, self._theme, open_ai, lambda i: self._later(i)),
                BoardPage(self.draft),
                PcPage(self.draft, self._drives, lambda: self._later(-1)),
                GamingPage(self.draft),
            ]
            for page in self.pages:
                self.stack.addWidget(page)
            self.stack.setCurrentIndex(at)
            # once the layout knows how tall the pages are
            QTimer.singleShot(0, self, lambda: self._scroll_back(scrolled, open_ai if show else -1))
        for tab in self.tabs.buttons():
            tab.setEnabled(self._saved is not None)
        self._refresh()

    def _later(self, open_ai: int, show: bool = True) -> None:
        # The button that was pressed is on the page that goes, so let it finish first.
        QTimer.singleShot(0, self, lambda: self._build(open_ai, show))

    def _scroll_back(self, scrolled: list[int], open_ai: int) -> None:
        for page, value in zip(self.pages, scrolled, strict=False):
            page.verticalScrollBar().setValue(value)
        if open_ai >= 0 and self.pages:
            page = self.pages[0]
            assert isinstance(page, AiPage)
            page.ensureWidgetVisible(page.cards[open_ai], 0, 24)

    def _broken_page(self) -> Columns:
        page = Columns()
        panel = Panel("What is wrong", self._broken + ".")
        panel.box.addWidget(
            note(f"Correct it in a text editor, then read it again. The file is {self._store.path}")
        )
        row = QHBoxLayout()
        row.addWidget(button("Read it again", lambda: QTimer.singleShot(0, self, self.read)))
        row.addStretch(1)
        panel.box.addLayout(row)
        page.fill("config.toml has a mistake", "Nothing in it was changed.", [panel], [])
        return page

    def _turn(self, index: int) -> None:
        self.stack.setCurrentIndex(index)

    @property
    def dirty(self) -> bool:
        if self._saved is None:
            return False
        return self.draft.values != self._saved or self.draft.at_sign_in != self._saved_sign_in

    def _changed(self) -> None:
        self._said, self._failed, self._leaving = "", False, False
        self._refresh()

    def _refresh(self) -> None:
        running, dirty = self._service.running(), self.dirty
        wrong = problem(self.draft.values) if self._saved is not None else None
        if self.pages:
            page = self.pages[0]
            assert isinstance(page, AiPage)
            page.refresh(wrong)
        words, error = self._words(running, dirty, wrong.words if wrong else "")
        if wrong and wrong.ai >= 0 and not self._busy and not self._elsewhere:
            name = self.draft.values.ais[wrong.ai].source.name
            words = f"{name}: {words}" if name else words
        self.status.setText(words)
        mark(self.status, "role", "error" if error else "note")
        self.save.setText("Save and restart" if running else "Save")
        self.save.setEnabled(
            (dirty or self._owed) and not wrong and not self._busy and not self._elsewhere
        )
        self.undo.setText(
            "Read the file again"
            if self._elsewhere
            else ("Close without saving" if self._leaving else "Undo changes")
        )
        self.save.setVisible(self._saved is not None)
        self.undo.setVisible(dirty or self._elsewhere)
        self.undo.setEnabled(not self._busy)
        self.start.setVisible(not running and not dirty and self._saved is not None)
        self.start.setEnabled(not self._busy)

    def _words(self, running: bool, dirty: bool, wrong: str) -> tuple[str, bool]:
        if self._busy:
            return "One moment…", False
        if self._elsewhere:
            return "config.toml was changed outside this window, so nothing was saved.", True
        if self._said and (self._failed or not dirty):
            return self._said, self._failed
        if wrong:
            return wrong, True
        if self._leaving:
            return "Your changes are not saved.", False
        if dirty:
            return (
                "Not saved yet. The board goes blank for a few seconds while kekcd restarts."
                if running
                else "Not saved yet."
            ), False
        return ("kekcd is running." if running else "kekcd is not running."), False

    # ----- what the buttons do -----

    def _undo(self) -> None:
        if self._leaving and not self._elsewhere:
            self._saved = None  # nothing left to ask about
            self.close()
            return
        self.draft.at_sign_in = self._saved_sign_in
        self._said, self._failed, self._leaving = "", False, False
        QTimer.singleShot(0, self, self.read)

    def _save(self) -> None:
        self._leaving, self._then = False, "Saved."
        running = self._service.running()
        wrote = self.draft.values != self._saved
        try:
            self._saved = self._store.save(self.draft.values)
        except ChangedElsewhere:
            self._elsewhere = True
            self._refresh()
            return
        except (ConfigError, OSError) as error:
            self._said, self._failed = f"{error}.", True
            self._refresh()
            return
        self.draft.values = self.draft.saved = self._saved
        self._owed = running and (wrote or self._owed)
        if self.draft.at_sign_in != self._saved_sign_in:
            # this also restarts it when it runs
            self._command("autostart", "on" if self.draft.at_sign_in else "off")
        elif self._owed:
            self._then = "Saved, and kekcd was restarted."
            self._command("restart")
        else:
            self._finished("")

    def _start(self) -> None:
        self._then = ""
        self._command("start")

    def _command(self, *words: str) -> None:
        self._busy, self._asked = True, self.draft.at_sign_in
        self._refresh()
        threading.Thread(
            target=lambda: self._done.emit(self._service.command(*words)), daemon=True
        ).start()

    def _finished(self, wrong: str) -> None:
        was_busy, self._busy = self._busy, False
        if wrong:
            self._said, self._failed = f"That did not work: {wrong}", True
        elif self._saved is not None:
            if was_busy:
                self._saved_sign_in, self._owed = self._asked, False
            self._said, self._failed = self._then, False
        self._refresh()
        closing, self._closing = self._closing, False
        if closing and not wrong:
            self.close()

    def _look_up_sign_in(self) -> None:
        self._found.emit(self._service.at_sign_in())

    def _sign_in_found(self, on: bool) -> None:
        if self.draft.at_sign_in == self._saved_sign_in:  # not touched meanwhile
            self.draft.at_sign_in = self._saved_sign_in = on
            if self.pages:
                page = self.pages[2]
                assert isinstance(page, PcPage)
                page.sign_in.setChecked(on)

    # ----- the theme and closing -----

    def _switch_theme(self) -> None:
        self._theme = look.LIGHT if self._theme is look.DARK else look.DARK
        try:
            self._memory.parent.mkdir(exist_ok=True)
            self._memory.write_text(json.dumps({"theme": self._theme.name}), encoding="utf-8")
        except OSError:
            pass  # only the choice for next time
        look.apply(_app(), self._theme)
        chrome.tint(self, self._theme.bg, self._theme.line, self._theme is look.DARK)
        self.theme_button.setText(self._other_theme())
        page = self.pages[0] if self.pages else None
        # The icons are drawn in the theme's colour, so the pages are made again.
        self._later(page.open if isinstance(page, AiPage) else -1, False)

    def _other_theme(self) -> str:
        return "Light" if self._theme is look.DARK else "Dark"

    def _remembered(self) -> str:
        try:
            return str(json.loads(self._memory.read_text(encoding="utf-8"))["theme"])
        except (OSError, ValueError, KeyError, TypeError):
            return look.DARK.name

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.setFocus()
        chrome.tint(self, self._theme.bg, self._theme.line, self._theme is look.DARK)

    def closeEvent(self, event: QCloseEvent) -> None:
        if _app().isSavingSession():
            return
        if self._busy:  # it closes by itself, unless something went wrong
            self._closing = True
            event.ignore()
        elif self.dirty and not self._leaving:
            self._leaving = True  # a second try closes it
            self._said = ""
            self._refresh()
            event.ignore()


def _app() -> QApplication:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    return app
