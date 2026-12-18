"""Рабочий проект приложения."""

from __future__ import annotations

from dataclasses import dataclass, field

from genealogy_htr import __version__
from genealogy_htr.domain.document import Document

PROJECT_SCHEMA_VERSION = 1


@dataclass(slots=True)
class DocumentProject:
    """Набор документов, с которыми работает пользователь."""

    name: str
    documents: list[Document] = field(default_factory=list)
    schema_version: int = PROJECT_SCHEMA_VERSION
    app_version: str = __version__
    model_versions: dict[str, str] = field(default_factory=dict)
    settings: dict[str, object] = field(default_factory=dict)

    def add_document(self, document: Document) -> None:
        """Добавляет документ в конец проекта."""
        self.documents.append(document)
