"""Контракт препроцессинга изображений перед сегментацией и распознаванием."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from genealogy_htr.recognition.segmenter import LineRegion

if TYPE_CHECKING:
    from PIL import Image


class ImagePreprocessingError(Exception):
    """Контролируемая ошибка подготовки изображения страницы или строки."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ImagePreprocessor(Protocol):
    """Абстракция поворота страницы и обрезки строк."""

    def prepare_page(self, image_path: Path, rotation: int) -> Image.Image:
        """Загружает рабочий PNG и применяет поворот страницы ровно один раз."""
        ...

    def crop_line(
        self,
        image: Image.Image,
        region: LineRegion,
        padding: int,
    ) -> Image.Image:
        """Вырезает строку с безопасным отступом от её границ."""
        ...
