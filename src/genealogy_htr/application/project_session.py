"""Состояние работы с проектом: документы, выбранная страница и правки."""

from __future__ import annotations

from genealogy_htr.domain import Document, DocumentProject, Page, PageStatus

VALID_ROTATIONS = frozenset({0, 90, 180, 270})


def normalize_rotation(rotation: int) -> int:
    """Приводит угол поворота к одному из допустимых значений."""
    return rotation % 360


class ProjectSession:
    """Прикладное состояние проекта, не зависящее от интерфейса."""

    def __init__(self, project: DocumentProject | None = None) -> None:
        self._project = project if project is not None else DocumentProject(name="Проект")
        self._selected_page: Page | None = None

    @property
    def project(self) -> DocumentProject:
        """Текущий проект."""
        return self._project

    @property
    def selected_page(self) -> Page | None:
        """Выбранная пользователем страница."""
        return self._selected_page

    @property
    def pages(self) -> list[Page]:
        """Все страницы проекта в порядке документов."""
        return [page for document in self._project.documents for page in document.pages]

    def has_pages(self) -> bool:
        """Есть ли в проекте хотя бы одна страница."""
        return any(document.pages for document in self._project.documents)

    def add_document(self, document: Document) -> None:
        """Добавляет документ в проект."""
        self._project.add_document(document)

    def select_page(self, page: Page | None) -> None:
        """Запоминает выбранную страницу."""
        self._selected_page = page

    def select_first_page(self, document: Document) -> Page | None:
        """Выбирает первую страницу документа, если страница ещё не выбрана."""
        if self._selected_page is not None or not document.pages:
            return None
        page = document.pages[0]
        self._selected_page = page
        return page

    def update_page_text(self, page: Page, text: str) -> bool:
        """Сохраняет ручную правку текста и переводит страницу в исправленные."""
        changed = page.corrected_text != text or page.status is not PageStatus.USER_CORRECTED
        page.corrected_text = text
        page.status = PageStatus.USER_CORRECTED
        return changed

    def set_page_rotation(self, page: Page, rotation: int) -> int:
        """Устанавливает абсолютный угол поворота страницы."""
        normalized = normalize_rotation(rotation)
        page.rotation = normalized
        return normalized

    def rotate_page(self, page: Page, delta: int) -> int:
        """Поворачивает страницу на заданный угол относительно текущего."""
        return self.set_page_rotation(page, page.rotation + delta)

    def reset_page_rotation(self, page: Page) -> int:
        """Сбрасывает поворот страницы."""
        return self.set_page_rotation(page, 0)
