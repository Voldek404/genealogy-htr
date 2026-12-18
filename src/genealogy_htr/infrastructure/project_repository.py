"""JSON-хранилище рабочего проекта ``.ghtr`` с атомарной записью."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from genealogy_htr.application.save_project import ProjectStorageError
from genealogy_htr.domain import Document, DocumentProject, Page, PageStatus, TextLine
from genealogy_htr.domain.project import PROJECT_SCHEMA_VERSION
from genealogy_htr.platform_paths import extended_length_path

WRITE_ERROR_MESSAGE = (
    "Не удалось сохранить проект: проверьте права и свободное место на диске."
)
INVALID_PROJECT_MESSAGE = "Файл проекта повреждён или имеет неподдерживаемый формат."


def _invalid(detail: str) -> ProjectStorageError:
    return ProjectStorageError(
        "invalid_project",
        f"{INVALID_PROJECT_MESSAGE} {detail}",
    )


def _as_dict(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _invalid(f"Поле «{field}» должно быть объектом.")
    return value


def _as_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise _invalid(f"Поле «{field}» должно быть списком.")
    return value


def _as_str(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise _invalid(f"Поле «{field}» должно быть строкой.")
    return value


def _as_optional_str(value: Any, field: str) -> str | None:
    if value is None:
        return None
    return _as_str(value, field)


def _as_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid(f"Поле «{field}» должно быть целым числом.")
    return value


def _as_optional_path(value: Any, field: str) -> Path | None:
    if value is None:
        return None
    return Path(_as_str(value, field))


def serialize_line(line: TextLine) -> dict[str, Any]:
    """Преобразует строку текста в JSON-совместимый словарь."""
    return {
        "x": int(line.x),
        "y": int(line.y),
        "width": int(line.width),
        "height": int(line.height),
        "text": line.text,
        "error": line.error,
    }


def serialize_page(page: Page) -> dict[str, Any]:
    """Преобразует страницу в JSON-совместимый словарь."""
    return {
        "number": int(page.number),
        "status": page.status.value,
        "rotation": int(page.rotation),
        "image_path": str(page.image_path) if page.image_path is not None else None,
        "source_path": str(page.source_path) if page.source_path is not None else None,
        "machine_text": page.machine_text,
        "corrected_text": page.corrected_text,
        "lines": [serialize_line(line) for line in page.lines],
    }


def serialize_document(document: Document) -> dict[str, Any]:
    """Преобразует документ в JSON-совместимый словарь."""
    return {
        "name": document.name,
        "source_path": (
            str(document.source_path) if document.source_path is not None else None
        ),
        "pages": [serialize_page(page) for page in document.pages],
    }


def serialize_project(project: DocumentProject) -> dict[str, Any]:
    """Преобразует проект в JSON-совместимый словарь с номером версии схемы."""
    return {
        "schema_version": int(project.schema_version),
        "app_version": project.app_version,
        "name": project.name,
        "model_versions": {str(key): str(value) for key, value in project.model_versions.items()},
        "settings": dict(project.settings),
        "documents": [serialize_document(document) for document in project.documents],
    }


def deserialize_line(data: Any, context: str) -> TextLine:
    """Восстанавливает строку текста из словаря."""
    raw = _as_dict(data, context)
    width = _as_int(raw.get("width"), f"{context}.width")
    height = _as_int(raw.get("height"), f"{context}.height")
    if width < 0 or height < 0:
        raise _invalid(f"Размеры строки в «{context}» не могут быть отрицательными.")
    return TextLine(
        x=_as_int(raw.get("x"), f"{context}.x"),
        y=_as_int(raw.get("y"), f"{context}.y"),
        width=width,
        height=height,
        text=_as_str(raw.get("text", ""), f"{context}.text"),
        error=_as_optional_str(raw.get("error"), f"{context}.error"),
    )


def deserialize_page(data: Any, context: str) -> Page:
    """Восстанавливает страницу из словаря."""
    raw = _as_dict(data, context)
    number = _as_int(raw.get("number"), f"{context}.number")
    if number < 1:
        raise _invalid(f"Номер страницы в «{context}» должен быть положительным.")
    status_raw = _as_str(raw.get("status"), f"{context}.status")
    try:
        status = PageStatus(status_raw)
    except ValueError as exc:
        raise _invalid(f"Неизвестный статус страницы в «{context}».") from exc
    rotation = _as_int(raw.get("rotation", 0), f"{context}.rotation")
    if rotation % 90 != 0:
        raise _invalid(f"Некорректный поворот страницы в «{context}».")
    lines_raw = _as_list(raw.get("lines", []), f"{context}.lines")
    lines = [
        deserialize_line(item, f"{context}.lines[{index}]")
        for index, item in enumerate(lines_raw)
    ]
    return Page(
        number=number,
        lines=lines,
        image_path=_as_optional_path(raw.get("image_path"), f"{context}.image_path"),
        status=status,
        rotation=rotation % 360,
        machine_text=_as_str(raw.get("machine_text", ""), f"{context}.machine_text"),
        corrected_text=_as_optional_str(raw.get("corrected_text"), f"{context}.corrected_text"),
        source_path=_as_optional_path(raw.get("source_path"), f"{context}.source_path"),
    )


def deserialize_document(data: Any, context: str) -> Document:
    """Восстанавливает документ из словаря."""
    raw = _as_dict(data, context)
    pages_raw = _as_list(raw.get("pages", []), f"{context}.pages")
    document = Document(
        name=_as_str(raw.get("name"), f"{context}.name"),
        source_path=_as_optional_path(raw.get("source_path"), f"{context}.source_path"),
    )
    for index, item in enumerate(pages_raw):
        document.add_page(deserialize_page(item, f"{context}.pages[{index}]"))
    return document


def deserialize_project(data: Any) -> DocumentProject:
    """Восстанавливает проект из словаря и проверяет версию схемы."""
    raw = _as_dict(data, "project")
    schema_version = _as_int(raw.get("schema_version"), "schema_version")
    if schema_version != PROJECT_SCHEMA_VERSION:
        raise ProjectStorageError(
            "unsupported_project_version",
            "Файл проекта создан несовместимой версией приложения.",
        )
    documents_raw = _as_list(raw.get("documents", []), "documents")
    model_versions_raw = _as_dict(raw.get("model_versions", {}), "model_versions")
    model_versions = {
        str(key): _as_str(value, f"model_versions.{key}")
        for key, value in model_versions_raw.items()
    }
    settings_raw = _as_dict(raw.get("settings", {}), "settings")
    project = DocumentProject(
        name=_as_str(raw.get("name", "Проект"), "name"),
        schema_version=schema_version,
        app_version=_as_str(raw.get("app_version", ""), "app_version"),
        model_versions=model_versions,
        settings=dict(settings_raw),
    )
    for index, item in enumerate(documents_raw):
        project.add_document(deserialize_document(item, f"documents[{index}]"))
    return project


def _atomic_write_text(path: Path, text: str) -> None:
    target = extended_length_path(path)
    directory = target.parent
    tmp_path: Path | None = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=directory,
        )
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
    except OSError as exc:
        raise ProjectStorageError("write_error", WRITE_ERROR_MESSAGE) from exc
    finally:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()


class JsonProjectRepository:
    """Хранит проект в UTF-8 JSON и записывает его атомарно."""

    def load(self, path: Path) -> DocumentProject:
        target = Path(path)
        try:
            raw = extended_length_path(target).read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise _invalid("Файл не является корректным UTF-8.") from exc
        except OSError as exc:
            raise ProjectStorageError(
                "read_error",
                "Не удалось открыть проект: проверьте права доступа к файлу.",
            ) from exc
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            raise _invalid("Файл не является корректным JSON.") from exc
        return deserialize_project(data)

    def save(self, project: DocumentProject, path: Path) -> None:
        target = Path(path)
        try:
            payload = serialize_project(project)
            text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        except (TypeError, ValueError) as exc:
            raise _invalid("Некоторые данные проекта нельзя сохранить.") from exc
        _atomic_write_text(target, text)
