"""Прикладной сценарий сохранения проекта и управление автосохранением."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from genealogy_htr.application.project_repository import ProjectRepository
from genealogy_htr.domain import DocumentProject
from genealogy_htr.platform_paths import extended_length_path

logger = logging.getLogger(__name__)

DEFAULT_AUTOSAVE_DEBOUNCE_MS = 500
DEFAULT_AUTOSAVE_MAX_DELAY_MS = 2000


class ProjectStorageError(Exception):
    """Контролируемая ошибка чтения или записи файла проекта."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class ProjectSaveResult:
    """Результат сохранения проекта."""

    path: Path
    success: bool
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class ProjectLoadResult:
    """Результат загрузки проекта."""

    path: Path
    project: DocumentProject | None = None
    missing: bool = False
    error_code: str | None = None
    error_message: str | None = None


def save_project(
    project: DocumentProject,
    repository: ProjectRepository,
    path: Path,
) -> ProjectSaveResult:
    """Сохраняет проект, возвращая контролируемую ошибку без текста документа."""
    target = Path(path)
    try:
        repository.save(project, target)
    except ProjectStorageError as exc:
        logger.warning(
            "Project save failed: path=%s code=%s error_type=%s",
            target,
            exc.code,
            type(exc).__name__,
        )
        return ProjectSaveResult(
            path=target,
            success=False,
            error_code=exc.code,
            error_message=exc.message,
        )
    except OSError as exc:
        logger.warning(
            "Project save failed: path=%s code=write_error error_type=%s",
            target,
            type(exc).__name__,
        )
        return ProjectSaveResult(
            path=target,
            success=False,
            error_code="write_error",
            error_message=(
                "Не удалось сохранить проект: проверьте права и свободное место на диске."
            ),
        )
    except Exception as exc:  # noqa: BLE001 - сохранение не должно ронять приложение
        logger.error(
            "Project save failed: path=%s code=write_error error_type=%s",
            target,
            type(exc).__name__,
        )
        return ProjectSaveResult(
            path=target,
            success=False,
            error_code="write_error",
            error_message="Не удалось сохранить проект.",
        )

    page_count = sum(len(document.pages) for document in project.documents)
    logger.info(
        "Project saved: path=%s documents=%d pages=%d",
        target,
        len(project.documents),
        page_count,
    )
    return ProjectSaveResult(path=target, success=True)


def load_project(
    repository: ProjectRepository,
    path: Path,
) -> ProjectLoadResult:
    """Загружает проект, преобразуя ошибки чтения в контролируемый результат."""
    target = Path(path)
    if not extended_length_path(target).exists():
        return ProjectLoadResult(path=target, missing=True)
    try:
        project = repository.load(target)
    except ProjectStorageError as exc:
        logger.warning(
            "Project load failed: path=%s code=%s error_type=%s",
            target,
            exc.code,
            type(exc).__name__,
        )
        return ProjectLoadResult(
            path=target,
            error_code=exc.code,
            error_message=exc.message,
        )
    except OSError as exc:
        logger.warning(
            "Project load failed: path=%s code=read_error error_type=%s",
            target,
            type(exc).__name__,
        )
        return ProjectLoadResult(
            path=target,
            error_code="read_error",
            error_message="Не удалось открыть проект: проверьте права доступа к файлу.",
        )
    except Exception as exc:  # noqa: BLE001 - повреждённый проект не должен ронять окно
        logger.error(
            "Project load failed: path=%s code=invalid_project error_type=%s",
            target,
            type(exc).__name__,
        )
        return ProjectLoadResult(
            path=target,
            error_code="invalid_project",
            error_message="Файл проекта повреждён или имеет неподдерживаемый формат.",
        )
    return ProjectLoadResult(path=target, project=project)


class AutosaveController:
    """Управляет debounce-расписанием автосохранения с ограничением ожидания."""

    def __init__(
        self,
        save: Callable[[], None],
        *,
        debounce_ms: int = DEFAULT_AUTOSAVE_DEBOUNCE_MS,
        max_delay_ms: int = DEFAULT_AUTOSAVE_MAX_DELAY_MS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if debounce_ms < 0 or max_delay_ms < 0:
            raise ValueError("Задержки автосохранения не могут быть отрицательными.")
        self._save = save
        self._max_delay_ms = max_delay_ms
        self._debounce_ms = min(debounce_ms, max_delay_ms)
        self._clock = clock
        self._dirty = False
        self._first_dirty_at: float | None = None
        self._next_delay_ms: int | None = None

    @property
    def dirty(self) -> bool:
        """Есть ли несохранённые изменения."""
        return self._dirty

    @property
    def next_delay_ms(self) -> int | None:
        """Задержка до следующего срабатывания планировщика."""
        return self._next_delay_ms

    def mark_dirty(self) -> int:
        """Отмечает изменение и возвращает задержку до сохранения."""
        now = self._clock()
        if self._first_dirty_at is None:
            self._first_dirty_at = now
        elapsed_ms = max(0.0, (now - self._first_dirty_at) * 1000.0)
        remaining_max = max(0, int(max(0.0, self._max_delay_ms - elapsed_ms)))
        delay = min(self._debounce_ms, remaining_max)
        self._dirty = True
        self._next_delay_ms = delay
        return delay

    def flush(self) -> bool:
        """Немедленно сохраняет проект, если есть несохранённые изменения."""
        if not self._dirty:
            return False
        self._dirty = False
        self._first_dirty_at = None
        self._next_delay_ms = None
        self._save()
        return True
