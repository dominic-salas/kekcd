"""Colours, fonts, icons and the style sheet of the settings window.

Neutral, dark by default with a matching light theme. Red marks only what is live or wrong.
"""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from paths import ROOT

IMAGES = Path(__file__).parent / "images"
FONTS = ROOT / "firmware" / "tools" / "fonts"
SANS, DISPLAY = "Sofia Sans", "Sofia Sans Condensed"


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    panel: str
    raised: str
    line: str
    strong: str
    field: str
    text: str
    body: str
    muted: str
    faint: str
    accent: str
    ok: str
    error: str


DARK = Palette(
    "dark", "#121212", "#1b1b1b", "#242424", "#2e2e2e", "#454545", "#777777",
    "#f2f2f0", "#d0d0cd", "#a3a3a0", "#8d8d8a", "#ff4d38", "#8fc48a", "#ef8773",
)  # fmt: skip
LIGHT = Palette(
    "light", "#f4f4f2", "#eaeae8", "#dfdfdc", "#d6d6d3", "#b5b5b1", "#80807c",
    "#161616", "#303030", "#575755", "#666663", "#c4230f", "#2b6f2a", "#a93226",
)  # fmt: skip
THEMES = {theme.name: theme for theme in (DARK, LIGHT)}

_CIRCLE = "M3 12a9 9 0 0 1 18 0a9 9 0 0 1-18 0"
# The board's own icons, by their name in config.toml. As ICONS in firmware/tools/gen_assets.py.
ICON_PATHS = {
    "ai": "M5 8h14v12H5zM12 8V3M9 3h6M9 12v3M15 12v3M2 12v4M22 12v4",
    "model": "M12 2l10 10-10 10L2 12zM12 8l4 4-4 4-4-4z",
    "app": "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
    "globe": _CIRCLE + "M3 12h18M12 3c-6 5-6 13 0 18M12 3c6 5 6 13 0 18",
    "server": "M3 4h18v7H3zM3 13h18v7H3zM7 7.5h2M7 16.5h2",
    "cube": "M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10",
    "film": "M3 4h18v16H3zM8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5",
    "clock": _CIRCLE + "M12 7v5l4 2",
    "backup": "M4 12a8 8 0 1 0 3-6.2M7 2v4h4M12 8v5h4",
    "disk": "M3 13l3-9h12l3 9v7H3zM3 13h18M7 17h2",
    "printer": "M7 8V3h10v5M7 17H3V8h18v9h-4M7 13h10v8H7z",
    "gpu": "M2 4v17M2 7h20v10H2M10 12a3 3 0 0 1 6 0a3 3 0 0 1-6 0M5.5 10v4",
    "temp": "M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0M12 11v6",
    "warning": "M12 3L2 20h20zM12 9v5M12 16v2",
    "check": "M4 13l5 5L20 6",
    "stop": _CIRCLE + "M8.5 8.5l7 7M15.5 8.5l-7 7",
}


def icon(name: str, colour: str, size: int = 24) -> QIcon:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{ICON_PATHS[name]}" '
        f'fill="none" stroke="{colour}" stroke-width="2" stroke-linejoin="round"/></svg>'
    )
    result = QIcon()
    for scale in (1, 2, 3):
        result.addPixmap(_draw(QSvgRenderer(QByteArray(svg.encode())), size, scale))
    return result


def logo(size: int, scale: float = 1) -> QPixmap:
    # The small one has its edges on whole pixels.
    small = size * scale < 48
    path = IMAGES / "kekcd-small.svg" if small else ROOT / "docs" / "images" / "logo.svg"
    return _draw(QSvgRenderer(str(path)), size, scale)


def _draw(svg: QSvgRenderer, size: int, scale: float) -> QPixmap:
    pixmap = QPixmap(round(size * scale), round(size * scale))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    svg.render(painter, QRectF(pixmap.rect()))
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def font(size: int, weight: int = 400, family: str = SANS) -> QFont:
    result = QFont([family, "Segoe UI"])
    result.setPixelSize(size)
    result.setWeight(QFont.Weight(weight))
    result.setKerning(False)  # it squeezes the dots of an address together
    result.setHintingPreference(QFont.HintingPreference.PreferNoHinting)  # even spacing
    return result


def apply(app: QApplication, theme: Palette) -> None:
    if SANS not in QFontDatabase.families():
        for path in FONTS.glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(path))
    app.setStyle("Fusion")
    colours = QPalette()
    for role, colour in (
        (QPalette.ColorRole.Window, theme.bg),
        (QPalette.ColorRole.WindowText, theme.body),
        (QPalette.ColorRole.Base, theme.panel),
        (QPalette.ColorRole.Text, theme.text),
        (QPalette.ColorRole.Button, theme.panel),
        (QPalette.ColorRole.ButtonText, theme.text),
        (QPalette.ColorRole.Highlight, theme.strong),
        (QPalette.ColorRole.HighlightedText, theme.text),
        (QPalette.ColorRole.PlaceholderText, theme.faint),
    ):
        colours.setColor(role, QColor(colour))
    app.setPalette(colours)
    app.setFont(font(16))
    app.setStyleSheet(stylesheet(theme))


def stylesheet(t: Palette) -> str:
    return f"""
    QWidget {{ color: {t.body}; }}
    QWidget#window, QWidget#page {{ background: {t.bg}; }}
    QScrollArea {{ background: {t.bg}; border: none; }}
    QFrame#header {{ background: {t.bg}; border: none; border-bottom: 1px solid {t.line}; }}
    QFrame#footer {{ background: {t.bg}; border: none; border-top: 1px solid {t.line}; }}
    QFrame#panel {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: 4px; }}
    QFrame#panel[open="true"] {{ border-color: {t.strong}; }}
    QFrame#rule {{ background: {t.line}; border: none; }}

    QLabel[role="title"] {{ color: {t.text}; }}
    QLabel[role="section"], QLabel[role="name"] {{ color: {t.text}; }}
    QLabel[role="note"] {{ color: {t.muted}; }}
    QLabel[role="error"] {{ color: {t.error}; }}

    QPushButton {{ background: transparent; color: {t.text}; border: 1px solid {t.strong};
        border-radius: 3px; padding: 0 16px; min-height: 40px; font-weight: 600; outline: none; }}
    QPushButton:hover {{ background: {t.raised}; border-color: {t.field}; }}
    QPushButton:pressed {{ background: {t.line}; }}
    QPushButton:focus {{ border: 2px solid {t.text}; padding: 0 15px; min-height: 38px; }}
    QPushButton:disabled {{ color: {t.faint}; border-color: {t.line}; background: transparent; }}
    QPushButton[role="primary"] {{ background: {t.text}; color: {t.bg}; border-color: {t.text}; }}
    QPushButton[role="primary"]:hover {{ background: {t.body}; border-color: {t.body}; }}
    QPushButton[role="primary"]:focus {{ border-color: {t.field}; }}
    QPushButton[role="primary"]:disabled {{ background: {t.raised}; color: {t.faint};
        border-color: {t.line}; }}
    QPushButton[role="plain"], QPushButton[role="tab"] {{ border-color: transparent;
        color: {t.muted}; background: transparent; }}
    QPushButton[role="plain"]:hover, QPushButton[role="tab"]:hover {{ color: {t.text}; }}
    QPushButton[role="tab"]:checked {{ color: {t.text}; background: {t.raised}; }}
    QPushButton[role="plain"]:focus, QPushButton[role="tab"]:focus,
    QPushButton[role="row"]:focus {{ border: 2px solid {t.text}; }}
    QPushButton[role="row"] {{ border-color: transparent; background: transparent; padding: 0;
        min-height: 64px; }}
    QPushButton[role="choice"] {{ color: {t.muted}; border-color: {t.line}; }}
    QPushButton[role="choice"]:hover {{ color: {t.text}; }}
    QPushButton[role="choice"]:checked {{ color: {t.text}; background: {t.raised};
        border-color: {t.field}; }}
    QPushButton[role="choice"]:focus {{ border-color: {t.text}; }}
    QPushButton[role="icon"] {{ padding: 0; border-color: {t.line}; min-width: 38px;
        max-width: 38px; min-height: 38px; max-height: 38px; }}
    QPushButton[role="icon"]:checked {{ background: {t.raised}; border: 2px solid {t.text}; }}
    QPushButton[role="icon"]:focus {{ border-color: {t.field}; }}

    QLineEdit, QAbstractSpinBox, QComboBox {{ background: {t.bg}; color: {t.text};
        border: 1px solid {t.field}; border-radius: 3px; padding: 0 10px; min-height: 40px;
        selection-background-color: {t.strong}; selection-color: {t.text}; }}
    QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {{ border: 2px solid {t.text};
        padding: 0 9px; min-height: 38px; }}
    QLineEdit[wrong="true"], QAbstractSpinBox[wrong="true"] {{ border-color: {t.error}; }}
    QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
    QComboBox {{ combobox-popup: 0; }}
    QComboBox::drop-down {{ border: none; width: 28px; }}
    QComboBox::down-arrow {{ image: url("{(IMAGES / f"down-{t.name}.svg").as_posix()}");
        width: 12px; height: 12px; }}
    QComboBox QAbstractItemView::item {{ min-height: 32px; padding: 0 6px; }}
    QComboBox QAbstractItemView {{ background: {t.panel}; color: {t.text}; outline: none;
        border: 1px solid {t.strong}; selection-background-color: {t.raised};
        selection-color: {t.text}; }}

    QSlider {{ min-height: 24px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {t.strong}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {t.text}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 14px; margin: -6px 0; background: {t.text};
        border: 1px solid {t.panel}; border-radius: 3px; }}
    QSlider::handle:horizontal:focus {{ border: 2px solid {t.field}; }}

    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.strong}; border-radius: 2px;
        min-height: 32px; }}
    QScrollBar::handle:vertical:hover {{ background: {t.field}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    """
