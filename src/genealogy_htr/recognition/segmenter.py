"""Контракт сегментации страницы на строки."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from PIL import Image


@dataclass(frozen=True, slots=True)
class LineRegion:
    """Найденная строка: прямоугольник и необязательный полигон."""

    x: int
    y: int
    width: int
    height: int
    polygon: tuple[tuple[float, float], ...] = ()

    def __post_init__(self) -> None:
        if self.width < 0 or self.height < 0:
            raise ValueError("Размеры строки не могут быть отрицательными.")

    @property
    def center_x(self) -> float:
        """Горизонтальный центр строки."""
        return self.x + self.width / 2

    @property
    def center_y(self) -> float:
        """Вертикальный центр строки."""
        return self.y + self.height / 2


class PageSegmenter(Protocol):
    """Абстракция поиска строк на изображении страницы."""

    def find_lines(self, image: Image.Image) -> list[LineRegion]:
        """Возвращает найденные строки в порядке чтения."""
        ...
