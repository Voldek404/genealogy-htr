"""Прикладная логика экспорта расшифровки в UTF-8 TXT."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from genealogy_htr.domain import Document, DocumentProject, Page
from genealogy_htr.platform_paths import extended_length_path

logger = logging.getLogger(__name__)

INVALID_FILENAME_CHARS = frozenset('<>:"/\\|?*')
RESERVED_FILENAME_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{index}" for index in range(1, 10)),
        *(f"LPT{index}" for index in range(1, 10)),
    }
)
DEFAULT_FILENAME_FALLBACK = "документ"
WRITE_ERROR_MESSAGE = (
    "Не удалось сохранить TXT: проверьте права и свободное место на диске."
)


class ExportMode(StrEnum):
    """Режим экспорта TXT."""

    PAGE = "page"
    DOCUMENT = "document"
    PROJECT = "project"
    EACH_DOCUMENT = "each_document"


class ExportRequestError(ValueError):
    """Контролируемая ошибка подготовки запроса на экспорт."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class ExportRequest:
    """Выбранный пользователем режим и путь назначения."""

    mode: ExportMode
    destination: Path


@dataclass(frozen=True, slots=True)
class PlannedExportFile:
    """Файл, который будет записан при экспорте."""

    path: Path
    text: str


@dataclass(slots=True)
class ExportResult:
    """Результат выполнения экспорта."""

    mode: ExportMode
    directory: Path | None = None
    files: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    success: bool = True
    error_code: str | None = None
    error_message: str | None = None


class TextFileWriter(Protocol):
    """Абстракция записи текстового файла в инфраструктурном слое."""

    def write_text(self, path: Path, text: str) -> None:
        """Записывает UTF-8 текст в файл."""
        ...


def page_export_text(page: Page) -> str:
    """Возвращает текст страницы для экспорта: исправленный, иначе машинный."""
    if page.corrected_text is not None:
        return page.corrected_text
    return page.machine_text


def build_export_text(texts: Sequence[str]) -> str:
    """Собирает текст экспорта с маркерами страниц по правилам SPEC.md §6.3."""
    if not texts:
        return ""
    if len(texts) == 1:
        return texts[0]
    blocks = [
        f"--- Страница {index} ---\n{text}"
        for index, text in enumerate(texts, start=1)
    ]
    return "\n".join(blocks)


def document_export_text(document: Document) -> str:
    """Текст одного документа: страницы в порядке документа."""
    return build_export_text([page_export_text(page) for page in document.pages])


def project_export_text(project: DocumentProject) -> str:
    """Текст всего проекта: страницы документов в порядке проекта, сквозная нумерация."""
    texts = [
        page_export_text(page)
        for document in project.documents
        for page in document.pages
    ]
    return build_export_text(texts)


def sanitize_filename_component(value: str, *, fallback: str = DEFAULT_FILENAME_FALLBACK) -> str:
    """Делает безопасное имя файла, сохраняя кириллицу и пробелы."""
    cleaned_chars: list[str] = []
    for char in value:
        if char in INVALID_FILENAME_CHARS or ord(char) < 32:
            cleaned_chars.append("_")
        else:
            cleaned_chars.append(char)
    cleaned = "".join(cleaned_chars).strip().rstrip(". ")
    if not cleaned or cleaned in {".", ".."}:
        return fallback
    if cleaned.split(".")[0].upper() in RESERVED_FILENAME_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def document_export_base_name(document: Document) -> str:
    """Базовое имя файла без расширения из имени исходного документа."""
    raw_name = document.source_path.name if document.source_path is not None else document.name
    stem = Path(raw_name).stem if raw_name else ""
    return sanitize_filename_component(stem)


def default_document_filename(document: Document) -> str:
    """Имя файла по умолчанию для экспорта одного документа."""
    return f"{document_export_base_name(document)}.txt"


def default_page_filename(document: Document, page: Page) -> str:
    """Имя файла по умолчанию для экспорта одной страницы."""
    return f"{document_export_base_name(document)}_страница_{page.number}.txt"


def default_project_filename(project: DocumentProject) -> str:
    """Имя файла по умолчанию для экспорта всего проекта в один TXT."""
    if len(project.documents) == 1:
        return default_document_filename(project.documents[0])
    if project.documents:
        first_name = default_document_filename(project.documents[0])
        stem = Path(first_name).stem
        return f"{stem}_проект.txt"
    return f"{sanitize_filename_component(project.name)}.txt"


def unique_filenames(names: Sequence[str]) -> list[str]:
    """Добавляет детерминированные суффиксы ``_2``, ``_3`` к совпадающим именам."""
    used: set[str] = set()
    counters: dict[str, int] = {}
    result: list[str] = []
    for name in names:
        key = name.lower()
        if key not in used:
            used.add(key)
            counters.setdefault(key, 1)
            result.append(name)
            continue
        stem = Path(name).stem
        suffix = Path(name).suffix
        counter = counters.get(key, 1) + 1
        candidate = f"{stem}_{counter}{suffix}"
        while candidate.lower() in used:
            counter += 1
            candidate = f"{stem}_{counter}{suffix}"
        counters[key] = counter
        used.add(candidate.lower())
        result.append(candidate)
    return result


def _document_for_page(project: DocumentProject, page: Page) -> Document | None:
    for document in project.documents:
        if any(candidate is page for candidate in document.pages):
            return document
    return None


def _selected_document(project: DocumentProject, selected_page: Page | None) -> Document | None:
    if selected_page is not None:
        document = _document_for_page(project, selected_page)
        if document is not None:
            return document
    if len(project.documents) == 1:
        return project.documents[0]
    return None


def plan_export(
    project: DocumentProject,
    selected_page: Page | None,
    request: ExportRequest,
) -> list[PlannedExportFile]:
    """Готовит список файлов и их содержимое для запроса экспорта."""
    destination = Path(request.destination)
    if request.mode is ExportMode.PAGE:
        if selected_page is None:
            raise ExportRequestError("no_page", "Выберите страницу для экспорта.")
        document = _document_for_page(project, selected_page)
        if document is None:
            raise ExportRequestError("no_page", "Выбранная страница не найдена в проекте.")
        return [
            PlannedExportFile(
                path=destination,
                text=page_export_text(selected_page),
            )
        ]

    if request.mode is ExportMode.DOCUMENT:
        document = _selected_document(project, selected_page)
        if document is None:
            raise ExportRequestError("no_document", "Выберите документ для экспорта.")
        return [
            PlannedExportFile(
                path=destination,
                text=document_export_text(document),
            )
        ]

    if request.mode is ExportMode.PROJECT:
        if not project.documents:
            raise ExportRequestError("empty_project", "В проекте нет документов для экспорта.")
        return [
            PlannedExportFile(
                path=destination,
                text=project_export_text(project),
            )
        ]

    if request.mode is ExportMode.EACH_DOCUMENT:
        if not project.documents:
            raise ExportRequestError("empty_project", "В проекте нет документов для экспорта.")
        names = unique_filenames(
            [default_document_filename(document) for document in project.documents]
        )
        return [
            PlannedExportFile(
                path=destination / name,
                text=document_export_text(document),
            )
            for document, name in zip(project.documents, names, strict=True)
        ]

    raise ExportRequestError("invalid_mode", "Неизвестный режим экспорта.")


def _result_directory(request: ExportRequest) -> Path:
    destination = Path(request.destination)
    if request.mode is ExportMode.EACH_DOCUMENT:
        return destination
    return destination.parent


def run_export(
    project: DocumentProject,
    selected_page: Page | None,
    request: ExportRequest,
    *,
    writer: TextFileWriter,
    confirm_overwrite: Callable[[Path], bool],
) -> ExportResult:
    """Выполняет экспорт с подтверждением перезаписи и безопасной обработкой ошибок."""
    mode = request.mode
    directory = _result_directory(request)
    try:
        planned = plan_export(project, selected_page, request)
    except ExportRequestError as exc:
        return ExportResult(
            mode=mode,
            directory=None,
            success=False,
            error_code=exc.code,
            error_message=exc.message,
        )

    result = ExportResult(mode=mode, directory=directory)
    errors: list[str] = []
    for item in planned:
        if extended_length_path(item.path).exists() and not confirm_overwrite(item.path):
            result.skipped.append(item.path)
            continue
        try:
            writer.write_text(item.path, item.text)
        except OSError as exc:
            logger.warning(
                "Export write failed: path=%s code=write_error error_type=%s",
                item.path,
                type(exc).__name__,
            )
            errors.append(f"Файл «{item.path.name}»: {WRITE_ERROR_MESSAGE}")
        except Exception as exc:  # noqa: BLE001 - ошибка записи не должна ронять окно
            logger.error(
                "Export write failed: path=%s code=write_error error_type=%s",
                item.path,
                type(exc).__name__,
            )
            errors.append(f"Файл «{item.path.name}»: {WRITE_ERROR_MESSAGE}")
        else:
            result.files.append(item.path)
            logger.info("Export written: path=%s", item.path)

    if errors:
        result.success = False
        result.error_code = "write_error"
        result.error_message = "\n".join(errors)
    return result
