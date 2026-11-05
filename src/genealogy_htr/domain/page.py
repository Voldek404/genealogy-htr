"""Страница документа."""

from __future__ import annotations

from dataclasses import dataclass, field

from genealogy_htr.domain.text_line import TextLine


@dataclass(slots=True)
class Page:
    """Одна страница документа и найденные на ней строки."""

    number: int
    lines: list[TextLine] = field(default_factory=list)

    def add_line(self, line: TextLine) -> None:
        """Добавляет найденную строку в конец страницы."""
        self.lines.append(line)
