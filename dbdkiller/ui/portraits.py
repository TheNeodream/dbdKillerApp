"""Killer portraits from the portraits folder, reloaded when its files change."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap

from ..gamedata import Killer
from . import theme

EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")


class Portraits(QObject):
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

    def has(self, killer: Killer) -> bool:
        return self._original(killer) is not None

    def paint(self, painter: QPainter, rect: QRectF, killer: Killer, radius: float = 5) -> None:
        """Draw the portrait cropped to fill `rect`, or a placeholder with the initial."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(rect, radius, radius)
        painter.fillPath(shape, QColor(theme.RAISED))
        painter.setClipPath(shape)
        if self.has(killer):
            pixmap = self._fitted(killer, rect, painter.device().devicePixelRatioF())
            width = pixmap.width() / pixmap.devicePixelRatio()
            painter.drawPixmap(rect.x() + (rect.width() - width) / 2, rect.y(), pixmap)
        else:
            painter.setFont(theme.heading(max(12, int(rect.height() * 0.5))))
            painter.setPen(QColor("#5a5a62"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, killer.name[0])
        painter.restore()

    def _original(self, killer: Killer) -> QPixmap | None:
        if killer.id not in self._originals:
            files = (self.folder / f"{killer.id}{ext}" for ext in EXTENSIONS)
            pixmaps = (QPixmap(str(file)) for file in files if file.is_file())
            self._originals[killer.id] = next((p for p in pixmaps if not p.isNull()), None)
        return self._originals[killer.id]

    def _fitted(self, killer: Killer, rect: QRectF, ratio: float) -> QPixmap:
        width, height = round(rect.width() * ratio), round(rect.height() * ratio)
        key = (killer.id, width, height)
        if key not in self._scaled:
            if len(self._scaled) > 400:  # resizing the window creates many sizes
                self._scaled.clear()
            self._scaled[key] = self._original(killer).scaled(
                width,
                height,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._scaled[key].setDevicePixelRatio(ratio)
        return self._scaled[key]

    def _reload(self) -> None:
        self._originals.clear()
        self._scaled.clear()
        self.changed.emit()
