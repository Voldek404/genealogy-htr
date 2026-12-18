"""Контракт распознавания текста строк."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from PIL import Image


class TextRecognizer(Protocol):
    """Абстракция распознавания текста на изображениях строк."""

    def recognize(self, line_images: list[Image.Image]) -> list[str]:
        """Возвращает по одной строке текста для каждого изображения."""
        ...
