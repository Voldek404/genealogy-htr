"""Страница документа."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from genealogy_htr.domain.text_line import TextLine


class PageStatus(StrEnum):
    """Статус обработки страницы."""

    PENDING = "Ожидает"
    SEGMENTING = "Выделение строк"
    RECOGNIZING = "Распознавание"
    DONE = "Готово"
    USER_CORRECTED = "Исправлено пользователем"
    ERROR = "Ошибка"
    CANCELLED = "Отменено"


@dataclass(slots=True)
class Page:
    """Одна страница документа и найденные на ней строки."""

    number: int
    lines: list[TextLine] = field(default_factory=list)
    image_path: Path | None = None
    status: PageStatus = PageStatus.PENDING
    rotation: int = 0
    machine_text: str = ""
    corrected_text: str | None = None
    source_path: Path | None = None

    @property
    def display_text(self) -> str:
        """Текст страницы для показа и экспорта: исправленный, иначе машинный."""
        if self.corrected_text is not None:
            return self.corrected_text
        return self.machine_text

    def add_line(self, line: TextLine) -> None:
        """Добавляет найденную строку в конец страницы."""
        self.lines.append(line)
