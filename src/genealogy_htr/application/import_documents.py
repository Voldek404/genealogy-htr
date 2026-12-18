"""Прикладной сценарий импорта архивных документов."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from genealogy_htr.application.duplicate_detection import normalize_source_path
from genealogy_htr.application.import_result import (
    ImportErrorCode,
    ImportFileError,
    ImportResult,
    ReaderError,
)
from genealogy_htr.application.supported_formats import (
    SUPPORTED_EXTENSION_SET,
    is_image_path,
    normalized_extension,
)
from genealogy_htr.domain import Document, Page, PageStatus
from genealogy_htr.platform_paths import extended_length_path

logger = logging.getLogger(__name__)


class PageReader(Protocol):
    """Абстракция чтения страниц документа в инфраструктурном слое."""

    def read_pages(self, source_path: Path, output_dir: Path, file_token: str) -> list[Path]:
        """Сохраняет страницы файла как PNG и возвращает пути в порядке страниц."""
        ...


class ImportScenario(Protocol):
    """Контракт прикладного сценария импорта для пользовательского интерфейса."""

    def import_files(self, paths: Sequence[Path]) -> ImportResult:
        """Импортирует файлы и возвращает структурированный результат."""
        ...


class ImportDocuments:
    """Пакетный импорт изображений и PDF с изоляцией ошибок отдельных файлов."""

    def __init__(
        self,
        working_directory: Path,
        image_reader: PageReader,
        pdf_reader: PageReader,
    ) -> None:
        self._working_directory = Path(working_directory)
        self._image_reader = image_reader
        self._pdf_reader = pdf_reader

    @property
    def working_directory(self) -> Path:
        """Рабочий каталог, переданный вызывающей стороной."""
        return self._working_directory

    def import_files(self, paths: Sequence[Path]) -> ImportResult:
        """Импортирует файлы в исходном порядке, не прерываясь на ошибках."""
        extended_length_path(self._working_directory).mkdir(parents=True, exist_ok=True)
        result = ImportResult()

        for raw_path in paths:
            source_path = Path(raw_path)
            try:
                document = self._import_single_file(source_path)
            except ReaderError as exc:
                result.errors.append(
                    ImportFileError(
                        source_path=source_path,
                        code=exc.code,
                        message=f"Файл «{source_path.name}»: {exc.message}",
                    )
                )
                logger.warning(
                    "Import file error: path=%s code=%s error_type=%s",
                    source_path,
                    exc.code.value,
                    type(exc).__name__,
                )
            except Exception as exc:  # noqa: BLE001 - ошибка файла не должна прерывать пакет
                result.errors.append(
                    ImportFileError(
                        source_path=source_path,
                        code=ImportErrorCode.READ_ERROR,
                        message=f"Файл «{source_path.name}»: не удалось прочитать файл.",
                    )
                )
                logger.warning(
                    "Import unexpected error: path=%s code=%s error_type=%s",
                    source_path,
                    ImportErrorCode.READ_ERROR.value,
                    type(exc).__name__,
                )
            else:
                result.documents.append(document)

        return result

    def _import_single_file(self, source_path: Path) -> Document:
        source_fs = extended_length_path(source_path)
        if not source_fs.exists():
            raise ReaderError(ImportErrorCode.FILE_NOT_FOUND, "файл не найден.")

        if not source_fs.is_file():
            raise ReaderError(ImportErrorCode.READ_ERROR, "путь не является файлом.")

        extension = normalized_extension(source_path)
        if extension not in SUPPORTED_EXTENSION_SET:
            shown = extension or "без расширения"
            raise ReaderError(
                ImportErrorCode.UNSUPPORTED_FORMAT,
                f"формат «{shown}» не поддерживается.",
            )

        file_token = uuid.uuid4().hex
        if is_image_path(source_path):
            page_paths = self._image_reader.read_pages(
                source_path, self._working_directory, file_token
            )
        else:
            page_paths = self._pdf_reader.read_pages(
                source_path, self._working_directory, file_token
            )

        if not page_paths:
            raise ReaderError(ImportErrorCode.NO_PAGES, "файл не содержит доступных страниц.")

        normalized_source = normalize_source_path(source_path)
        document = Document(
            name=source_path.name,
            source_path=normalized_source,
        )
        for number, page_path in enumerate(page_paths, start=1):
            document.add_page(
                Page(
                    number=number,
                    image_path=Path(page_path),
                    status=PageStatus.PENDING,
                    source_path=normalized_source,
                )
            )
        return document
