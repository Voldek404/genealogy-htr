"""Контракт хранилища рабочих проектов."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from genealogy_htr.domain import DocumentProject


class ProjectRepository(Protocol):
    """Абстракция загрузки и атомарного сохранения проекта."""

    def load(self, path: Path) -> DocumentProject:
        """Загружает сохранённый проект."""
        ...

    def save(self, project: DocumentProject, path: Path) -> None:
        """Атомарно сохраняет проект."""
        ...
