"""Структурированные результаты импорта документов."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from genealogy_htr.domain import Document


class ImportErrorCode(StrEnum):
    """Стабильные программные коды ошибок импорта отдельного файла."""

    FILE_NOT_FOUND = "file_not_found"
    UNSUPPORTED_FORMAT = "unsupported_format"
    INVALID_IMAGE = "invalid_image"
    INVALID_PDF = "invalid_pdf"
    PASSWORD_PROTECTED_PDF = "password_protected_pdf"
    NO_PAGES = "no_pages"
    READ_ERROR = "read_error"


@dataclass(frozen=True, slots=True)
class ImportFileError:
    """Контролируемая ошибка импорта одного файла."""

    source_path: Path
    code: ImportErrorCode
    message: str


@dataclass(slots=True)
class ImportResult:
    """Результат пакетного импорта."""

    documents: list[Document] = field(default_factory=list)
    errors: list[ImportFileError] = field(default_factory=list)


class ReaderError(Exception):
    """Ошибка чтения файла, преобразуемая в контролируемую ошибку импорта."""

    def __init__(self, code: ImportErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
