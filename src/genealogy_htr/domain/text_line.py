"""Строка текста, найденная на изображении страницы."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class TextLine:
    """Прямоугольная область строки и её распознанный текст."""

    x: int
    y: int
    width: int
    height: int
    text: str = field(default="")
    error: str | None = None
