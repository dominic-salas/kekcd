"""The settings window, drawn into memory only, with a pretend PC program."""

import ast
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QLocale
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from config import ICONS, load
from settings import chrome, look
from settings.pages import AiPage, BoardPage, GamingPage, PcPage
from settings.service import Service
from settings.store import Store
from settings.widgets import Number
from settings.window import Window

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = (ROOT / "config.example.toml").read_text(encoding="utf-8")


class FakeService(Service):
    def __init__(self) -> None:
        self.up, self.sign_in, self.wrong = True, False, ""
        self.commands: list[tuple[str, ...]] = []

    def running(self) -> bool:
        return self.up

    def at_sign_in(self) -> bool:
        return self.sign_in

    def command(self, *words: str) -> str:
        self.commands.append(words)
        return self.wrong


@pytest.fixture(scope="session")
def app() -> QApplication:
    found = QApplication.instance() or QApplication([])
    assert isinstance(found, QApplication)
    return found


Open = Callable[..., Window]


@pytest.fixture
def service() -> FakeService:
    return FakeService()


@pytest.fixture
def open_window(app: QApplication, tmp_path: Path, service: FakeService) -> Iterator[Open]:
    made = []

    def make(text: str = EXAMPLE) -> Window:
        path = tmp_path / "config.toml"
        path.write_text(text, encoding="utf-8")
        files = Store(path, tmp_path / "data" / "config.before.toml")
        window = Window(files, service, tmp_path / "data" / "s.json", lambda: ["C", "D"])
        window.show()
        made.append(window)
        settle(app)
        return window

    yield make
    for window in made:
        window._saved = None  # so that it does not ask
        window.close()
        window.deleteLater()
    settle(app)


def settle(app: QApplication) -> None:
    for _ in range(10):
        app.processEvents()
        time.sleep(0.005)


def wait(app: QApplication, done: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not done():
        assert time.monotonic() < end
        settle(app)


def write(field: object, text: str) -> None:
    assert isinstance(field, QLineEdit)
    field.setText(text)
    field.textEdited.emit(text)


def ais(window: Window) -> AiPage:
    page = window.pages[0]
    assert isinstance(page, AiPage)
    return page


def test_opening_changes_nothing(open_window: Open) -> None:
    window = open_window()
    for index in range(4):
        window.tabs.button(index).click()
    assert not window.dirty and not window.save.isEnabled()
    assert window._store.path.read_text(encoding="utf-8") == EXAMPLE


def test_a_change_is_saved_and_restarts_it(
    app: QApplication, open_window: Open, service: FakeService
) -> None:
    window = open_window()
    board = window.pages[1]
    assert isinstance(board, BoardPage)
    board.song.click()
    assert window.save.isEnabled() and window.save.text() == "Save and restart"
    window.save.click()
    wait(app, lambda: not window._busy)
    assert service.commands == [("restart",)]
    assert not load(window._store.path).song
    assert window.status.text() == "Saved, and kekcd was restarted." and not window.dirty


def test_saving_while_it_is_stopped_starts_nothing(open_window: Open, service: FakeService) -> None:
    service.up = False
    window = open_window()
    gaming = window.pages[3]
    assert isinstance(gaming, GamingPage)
    gaming.sliders["graphics_percent"].slider.setValue(30)
    window.save.click()
    assert load(window._store.path).limits.graphics_percent == 30
    assert service.commands == [] and window.status.text() == "Saved."


def test_an_ai_is_added_changed_and_removed(app: QApplication, open_window: Open) -> None:
    window = open_window()
    for number in range(5):
        ais(window).add_buttons[number].click()
        settle(app)
        assert window.save.isEnabled(), window.status.text()  # each one is valid as it is
    assert len(window.draft.values.ais) == 6
    card = ais(window).cards[-1]
    write(card.fields["name"], "")
    assert not window.save.isEnabled() and "name" in window.status.text()
    write(card.fields["name"], "Mine")
    assert window.save.isEnabled()
    ais(window).remove(0)
    settle(app)
    window.save.click()
    names = [source.name for source in load(window._store.path).sources]
    assert names == ["Local model", "LM Studio", "llama.cpp", "Claude", "Mine"]


def test_an_ai_can_switch_between_watching_and_reporting(open_window: Open) -> None:
    window = open_window()
    card = ais(window).cards[0]
    card._way(1)
    assert window.draft.values.ais[0].source.server == "" and window.save.isEnabled()
    card._way(0)
    assert window.draft.values.ais[0].source.server == "http://127.0.0.1:11434"
    assert not window.status.text().startswith("Local model:"), window.status.text()


@pytest.mark.parametrize("language", ["en_US", "de_DE", "fr_CA"])
def test_a_fraction_is_the_same_in_every_language(open_window: Open, language: str) -> None:
    usual = QLocale()
    QLocale.setDefault(QLocale(language))
    try:
        window = open_window("[ai]\nsettle_seconds = 2.5\n")
        fields = ais(window).findChildren(Number)
        (seconds,) = [field for field in fields if field.accessibleName() == "Seconds"]
        seconds.interpretText()  # as when the field is left again
        assert window.draft.values.settle == 2.5 and not window.dirty
        for typed in ("3.5", "3,5"):
            seconds.selectAll()
            QTest.keyClicks(seconds, typed)
            assert window.draft.values.settle == 3.5
            seconds.setValue(2.5)
    finally:
        QLocale.setDefault(usual)


def test_undo_goes_back_to_the_file(app: QApplication, open_window: Open) -> None:
    window = open_window()
    pc = window.pages[2]
    assert isinstance(pc, PcPage)
    pc.every.click()
    pc.drives["C"].click()
    assert window.draft.values.disks == ("D",)
    pc.drives["D"].click()  # none is the same as all
    assert window.draft.values.disks == () and pc.every.isChecked()
    pc.name.setText("render.py")
    pc.add.click()
    settle(app)
    assert window.dirty
    window.undo.click()
    settle(app)
    assert not window.dirty and "render.py" not in window.draft.values.heavy


def test_starting_at_sign_in(app: QApplication, open_window: Open, service: FakeService) -> None:
    service.sign_in = True
    window = open_window()
    pc = window.pages[2]
    assert isinstance(pc, PcPage)
    wait(app, pc.sign_in.isChecked)
    assert not window.dirty
    pc.sign_in.click()
    service.wrong = "no permission"
    window.save.click()
    wait(app, lambda: not window._busy)
    assert service.commands == [("autostart", "off")]
    assert "no permission" in window.status.text() and window.dirty
    service.wrong = ""
    window.save.click()
    wait(app, lambda: not window._busy)
    assert not window.dirty


def test_closing_asks_once_about_changes(open_window: Open) -> None:
    window = open_window()
    window.draft.set(song=False)
    window.close()
    assert window.isVisible() and window.undo.text() == "Close without saving"
    window.undo.click()
    assert not window.isVisible()
    assert load(window._store.path).song


def test_a_file_with_a_mistake_is_left_alone(open_window: Open) -> None:
    window = open_window('[ai]\nport = "x"\n')
    assert window.pages == [] and not window.save.isVisible()
    window._store.path.write_text("", encoding="utf-8")
    window.read()
    assert len(window.pages) == 4


def test_a_file_changed_elsewhere_is_not_overwritten(
    app: QApplication, open_window: Open, service: FakeService
) -> None:
    window = open_window()
    window.draft.set(song=False)
    window._store.path.write_text("[board]\nhotkey = 'f5'\n", encoding="utf-8")
    window.save.click()
    assert "outside" in window.status.text() and service.commands == []
    window.undo.click()
    settle(app)
    assert window.draft.values.hotkey == "f5" and not window.dirty


def test_reading_again_after_a_try_to_close(app: QApplication, open_window: Open) -> None:
    window = open_window()
    window.draft.set(song=False)
    window._store.path.write_text("", encoding="utf-8")
    window.save.click()
    window.close()
    window.undo.click()
    settle(app)
    assert window.isVisible() and not window.dirty


def test_changes_and_closing_during_a_restart(
    app: QApplication, open_window: Open, service: FakeService
) -> None:
    window = open_window()
    window.draft.set(song=False)
    service.wrong = "it does not stop"
    window.save.click()
    window.close()
    assert window.isVisible()
    wait(app, lambda: not window._busy)
    assert window.isVisible() and "does not stop" in window.status.text()
    service.wrong = ""
    assert window.save.isEnabled()  # to try once more
    window.save.click()
    window.draft.set(hotkey="f5")
    wait(app, lambda: not window._busy)
    assert service.commands == [("restart",)] * 2
    assert window.dirty and window.status.text().startswith("Not saved")
    window.save.click()
    window.close()
    wait(app, lambda: not window.isVisible())


def test_flip_goes_back_to_no_choice(open_window: Open) -> None:
    window = open_window()
    board = window.pages[1]
    assert isinstance(board, BoardPage)
    board.flip.click()
    assert window.draft.values.flip is True
    board.flip.click()
    assert not window.dirty


def test_a_closed_ai_stays_closed(open_window: Open) -> None:
    page = ais(open_window())
    page.cards[0].head.click()
    assert page.open == 0
    page.cards[0].head.click()
    assert page.open == -1


def test_what_went_wrong_is_told_in_full(tmp_path: Path) -> None:
    words = "It is not set up to run yet, " * 8
    (tmp_path / "commands.ps1").write_text(
        f"param($Command)\nif ($Command -eq 'restart') {{ throw '{words}' }}\n'fine'\n"
    )
    assert Service(tmp_path).command("restart") == words.strip()
    assert Service(tmp_path).command("start") == ""


def test_the_theme_is_remembered(app: QApplication, open_window: Open, tmp_path: Path) -> None:
    window = open_window()
    window.draft.set(song=False)
    window.theme_button.click()
    settle(app)
    assert json.loads((tmp_path / "data" / "s.json").read_text()) == {"theme": "light"}
    assert window.dirty  # what was not saved is still there
    assert open_window()._theme is look.LIGHT


def test_the_window_draws_its_own_bar(open_window: Open) -> None:
    window = open_window()
    bar = window.chrome
    assert bar
    middle = bar.buttons.maximize.mapTo(window, bar.buttons.maximize.rect().center())
    assert bar.region(middle.x(), middle.y()) == chrome.MAXIMIZE
    tab = window.tabs.button(1)
    middle = tab.mapTo(window, tab.rect().center())
    assert bar.region(middle.x(), middle.y()) == chrome.CLIENT
    assert bar.region(middle.x() + 400, 10) == chrome.CAPTION


def test_the_logo_is_there_in_both_sizes(app: QApplication) -> None:
    for scale in (1, 2):
        middle = look.logo(28, scale).toImage().pixelColor(2 * scale, 14 * scale)
        assert middle.alpha() == 255


def test_icons_are_those_of_the_board() -> None:
    assert set(look.ICON_PATHS) == set(ICONS)
    tree = ast.parse((ROOT / "firmware/tools/gen_assets.py").read_text(encoding="utf-8"))
    drawn = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)}
    for name, path in look.ICON_PATHS.items():
        assert path in drawn or path.removeprefix(look._CIRCLE) in drawn, name


def test_the_pc_program_never_loads_the_window() -> None:
    code = "import app, sys; print([m for m in sys.modules if m[:7] in ('PySide6', 'tomlkit')])"
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT / "pc",
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert done.stdout.strip() == "[]", done.stderr
