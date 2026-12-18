"""Адаптер сегментации страницы на Kraken BLLA (``blla.mlmodel``).

Kraken и torch импортируются лениво внутри загрузчика, а перед импортом
Kraken регистрируется Windows-совместимый слой :mod:`coreml_compat`, потому что
Kraken требует ``coremltools`` даже для чтения ``.mlmodel``.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from genealogy_htr.platform_paths import extended_length_path
from genealogy_htr.recognition.coreml_compat import install_coreml_compat
from genealogy_htr.recognition.segmenter import LineRegion

if TYPE_CHECKING:
    from PIL import Image

logger = logging.getLogger(__name__)


class KrakenSegmentationError(RuntimeError):
    """Контролируемая ошибка загрузки или применения модели сегментации."""


def normalize_device_kind(device_kind: str | None) -> str:
    """Приводит выбор устройства к ``cpu`` или ``cuda``."""
    if device_kind == "cuda":
        return "cuda"
    return "cpu"


def _kraken_accelerator(device_kind: str) -> str:
    return "gpu" if normalize_device_kind(device_kind) == "cuda" else "cpu"


def load_kraken_segmentation_model(model_path: Path) -> Any:
    """Загружает закреплённую модель Kraken BLLA через совместимый CoreML-слой."""
    install_coreml_compat()
    try:
        from kraken.tasks import SegmentationTaskModel
    except Exception as exc:  # noqa: BLE001 - отсутствие/поломка ML-стека
        raise KrakenSegmentationError(
            "Не удалось импортировать Kraken для сегментации страницы."
        ) from exc
    try:
        return SegmentationTaskModel.load_model(extended_length_path(Path(model_path)))
    except Exception as exc:  # noqa: BLE001 - ошибка загрузки модели
        raise KrakenSegmentationError("Не удалось загрузить модель сегментации.") from exc


def create_kraken_inference_config(device_kind: str) -> Any:
    """Создаёт конфигурацию инференса Kraken для выбранного устройства."""
    from kraken.configs import SegmentationInferenceConfig

    return SegmentationInferenceConfig(accelerator=_kraken_accelerator(device_kind))


def _line_points(line: Any) -> tuple[tuple[float, float], ...]:
    boundary = getattr(line, "boundary", None)
    if boundary:
        points = [(float(point[0]), float(point[1])) for point in boundary]
        if points:
            return tuple(points)
    baseline = getattr(line, "baseline", None)
    if baseline:
        points = [(float(point[0]), float(point[1])) for point in baseline]
        if points:
            return tuple(points)
    bbox = getattr(line, "bbox", None)
    if bbox and len(bbox) == 4:
        x0, y0, x1, y1 = (float(value) for value in bbox)
        return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    return ()


def line_regions_from_segmentation(
    segmentation: Any,
    *,
    image_size: tuple[int, int] | None = None,
) -> list[LineRegion]:
    """Преобразует результат Kraken ``Segmentation`` в список прямоугольников строк."""
    raw_lines = getattr(segmentation, "lines", None)
    lines: Sequence[Any] = raw_lines if raw_lines else []
    max_width = max_height = None
    if image_size is not None and len(image_size) == 2:
        max_width, max_height = int(image_size[0]), int(image_size[1])

    regions: list[LineRegion] = []
    for line in lines:
        points = _line_points(line)
        if not points:
            continue
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        left = int(math.floor(min(xs)))
        top = int(math.floor(min(ys)))
        right = int(math.ceil(max(xs)))
        bottom = int(math.ceil(max(ys)))
        if max_width is not None:
            left = min(max(0, left), max_width)
            right = min(max(0, right), max_width)
        if max_height is not None:
            top = min(max(0, top), max_height)
            bottom = min(max(0, bottom), max_height)
        if right <= left or bottom <= top:
            continue
        regions.append(
            LineRegion(
                x=left,
                y=top,
                width=right - left,
                height=bottom - top,
                polygon=points,
            )
        )
    return regions


class KrakenBllaSegmenter:
    """``PageSegmenter`` на закреплённой модели Kraken BLLA.

    Модель загружается один раз при первом вызове :meth:`find_lines`.
    Параметры ``model_loader`` и ``config_factory`` внедряются для тестов без
    установленных Kraken/torch.
    """

    def __init__(
        self,
        model_path: Path,
        *,
        device: str = "cpu",
        model_loader: Callable[[Path], Any] | None = None,
        config_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._model_path = Path(model_path)
        self._device_kind = normalize_device_kind(device)
        self._model_loader = model_loader
        self._config_factory = config_factory
        self._model: Any | None = None
        self._config: Any | None = None

    @property
    def model_path(self) -> Path:
        """Путь к закреплённому ``blla.mlmodel``."""
        return self._model_path

    @property
    def device_kind(self) -> str:
        """Выбранное устройство: ``cpu`` или ``cuda``."""
        return self._device_kind

    @property
    def is_loaded(self) -> bool:
        """Загружена ли модель в текущем экземпляре."""
        return self._model is not None

    def _loader(self) -> Any:
        return (
            self._model_loader
            if self._model_loader is not None
            else load_kraken_segmentation_model
        )

    def _config_builder(self) -> Any:
        return (
            self._config_factory
            if self._config_factory is not None
            else create_kraken_inference_config
        )

    def _ensure_model(self) -> tuple[Any, Any]:
        if self._model is None:
            if not extended_length_path(self._model_path).is_file():
                raise FileNotFoundError(
                    f"Модель сегментации не найдена: {self._model_path.name}"
                )
            self._model = self._loader()(self._model_path)
        if self._config is None:
            self._config = self._config_builder()(self._device_kind)
        return self._model, self._config

    def find_lines(self, image: Image.Image) -> list[LineRegion]:
        """Находит строки страницы через Kraken BLLA и возвращает их координаты."""
        model, config = self._ensure_model()
        segmentation = model.predict(image, config)
        size = getattr(image, "size", None)
        image_size: tuple[int, int] | None = None
        if (
            isinstance(size, tuple)
            and len(size) == 2
            and int(size[0]) > 0
            and int(size[1]) > 0
        ):
            image_size = (int(size[0]), int(size[1]))
        return line_regions_from_segmentation(segmentation, image_size=image_size)
