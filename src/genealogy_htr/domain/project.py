"""Рабочий проект приложения."""

from __future__ import annotations

from dataclasses import dataclass, field

from genealogy_htr.domain.document import Document


@dataclass(slots=True)
class DocumentProject:
    """Набор документов, с которыми работает пользователь."""

    name: str
    documents: list[Document] = field(default_factory=list)

    def add_document(self, document: Document) -> None:
        """Добавляет документ в конец проекта."""
        self.documents.append(document)
