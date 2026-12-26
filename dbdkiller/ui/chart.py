"""Line chart of the kill rate: every game, and the average and median as they developed."""

from __future__ import annotations

from bisect import bisect_left
from datetime import datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..stats import MAX_KILLS, Point
from . import theme
from .widgets import number, percent

GAMES, AVERAGE, MEDIAN = "Games", "Average", "Median"
SERIES = {GAMES: theme.MUTED, AVERAGE: "#338ced", MEDIAN: "#e76624"}

SHORTEST = timedelta(minutes=10)  # so that a period that has just begun still has an axis

_MINUTE, _HOUR, _DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
_STEPS = [n * _MINUTE for n in (1, 2, 5, 10, 15, 30)]
_STEPS += [n * _HOUR for n in (1, 2, 3, 6, 12)]
_STEPS += [n * _DAY for n in (1, 2, 7, 14)]
_MONTH_STEPS = (1, 2, 3, 6, 12, 24, 60, 120)


def time_ticks(start: datetime, end: datetime, most: int) -> list[tuple[datetime, str]]:
    """At most `most` + 1 round local times from start to end, with their labels."""
    # Wall clock time, so that days start at midnight even across a clock change.
    first, last = (t.astimezone().replace(tzinfo=None) for t in (start, end))
    midnight = first.replace(hour=0, minute=0, second=0, microsecond=0)
    ticks = []
    step = next((s for s in _STEPS if (last - first) / s <= most), None)
    if step:
        tick = midnight
        if step < _DAY:
            tick += (first - midnight) // step * step
        while tick <= last:
            ticks.append((tick, f"{tick:%d.%m.}" if tick.time() == midnight.time() else f"{tick:%H:%M}"))
            tick += step
    else:
        months = (last.year - first.year) * 12 + last.month - first.month
        step = next((s for s in _MONTH_STEPS if months / s <= most), _MONTH_STEPS[-1])
        month = first.year * 12 + (first.month - 1) // step * step
        while (tick := datetime(month // 12, month % 12 + 1, 1)) <= last:
            ticks.append((tick, f"{tick:%Y}" if step >= 12 else f"{tick:%m.%Y}"))
            month += step
    local = [(tick.astimezone(), text) for tick, text in ticks]
    return [(tick, text) for tick, text in local if start <= tick <= end]


class KillChart(QWidget):
    LEFT, RIGHT, TOP, BOTTOM = 30, 48, 12, 28

    def __init__(self):
        super().__init__()
        self.shown = set(SERIES)
        self._points: list[Point] = []
        self._start = self._end = self._now = datetime.now().astimezone()
        self._hovered: int | None = None  # index of the point under the crosshair
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 200)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Kill rate chart, use the left and right arrow keys to read it")

    def sizeHint(self) -> QSize:
        return QSize(640, 340)

    def show_points(self, points: list[Point], start: datetime | None, now: datetime) -> None:
        """Without `start` the chart begins with the first game."""
        if points != self._points:
            self._hovered = None
        self._points = points
        self._start = start or (points[0].time if points else now)
        self._now = max(now, points[-1].time) if points else now
        self._end = max(self._now, self._start + SHORTEST)
        self.update()

    def set_shown(self, series: str, on: bool) -> None:
        self.shown = self.shown | {series} if on else self.shown - {series}
        self.update()

    # --- geometry ---

    def _plot(self) -> QRectF:
        return QRectF(self.rect()).adjusted(self.LEFT, self.TOP, -self.RIGHT, -self.BOTTOM)

    def _x(self, time: datetime) -> float:
        plot = self._plot()
        return plot.left() + (time - self._start) / (self._end - self._start) * plot.width()

    def _y(self, kills: float) -> float:
        plot = self._plot()
        return plot.bottom() - kills / MAX_KILLS * plot.height()

    # --- reading values ---

    def mouseMoveEvent(self, event):
        self._hover(self._nearest(event.position().x()))

    def leaveEvent(self, event):
        self._hover(None)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._hover(None)

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None or not self._points:
            super().keyPressEvent(event)
            return
        last = len(self._points) - 1
        at = last if self._hovered is None else self._hovered + step
        self._hover(min(max(at, 0), last))

    def _nearest(self, x: float) -> int | None:
        if not self._points:
            return None
        plot = self._plot()
        time = self._start + (x - plot.left()) / plot.width() * (self._end - self._start)
        after = bisect_left(self._points, time, key=lambda p: p.time)
        near = [i for i in (after - 1, after) if 0 <= i < len(self._points)]
        return min(near, key=lambda i: abs(self._points[i].time - time))

    def _hover(self, index: int | None) -> None:
        if index != self._hovered:
            self._hovered = index
            self.update()

    # --- painting ---

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        self._paint_axes(painter)
        if not self._points:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                self._plot(), Qt.AlignmentFlag.AlignCenter, "No games in this period"
            )
            return
        if self._hovered is not None:
            x = self._x(self._points[self._hovered].time)
            painter.setPen(QPen(QColor(theme.MUTED), 1))
            painter.drawLine(QPointF(x, self._plot().top()), QPointF(x, self._plot().bottom()))
        if GAMES in self.shown:
            self._paint_games(painter)
        if AVERAGE in self.shown:
            self._paint_line(painter, AVERAGE, [p.average for p in self._points])
        if MEDIAN in self.shown:
            # Dashed, so that the average stays visible where the two are equal.
            self._paint_line(painter, MEDIAN, [p.median for p in self._points], dashed=True)
        if self._hovered is not None:
            self._paint_tooltip(painter, self._points[self._hovered])
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.TEXT), 1))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)

    def _paint_axes(self, painter: QPainter) -> None:
        """Kills on the left and the same scale as a kill rate on the right."""
        plot, flags = self._plot(), Qt.AlignmentFlag
        for kills in range(MAX_KILLS + 1):
            y = self._y(kills)
            painter.setPen(QPen(QColor(theme.LINE), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(theme.MUTED))
            left = QRectF(0, y - 9, plot.left() - 10, 18)
            painter.drawText(left, flags.AlignRight | flags.AlignVCenter, str(kills))
            right = QRectF(plot.right() + 10, y - 9, self.RIGHT - 10, 18)
            painter.drawText(right, flags.AlignLeft | flags.AlignVCenter, percent(kills / MAX_KILLS))
        if self._end == self._start:  # nothing has been shown yet
            return
        for tick, text in time_ticks(self._start, self._end, max(2, int(plot.width() // 80))):
            middle = min(max(self._x(tick), 32), self.width() - 32)
            area = QRectF(middle - 32, plot.bottom() + 8, 64, 18)
            painter.drawText(area, flags.AlignCenter, text)

    def _paint_games(self, painter: QPainter) -> None:
        painter.setPen(QPen(QColor(theme.PANEL), 2))
        painter.setBrush(QColor(SERIES[GAMES]))
        for point in self._points:
            painter.drawEllipse(QPointF(self._x(point.time), self._y(point.kills)), 5, 5)

    def _paint_line(
        self, painter: QPainter, series: str, values: list[float], dashed: bool = False
    ) -> None:
        """Steps, because the value stays the same until the next game."""
        line = QPolygonF()
        for index, (point, value) in enumerate(zip(self._points, values)):
            x = self._x(point.time)
            if index:
                line.append(QPointF(x, self._y(values[index - 1])))
            line.append(QPointF(x, self._y(value)))
        line.append(QPointF(self._x(self._now), self._y(values[-1])))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(series_pen(series, dashed))
        painter.drawPolyline(line)

    def _paint_tooltip(self, painter: QPainter, point: Point) -> None:
        values = {GAMES: point.kills, AVERAGE: point.average, MEDIAN: point.median}
        rows = [(s, v) for s, v in values.items() if s in self.shown]
        for _, value in rows:
            painter.setPen(QPen(QColor(theme.PANEL), 2))
            painter.setBrush(QColor(theme.TEXT))
            painter.drawEllipse(QPointF(self._x(point.time), self._y(value)), 5, 5)

        width, height, plot = 200, 34 + 20 * len(rows), self._plot()
        x = self._x(point.time) + 14
        if x + width > self.width():
            x -= width + 28
        box = QRectF(max(0, x), plot.top() + 6, width, height)
        painter.setPen(QPen(QColor("#55555d"), 1))
        painter.setBrush(QColor(theme.RAISED))
        painter.drawRoundedRect(box, 6, 6)
        flags = Qt.AlignmentFlag
        line = QRectF(box.left() + 12, box.top() + 8, width - 24, 18)
        painter.setPen(QColor(theme.MUTED))
        painter.drawText(line, flags.AlignVCenter, f"{point.time.astimezone():%d.%m.%Y %H:%M}")
        for series, value in rows:
            line.translate(0, 20)
            paint_key(painter, series, QRectF(line.left(), line.top(), 18, line.height()))
            painter.setPen(QColor(theme.MUTED))
            name = "This game" if series == GAMES else series
            painter.drawText(line.adjusted(26, 0, 0, 0), flags.AlignVCenter, name)
            painter.setPen(QColor(theme.TEXT))
            text = f"{number(value)}  ({percent(value / MAX_KILLS)})"
            painter.drawText(line, flags.AlignRight | flags.AlignVCenter, text)


def series_pen(series: str, dashed: bool) -> QPen:
    pen = QPen(QColor(SERIES[series]), 2, j=Qt.PenJoinStyle.RoundJoin)
    if dashed:
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setDashPattern([4, 3])
    return pen


def paint_key(painter: QPainter, series: str, area: QRectF) -> None:
    """The same mark as in the chart, for the legend and the tooltip."""
    middle = area.center()
    if series == GAMES:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SERIES[GAMES]))
        painter.drawEllipse(middle, 4, 4)
    else:
        painter.setPen(series_pen(series, dashed=series == MEDIAN))
        painter.drawLine(QPointF(area.left(), middle.y()), QPointF(area.right(), middle.y()))


class SeriesKey(QWidget):
    def __init__(self, series: str):
        super().__init__()
        self._series = series
        self.setFixedSize(18, 20)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_key(painter, self._series, QRectF(self.rect()))
