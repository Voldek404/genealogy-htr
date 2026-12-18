"""Обнаружение повторно добавляемых исходных файлов."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from genealogy_htr.domain import Document
from genealogy_htr.platform_paths import (
    extended_length_path,
    strip_extended_length_prefix,
)


def normalize_source_path(path: Path | str) -> Path:
    """Нормализует путь к абсолютному виду без символических звеньев."""
    raw = Path(path).expanduser()
    try:
        resolved = extended_length_path(raw).resolve()
    except OSError:
        resolved = extended_length_path(raw)
    return strip_extended_length_prefix(resolved)


@dataclass(slots=True)
class PathSelection:
    """Результат отбора путей с учётом подтверждения дубликатов."""

    accepted: list[Path] = field(default_factory=list)
    declined_duplicates: list[Path] = field(default_factory=list)
    confirmed_duplicates: list[Path] = field(default_factory=list)


def select_paths_for_import(
    paths: Sequence[Path | str],
    existing_documents: Sequence[Document],
    confirm_duplicate: Callable[[Path], bool],
) -> PathSelection:
    """Отбирает пути для импорта, запрашивая решение по каждому дубликату.

    Дубликаты определяются по нормализованному абсолютному пути среди уже
    импортированных документов и ранее выбранных файлов в этом же пакете.
    """
    known_paths = {
        normalize_source_path(document.source_path)
        for document in existing_documents
        if document.source_path is not None
    }
    selection = PathSelection()

    for raw_path in paths:
        path = Path(raw_path)
        normalized = normalize_source_path(path)
        if normalized in known_paths:
            if confirm_duplicate(path):
                selection.confirmed_duplicates.append(path)
                selection.accepted.append(path)
            else:
                selection.declined_duplicates.append(path)
            continue

        known_paths.add(normalized)
        selection.accepted.append(path)

    return selection
