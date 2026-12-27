"""Starts the settings window: pythonw <this folder>. `.\\kekcd settings` does that."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from paths import CONFIG, DATA  # noqa: E402
from settings import look, taskbar  # noqa: E402
from settings.service import Service  # noqa: E402
from settings.store import Store  # noqa: E402
from settings.window import Window  # noqa: E402


def main() -> int:
    if "--shortcut" in sys.argv:
        taskbar.make_shortcut()
        return 0
    if taskbar.show_open_window():
        return 0
    taskbar.name_process()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("kekcd settings")
    app.setWindowIcon(QIcon(str(look.IMAGES / "kekcd.ico")))
    window = Window(Store(CONFIG, DATA / "config.before.toml"), Service(), DATA / "settings.json")
    taskbar.name_window(int(window.winId()))
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
