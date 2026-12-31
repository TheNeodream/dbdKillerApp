"""Small building blocks shared by the pages."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from ..gamedata import Addon, GameData, Killer, Perk
from ..randomizer import Build
from ..stats import Summary
from . import theme
from .images import Icons, Portraits


def label(text: str = "", name: str = "", heading: int = 0) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    if heading:
        # A style sheet beats setFont, so the size has to go through one too.
        widget.setStyleSheet(f'font-family: "{theme.HEADING_FONT}"; font-size: {heading}px;')
    return widget


def button(text: str, on_click, kind: str = "") -> QPushButton:
    widget = QPushButton(text)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # no focus ring left after a mouse click
    if kind:
        widget.setProperty("kind", kind)
    widget.clicked.connect(lambda: on_click())
    return widget


def draw_line(widget: QWidget, *points: tuple[float, float]) -> None:
    """A rounded line over a widget, for arrows and check marks (sharp at any scaling)."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(
        QPen(QColor(theme.TEXT), 2.2, c=Qt.PenCapStyle.RoundCap, j=Qt.PenJoinStyle.RoundJoin)
    )
    painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))


def draw_arrow(widget: QWidget, x: float, up: bool = False) -> None:
    y, tip = widget.height() / 2, -3 if up else 3
    draw_line(widget, (x - 6, y - tip), (x, y + tip), (x + 6, y - tip))


class ComboBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        draw_arrow(self, self.width() - 20)


class CheckBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            box = self.style().subElementRect(
                QStyle.SubElement.SE_CheckBoxIndicator, option, self
            )
            x, y = box.center().x() + 0.5, box.center().y() + 0.5
            draw_line(self, (x - 4.5, y), (x - 1.5, y + 3.5), (x + 4.5, y - 3.5))


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def scrollable(body: QWidget) -> QScrollArea:
    body.setObjectName("scrollBody")
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setWidget(body)
    return area


class PortraitView(QWidget):
    def __init__(self, portraits: Portraits, killer: Killer, width: int, height: int):
        super().__init__()
        self._portraits, self._killer = portraits, killer
        self.setFixedSize(width, height)
        portraits.changed.connect(self.update)

    def paintEvent(self, event):
        self._portraits.paint(QPainter(self), QRectF(self.rect()), self._killer)


class KillerCard(QAbstractButton):
    NAME_HEIGHT = 34

    def __init__(self, portraits: Portraits, killer: Killer):
        super().__init__()
        self.killer = killer
        self.owned = True
        self._portraits = portraits
        self.setText(killer.name)  # read by screen readers
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:
        return QSize(180, 190)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.underMouse() or self.hasFocus()
        if not self.owned:
            painter.setOpacity(0.7 if active else 0.35)

        frame = QRectF(self.rect()).adjusted(1, 1, -1, -self.NAME_HEIGHT)
        self._portraits.paint(painter, frame, self.killer)
        painter.setPen(QPen(QColor(theme.TEXT if active else theme.LINE), 2 if active else 1))
        painter.drawRoundedRect(frame, 5, 5)

        painter.setFont(theme.heading(19))
        painter.setPen(QColor(theme.TEXT))
        name_area = QRect(0, self.height() - self.NAME_HEIGHT, self.width(), self.NAME_HEIGHT)
        name = self.killer.name if self.owned else f"{self.killer.name} (not owned)"
        name = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(name_area, Qt.AlignmentFlag.AlignCenter, name)


class KillerGrid(QWidget):
    """Killer cards in as many columns as fit the width."""

    picked = Signal(str)
    MIN_CARD, GAP, RATIO = 168, 16, 0.88

    def __init__(self, portraits: Portraits, killers: Iterable[Killer]):
        super().__init__()
        self._cards = []
        for killer in killers:
            card = KillerCard(portraits, killer)
            card.setParent(self)
            card.clicked.connect(lambda _=False, k=killer.id: self.picked.emit(k))
            portraits.changed.connect(card.update)
            self._cards.append(card)

    def show_owned(self, owned: set[str], hide_others: bool) -> None:
        for card in self._cards:
            card.owned = card.killer.id in owned
            card.setVisible(card.owned or not hide_others)
            card.update()
        self._arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def _arrange(self) -> None:
        cards = [c for c in self._cards if not c.isHidden()]
        columns = max(2, (self.width() + self.GAP) // (self.MIN_CARD + self.GAP))
        width = (self.width() - self.GAP * (columns - 1)) // columns
        height = int(width * self.RATIO) + KillerCard.NAME_HEIGHT
        for index, card in enumerate(cards):
            row, column = divmod(index, columns)
            card.setGeometry(
                column * (width + self.GAP), row * (height + self.GAP), width, height
            )
        rows = -(-len(cards) // columns)
        self.setMinimumHeight(max(0, rows * (height + self.GAP) - self.GAP))


class StatsTable(QWidget):
    """Average and median kills for each period."""

    def __init__(self, show_kill_rate: bool = False):
        super().__init__()
        self._show_kill_rate = show_kill_rate
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(18)
        self._grid.setVerticalSpacing(4)

    def show_summaries(self, summaries: list[Summary]) -> None:
        clear_layout(self._grid)
        rows = [("Average kills", lambda s: number(s.average))]
        if self._show_kill_rate:
            rows.append(("Kill rate", lambda s: percent(s.kill_rate)))
        rows.append(("Median kills", lambda s: number(s.median)))
        rows.append(("Games", lambda s: str(s.games)))

        for column, summary in enumerate(summaries, start=1):
            self._grid.addWidget(label(summary.period, "muted"), 0, column)
            self._grid.setColumnStretch(column, 1)
        for row, (title, value) in enumerate(rows, start=1):
            self._grid.addWidget(label(title, "muted"), row, 0)
            for column, summary in enumerate(summaries, start=1):
                self._grid.addWidget(label(value(summary), "statValue"), row, column)


def number(value: float | None) -> str:
    if value is None:
        return "–"
    return f"{value:.2f}".rstrip("0").rstrip(".")


def percent(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


class IconView(QWidget):
    def __init__(self, icons: Icons, item: Perk | Addon, size: int):
        super().__init__()
        self._icons, self._item = icons, item
        self.setFixedSize(size, size)
        icons.changed.connect(self.update)

    def paintEvent(self, event):
        self._icons.paint(QPainter(self), QRectF(self.rect()), self._item)


class ItemTile(QFrame):
    """A perk or add-on: icon, name and, when large, a small note below."""

    def __init__(self, icons: Icons, item: Perk | Addon, note: str = "", large: bool = False):
        super().__init__()
        self.setObjectName("panel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row = QHBoxLayout(self)
        margin = 10 if large else 6
        row.setContentsMargins(margin, margin, 12, margin)
        row.setSpacing(14 if large else 10)
        size = 80 if large else 56 if isinstance(item, Perk) else 44
        row.addWidget(IconView(icons, item, size))

        texts = QVBoxLayout()
        texts.setSpacing(2)
        title = label(item.name, heading=22) if large else label(item.name)
        title.setWordWrap(True)
        texts.addWidget(title)
        if note:
            texts.addWidget(label(note, "muted"))
        row.addLayout(texts, 1)
        row.setAlignment(texts, Qt.AlignmentFlag.AlignVCenter)


def even_grid(tiles: Iterable[QWidget], columns: int) -> QGridLayout:
    grid = QGridLayout()
    grid.setSpacing(8)
    for index, tile in enumerate(tiles):
        grid.addWidget(tile, *divmod(index, columns))
    for column in range(columns):
        grid.setColumnStretch(column, 1)
    return grid


def build_details(data: GameData, icons: Icons, build: Build) -> QVBoxLayout:
    """Killer name, perks and add-ons of a random build."""
    box = QVBoxLayout()
    box.setSpacing(8)
    box.addWidget(label(build.killer.name, heading=44))
    box.addSpacing(10)
    box.addWidget(label("Perks", heading=24))
    perks = []
    for perk in build.perks:
        owner = data.killer(perk.killer_id)
        note = owner.name if owner else "General perk"
        perks.append(ItemTile(icons, perk, note, large=True))
    box.addLayout(even_grid(perks, 2))
    box.addSpacing(14)
    box.addWidget(label("Add-ons", heading=24))
    addons = [ItemTile(icons, a, a.rarity, large=True) for a in build.addons]
    box.addLayout(even_grid(addons, 2))
    box.addStretch()
    return box
