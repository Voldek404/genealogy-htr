"""Миниатюры страниц средствами Qt без изменения исходных файлов."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

THUMBNAIL_SIZE = 40


def make_thumbnail_icon(
    image_path: Path | None,
    size: int = THUMBNAIL_SIZE,
) -> QIcon:
    """Создаёт миниатюру рабочего изображения или нейтральную заглушку."""
    canvas = QPixmap(size, size)
    canvas.fill(QColor("#e8e8e8"))
    painter = QPainter(canvas)
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        pixmap = QPixmap(str(image_path)) if image_path is not None else QPixmap()
        if not pixmap.isNull():
            scaled = pixmap.scaled(
                size - 4,
                size - 4,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (size - scaled.width()) // 2
            y = (size - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            margin = max(2, size // 6)
            painter.setPen(QPen(QColor("#8a8a8a"), 1))
            painter.setBrush(QColor("#f7f7f7"))
            painter.drawRect(margin, margin // 2, size - 2 * margin, size - margin)
            painter.setPen(QPen(QColor("#b0b0b0"), 1))
            for line_y in range(size // 3, size - margin, max(4, size // 7)):
                painter.drawLine(margin + 3, line_y, size - margin - 3, line_y)
    finally:
        painter.end()
    return QIcon(canvas)
