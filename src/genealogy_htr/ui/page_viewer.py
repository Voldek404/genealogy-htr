"""Просмотр изображения выбранной страницы."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MIN_ZOOM = 0.05
MAX_ZOOM = 20.0
ZOOM_STEP = 1.25


class PageViewer(QWidget):
    """Показывает рабочее изображение страницы с масштабом и поворотом."""

    rotation_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image_path: Path | None = None
        self._pixmap = QPixmap()
        self._rotation = 0
        self._zoom = 1.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        controls = QVBoxLayout()
        controls.setSpacing(4)
        controls.setContentsMargins(4, 4, 4, 4)

        zoom_row = QHBoxLayout()
        zoom_row.setSpacing(4)
        self.zoom_in_button = QPushButton("Увеличить", self)
        self.zoom_in_button.setObjectName("zoomInButton")
        self.zoom_in_button.clicked.connect(self.zoom_in)
        zoom_row.addWidget(self.zoom_in_button)

        self.zoom_out_button = QPushButton("Уменьшить", self)
        self.zoom_out_button.setObjectName("zoomOutButton")
        self.zoom_out_button.clicked.connect(self.zoom_out)
        zoom_row.addWidget(self.zoom_out_button)

        self.fit_button = QPushButton("По размеру", self)
        self.fit_button.setObjectName("fitPageButton")
        self.fit_button.clicked.connect(self.fit_to_window)
        zoom_row.addWidget(self.fit_button)

        self.actual_size_button = QPushButton("100%", self)
        self.actual_size_button.setObjectName("actualSizeButton")
        self.actual_size_button.clicked.connect(self.actual_size)
        zoom_row.addWidget(self.actual_size_button)
        zoom_row.addStretch(1)
        controls.addLayout(zoom_row)

        rotation_row = QHBoxLayout()
        rotation_row.setSpacing(4)
        self.rotate_counterclockwise_button = QPushButton("Против часовой", self)
        self.rotate_counterclockwise_button.setObjectName("rotateCounterclockwiseButton")
        self.rotate_counterclockwise_button.clicked.connect(self.rotate_counterclockwise)
        rotation_row.addWidget(self.rotate_counterclockwise_button)

        self.rotate_clockwise_button = QPushButton("По часовой", self)
        self.rotate_clockwise_button.setObjectName("rotateClockwiseButton")
        self.rotate_clockwise_button.clicked.connect(self.rotate_clockwise)
        rotation_row.addWidget(self.rotate_clockwise_button)

        self.reset_rotation_button = QPushButton("Сбросить поворот", self)
        self.reset_rotation_button.setObjectName("resetRotationButton")
        self.reset_rotation_button.clicked.connect(self.reset_rotation)
        rotation_row.addWidget(self.reset_rotation_button)
        rotation_row.addStretch(1)
        controls.addLayout(rotation_row)
        layout.addLayout(controls)

        self.placeholder_label = QLabel("Выберите страницу для просмотра", self)
        self.placeholder_label.setObjectName("pagePlaceholder")
        self.placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder_label.setWordWrap(True)
        layout.addWidget(self.placeholder_label)

        self._scene = QGraphicsScene(self)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)

        self.graphics_view = QGraphicsView(self._scene, self)
        self.graphics_view.setObjectName("pageGraphicsView")
        self.graphics_view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.graphics_view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.graphics_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.graphics_view.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorViewCenter
        )
        self.graphics_view.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.graphics_view.setVisible(False)
        layout.addWidget(self.graphics_view, 1)
        self._set_controls_enabled(False)

    def _set_controls_enabled(self, enabled: bool) -> None:
        for button in (
            self.zoom_in_button,
            self.zoom_out_button,
            self.fit_button,
            self.actual_size_button,
            self.rotate_counterclockwise_button,
            self.rotate_clockwise_button,
            self.reset_rotation_button,
        ):
            button.setEnabled(enabled)

    @property
    def image_path(self) -> Path | None:
        """Путь к показываемому рабочему изображению."""
        return self._image_path

    @property
    def rotation(self) -> int:
        """Текущий поворот страницы в градусах."""
        return self._rotation

    @property
    def rendered_rotation(self) -> int:
        """Поворот, фактически применённый к изображению в сцене."""
        return int(round(self._pixmap_item.rotation())) % 360

    @property
    def zoom_factor(self) -> float:
        """Текущий коэффициент масштаба отображения."""
        return self._zoom

    @property
    def has_image(self) -> bool:
        """Загружено ли изображение страницы."""
        return not self._pixmap.isNull()

    @property
    def is_placeholder_shown(self) -> bool:
        """Показана ли заглушка вместо изображения."""
        return not self.placeholder_label.isHidden()

    @property
    def placeholder_text(self) -> str:
        """Текст текущей заглушки."""
        return self.placeholder_label.text()

    def set_page_image(self, path: Path | None, rotation: int = 0) -> bool:
        """Показывает рабочее изображение страницы с заданным поворотом."""
        self._rotation = rotation % 360
        self._image_path = Path(path) if path is not None else None

        pixmap = QPixmap()
        if self._image_path is not None:
            pixmap = QPixmap(str(self._image_path))

        if pixmap.isNull():
            self._pixmap = QPixmap()
            self._pixmap_item.setPixmap(QPixmap())
            self._scene.setSceneRect(QRectF())
            self.graphics_view.setVisible(False)
            self._set_controls_enabled(False)
            if self._image_path is None:
                self.placeholder_label.setText("Выберите страницу для просмотра")
            else:
                self.placeholder_label.setText("Изображение страницы недоступно")
            self.placeholder_label.setVisible(True)
            return False

        self._pixmap = pixmap
        self._pixmap_item.setPixmap(pixmap)
        self._sync_rotation_visual()
        self.placeholder_label.setVisible(False)
        self.graphics_view.setVisible(True)
        self._set_controls_enabled(True)
        self.fit_to_window()
        return True

    def set_placeholder_message(self, message: str) -> None:
        """Меняет текст заглушки, когда изображение недоступно."""
        if self.is_placeholder_shown:
            self.placeholder_label.setText(message)

    def set_rotation(self, rotation: int) -> None:
        """Применяет абсолютный поворот без сигнала об изменении пользователем."""
        self._rotation = rotation % 360
        self._sync_rotation_visual()
        if self.has_image:
            self.fit_to_window()

    def rotate_clockwise(self) -> None:
        """Поворачивает страницу на 90 градусов по часовой стрелке."""
        self._request_rotation((self._rotation + 90) % 360)

    def rotate_counterclockwise(self) -> None:
        """Поворачивает страницу на 90 градусов против часовой стрелки."""
        self._request_rotation((self._rotation - 90) % 360)

    def reset_rotation(self) -> None:
        """Сбрасывает поворот страницы."""
        self._request_rotation(0)

    def _request_rotation(self, rotation: int) -> None:
        if self._image_path is None:
            return
        self._rotation = rotation % 360
        self._sync_rotation_visual()
        if self.has_image:
            self.fit_to_window()
        self.rotation_changed.emit(self._rotation)

    def _sync_rotation_visual(self) -> None:
        if self._pixmap.isNull():
            return
        self._pixmap_item.setTransformOriginPoint(self._pixmap.rect().center())
        self._pixmap_item.setRotation(float(self._rotation))
        self._scene.setSceneRect(self._pixmap_item.sceneBoundingRect())

    def zoom_in(self) -> None:
        """Увеличивает масштаб изображения."""
        self._set_zoom(self._zoom * ZOOM_STEP)

    def zoom_out(self) -> None:
        """Уменьшает масштаб изображения."""
        self._set_zoom(self._zoom / ZOOM_STEP)

    def actual_size(self) -> None:
        """Показывает изображение в масштабе 100%."""
        self._set_zoom(1.0)

    def fit_to_window(self) -> None:
        """Вписывает изображение в область просмотра."""
        if not self.has_image:
            return
        rect = self._scene.sceneRect()
        if rect.isEmpty():
            return
        viewport_size = self.graphics_view.viewport().size()
        width = max(1, viewport_size.width())
        height = max(1, viewport_size.height())
        scale = min(width / rect.width(), height / rect.height())
        self._set_zoom(scale, center=True)

    def _set_zoom(self, zoom: float, *, center: bool = False) -> None:
        if not self.has_image:
            return
        self._zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        self.graphics_view.setTransform(QTransform.fromScale(self._zoom, self._zoom))
        if center:
            self.graphics_view.centerOn(self._scene.sceneRect().center())
