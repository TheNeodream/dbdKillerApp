"""Killer portraits and perk/add-on icons, reloaded when their folder changes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap, QPolygonF

from ..gamedata import Addon, Killer, Perk
from . import theme


class ImageFolder(QObject):
    changed = Signal()

    def __init__(self, folder: Path, parent: QObject | None = None):
        super().__init__(parent)
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._originals: dict[str, QPixmap | None] = {}
        self._scaled: dict[tuple, QPixmap] = {}

        # Copying many files fires many signals; reload once, after they settle.
        self._settle = QTimer(self, singleShot=True, interval=400)
        self._settle.timeout.connect(self._reload)
        self._watcher = QFileSystemWatcher([str(folder)], self)
        self._watcher.directoryChanged.connect(lambda: self._settle.start())

    def candidates(self, name: str) -> list[str]:
        """File names to try for an image, the first readable one is used."""
        return [name]

    def original(self, name: str) -> QPixmap | None:
        if name not in self._originals:
            files = (self.folder / file for file in self.candidates(name))
            pixmaps = (QPixmap(str(file)) for file in files if file.is_file())
            self._originals[name] = next((p for p in pixmaps if not p.isNull()), None)
        return self._originals[name]

    def draw(self, painter: QPainter, rect: QRectF, name: str) -> bool:
        """Fill `rect` with the image, cropping what does not fit. False if there is none."""
        original = self.original(name)
        if original is None:
            return False
        ratio = painter.device().devicePixelRatioF()
        width, height = round(rect.width() * ratio), round(rect.height() * ratio)
        key = (name, width, height)
        if key not in self._scaled:
            if len(self._scaled) > 400:  # resizing the window creates many sizes
                self._scaled.clear()
            self._scaled[key] = original.scaled(
                width,
                height,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._scaled[key].setDevicePixelRatio(ratio)
        pixmap = self._scaled[key]
        left = rect.x() + (rect.width() - pixmap.width() / ratio) / 2
        painter.drawPixmap(QPointF(left, rect.y()), pixmap)
        return True

    def _reload(self) -> None:
        self._originals.clear()
        self._scaled.clear()
        self.changed.emit()


class Portraits(ImageFolder):
    """Files named by killer id, so users can easily add their own."""

    def candidates(self, name: str) -> list[str]:
        return [f"{name}{extension}" for extension in (".png", ".jpg", ".jpeg", ".webp")]

    def has(self, killer: Killer) -> bool:
        return self.original(killer.id) is not None

    def paint(self, painter: QPainter, rect: QRectF, killer: Killer) -> None:
        """The portrait, or a placeholder with the initial."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(rect, 5, 5)
        painter.fillPath(shape, QColor(theme.RAISED))
        painter.setClipPath(shape)
        if not self.draw(painter, rect, killer.id):
            painter.setFont(theme.heading(max(12, int(rect.height() * 0.5))))
            painter.setPen(QColor("#5a5a62"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, killer.name[0])
        painter.restore()


class Icons(ImageFolder):
    """Files named as in the game data."""

    def paint(self, painter: QPainter, rect: QRectF, item: Perk | Addon) -> None:
        """Like in the game: perks on a purple diamond, add-ons on a rarity color."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if isinstance(item, Addon):
            painter.setBrush(QColor(theme.RARITY_COLORS[item.rarity]))
            painter.drawRoundedRect(rect, 5, 5)
        else:
            painter.setBrush(QColor(theme.PERK_COLOR))
            center = rect.center()
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(center.x(), rect.top()),
                        QPointF(rect.right(), center.y()),
                        QPointF(center.x(), rect.bottom()),
                        QPointF(rect.left(), center.y()),
                    ]
                )
            )
        self.draw(painter, rect, item.icon)
        painter.restore()
