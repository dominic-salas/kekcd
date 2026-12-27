"""The small parts that the pages are made of."""

from collections.abc import Callable, Sequence

from PySide6.QtCore import QLocale, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFontMetricsF,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QValidator,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from settings import look

GAP, EDGE = 16, 24
KEYBOARD = Qt.FocusPolicy.TabFocus  # a click with the mouse leaves no focus ring
TWO_COLUMNS_FROM = 900


def label(text: str, role: str, size: int = 16, weight: int = 400) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setProperty("role", role)
    family = look.DISPLAY if role == "title" else look.SANS
    widget.setFont(look.font(size, weight, family))
    return widget


def note(text: str, role: str = "note") -> QLabel:
    widget = label(text, role, 15)
    widget.setWordWrap(True)
    policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
    policy.setHeightForWidth(True)
    widget.setSizePolicy(policy)
    return widget


def button(text: str, slot: Callable[[], object], role: str = "") -> QPushButton:
    widget = QPushButton(text)
    widget.setFocusPolicy(KEYBOARD)
    if role:
        widget.setProperty("role", role)
    widget.clicked.connect(lambda: slot())
    return widget


def mark(widget: QWidget, name: str, value: object) -> None:
    """Change a property that the style sheet looks at."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class Panel(QFrame):
    def __init__(self, title: str = "", words: str = "") -> None:
        super().__init__()
        self.setObjectName("panel")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(EDGE, 20, EDGE, 20)
        self.box.setSpacing(12)
        if title:
            self.box.addWidget(label(title, "section", 18, 700))
        if words:
            self.box.addWidget(note(words))


def rule() -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


class Columns(QScrollArea):
    """A page: its panels in two columns when there is room, and one when there is not."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._row = QBoxLayout(QBoxLayout.Direction.LeftToRight)

    def fill(
        self, title: str, words: str, left: Sequence[QWidget], right: Sequence[QWidget]
    ) -> None:
        page = QWidget()
        page.setObjectName("page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(EDGE, EDGE, EDGE, EDGE)
        outer.setSpacing(4)
        outer.addWidget(label(title, "title", 40, 800))
        outer.addWidget(note(words))
        outer.addSpacing(12)
        self._row.setSpacing(GAP)
        for widgets in (left, right):
            column = QVBoxLayout()
            column.setSpacing(GAP)
            for widget in widgets:
                column.addWidget(widget)
            column.addStretch(1)
            self._row.addLayout(column, 1)
        outer.addLayout(self._row)
        outer.addStretch(1)
        self.setWidget(page)

    def resizeEvent(self, event: QResizeEvent) -> None:
        wide = event.size().width() >= TWO_COLUMNS_FROM
        self._row.setDirection(
            QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        )
        super().resizeEvent(event)


class Switch(QAbstractButton):
    """Words on the left, a switch on the right."""

    def __init__(self, text: str, on: bool, changed: Callable[[bool], object]) -> None:
        super().__init__()
        self.setText(text)
        self.setFocusPolicy(KEYBOARD)
        self.setCheckable(True)
        self.setChecked(on)
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFont(look.font(16, 600))
        self.setAccessibleName(text)
        self.toggled.connect(changed)

    def sizeHint(self) -> QSize:
        return QSize(round(QFontMetricsF(self.font()).horizontalAdvance(self.text())) + 72, 40)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colours = self.palette()
        text = colours.text().color()
        faint = colours.placeholderText().color()
        on = self.isChecked()
        painter.setPen(text if self.isEnabled() else faint)
        painter.drawText(
            self.rect().adjusted(0, 0, -64, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )
        track = QRectF(self.width() - 47, self.height() / 2 - 12, 44, 24)
        ink = text if self.isEnabled() else faint
        painter.setPen(QPen(ink if on else faint, 1.5))
        painter.setBrush(ink if on else Qt.GlobalColor.transparent)
        painter.drawRoundedRect(track, 4, 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colours.window() if on else faint)
        x = track.right() - 20 if on else track.left() + 4
        painter.drawRoundedRect(QRectF(x, track.top() + 4, 16, 16), 2, 2)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(text, 1.5))
            painter.drawRoundedRect(track.adjusted(-2.2, -3, 2.2, 3), 5, 5)


class Choices(QWidget):
    """Buttons of which one is chosen."""

    def __init__(self, words: Sequence[str], chosen: int, changed: Callable[[int], object]) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.group = QButtonGroup(self)
        for index, text in enumerate(words):
            choice = button(text, lambda: None, "choice")
            choice.setCheckable(True)
            choice.setChecked(index == chosen)
            self.group.addButton(choice, index)
            row.addWidget(choice, 1)
        self.group.idClicked.connect(changed)


class Slider(QWidget):
    """A name, its value and a slider. The value stays as it is until the slider is moved."""

    def __init__(
        self,
        name: str,
        words: str,
        value: float,
        steps: tuple[float, float, float],  # lowest, highest, one step
        unit: str,
        changed: Callable[[float], object],
    ) -> None:
        super().__init__()
        low, high, step = steps
        self._step, self._unit, self._changed = step, unit, changed
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(label(name, "name", 16, 600), 1)
        self.shown = label(f"{value:g}{unit}", "name", 16, 600)
        top.addWidget(self.shown)
        box.addLayout(top)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(low / step), round(max(high, value) / step))
        self.slider.setValue(round(value / step))
        self.slider.setPageStep(max(1, round((high - low) / step / 10)))
        self.slider.setAccessibleName(name)
        self.slider.wheelEvent = _ignore  # type: ignore[method-assign]
        self.slider.valueChanged.connect(self._moved)
        box.addWidget(self.slider)
        box.addWidget(note(words))

    def set(self, value: float) -> None:
        self.slider.setValue(round(value / self._step))
        self._moved(self.slider.value())  # also when only a fraction of a step was off

    def _moved(self, position: int) -> None:
        value = position * self._step
        self.shown.setText(f"{value:g}{self._unit}")
        self._changed(value)


def _ignore(event: QWheelEvent) -> None:
    """The wheel scrolls the page, and never changes what lies under the pointer."""
    event.ignore()


class Number(QDoubleSpinBox):
    def __init__(
        self,
        value: float,
        low: float,
        high: float,
        changed: Callable[[float], object],
        name: str,
        decimals: int = 0,
    ) -> None:
        super().__init__()
        # As in config.toml. With a comma from Windows, 2.5 would be read back as 25.
        self.setLocale(QLocale.c())
        self.setDecimals(max(decimals, _decimals(value)))
        self.setRange(min(low, value), max(high, value))
        self.setValue(value)
        self.setFixedWidth(104)
        self.setAccessibleName(name)
        self.valueChanged.connect(changed)

    def textFromValue(self, value: float) -> str:
        return (
            f"{value:.{self.decimals()}f}".rstrip("0").rstrip(".")
            if self.decimals()
            else (f"{value:.0f}")
        )

    def validate(self, text: str, position: int) -> tuple[QValidator.State, str, int]:
        return super().validate(text.replace(",", "."), position)

    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


def _decimals(value: float) -> int:
    text = f"{value:.6f}".rstrip("0")
    return len(text) - text.index(".") - 1


class Pick(QComboBox):
    def wheelEvent(self, event: QWheelEvent) -> None:
        event.ignore()


class BoardPicture(QWidget):
    """The board as it stands on the desk, with a real picture of one page on it."""

    WIDTH, HEIGHT = 320, 240

    def __init__(self, picture: str) -> None:
        super().__init__()
        self._picture = QPixmap(str(look.IMAGES / picture))
        self.usb_left = False
        self.song_hidden = False
        self.outlined: QRectF | None = None  # a key, in the picture's own pixels
        self.setFixedHeight(self.HEIGHT + 32)
        self.setMinimumWidth(self.WIDTH + 92)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        line = self.palette().placeholderText().color()
        body = QRectF(44, 1, self.WIDTH + 28, self.HEIGHT + 28)
        painter.setPen(QPen(line, 1))
        painter.setBrush(QColor("#121212"))
        painter.drawRoundedRect(body, 6, 6)
        # the plug
        x = body.left() - 12 if self.usb_left else body.right()
        painter.drawRect(QRectF(x, body.center().y() - 14, 12, 28))
        painter.setFont(look.font(13, 600))
        side = 0.0 if self.usb_left else body.right() + 16
        painter.drawText(
            QRectF(side, body.center().y() - 10, 28, 20), Qt.AlignmentFlag.AlignCenter, "USB"
        )
        at = QPointF(body.left() + 14, body.top() + 14)
        painter.drawPixmap(QRectF(at, self._picture.size()), self._picture, QRectF())
        painter.translate(at)
        if self.song_hidden:  # as Ui::buttons() draws it without a title
            painter.fillRect(QRectF(56, 47, 172, 40), QColor("#121212"))
            painter.setFont(look.font(16, 600))
            painter.setPen(QColor("#a3a3a0"))
            painter.drawText(QPointF(58, 71), "Playing")
        if self.outlined:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(look.DARK.accent), 2))
            painter.drawRoundedRect(self.outlined, 4, 4)
