"""Pillow-реализация препроцессинга изображений для распознавания."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from genealogy_htr.platform_paths import extended_length_path
from genealogy_htr.recognition.preprocessing import ImagePreprocessingError
from genealogy_htr.recognition.segmenter import LineRegion

_ROTATION_TRANSPOSE = {
    0: None,
    90: Image.Transpose.ROTATE_270,
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


class PillowImagePreprocessor:
    """Применяет поворот к рабочему изображению и обрезает строки через Pillow."""

    def prepare_page(self, image_path: Path, rotation: int) -> Image.Image:
        """Загружает рабочий PNG в RGB и один раз применяет поворот страницы."""
        normalized = rotation % 360
        if normalized not in _ROTATION_TRANSPOSE:
            raise ImagePreprocessingError(
                "invalid_rotation",
                "Некорректный угол поворота страницы.",
            )
        try:
            with Image.open(extended_length_path(image_path)) as source:
                source.load()
                image = source.convert("RGB")
        except (OSError, ValueError, SyntaxError) as exc:
            raise ImagePreprocessingError(
                "image_unavailable",
                "Не удалось открыть изображение страницы.",
            ) from exc

        transpose = _ROTATION_TRANSPOSE[normalized]
        if transpose is not None:
            image = image.transpose(transpose)
        return image

    def crop_line(
        self,
        image: Any,
        region: LineRegion,
        padding: int,
    ) -> Image.Image:
        """Вырезает прямоугольник строки с отступом, обрезая его по границам кадра."""
        if not isinstance(image, Image.Image):
            raise ImagePreprocessingError(
                "invalid_image",
                "Некорректное изображение страницы.",
            )
        pad = max(0, int(padding))
        left = max(0, int(region.x) - pad)
        top = max(0, int(region.y) - pad)
        right = min(image.width, int(region.x + region.width) + pad)
        bottom = min(image.height, int(region.y + region.height) + pad)
        if right <= left or bottom <= top:
            raise ImagePreprocessingError(
                "empty_crop",
                "Не удалось выделить область строки.",
            )
        return image.crop((left, top, right, bottom))
