"""Исходный документ и его страницы."""

from __future__ import annotations

from dataclasses import dataclass, field

from genealogy_htr.domain.page import Page


@dataclass(slots=True)
class Document:
    """Документ, добавленный пользователем в проект."""

    name: str
    pages: list[Page] = field(default_factory=list)

    def add_page(self, page: Page) -> None:
        """Добавляет страницу в конец документа."""
        self.pages.append(page)
