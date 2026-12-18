"""Постоянные настройки приложения, не зависящие от файла проекта."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from genealogy_htr.platform_paths import extended_length_path


@dataclass(slots=True)
class AppSettings:
    """Пользовательские настройки приложения."""

    normalization_warning_shown: bool = False
    models_directory: str | None = None


class SettingsStore(Protocol):
    """Абстракция загрузки и сохранения настроек приложения."""

    def load(self) -> AppSettings:
        """Возвращает текущие настройки или значения по умолчанию."""
        ...

    def save(self, settings: AppSettings) -> None:
        """Сохраняет настройки."""
        ...


class InMemorySettingsStore:
    """Настройки в памяти для тестов и временных сеансов."""

    def __init__(self, settings: AppSettings | None = None) -> None:
        self._settings = AppSettings(
            normalization_warning_shown=(
                settings.normalization_warning_shown if settings is not None else False
            ),
            models_directory=settings.models_directory if settings is not None else None,
        )

    def load(self) -> AppSettings:
        return AppSettings(
            normalization_warning_shown=self._settings.normalization_warning_shown,
            models_directory=self._settings.models_directory,
        )

    def save(self, settings: AppSettings) -> None:
        self._settings = AppSettings(
            normalization_warning_shown=settings.normalization_warning_shown,
            models_directory=settings.models_directory,
        )


class JsonSettingsStore:
    """Хранит настройки в JSON-файле постоянного каталога данных."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        """Путь к файлу настроек."""
        return self._path

    def load(self) -> AppSettings:
        try:
            raw = extended_length_path(self._path).read_text(encoding="utf-8")
        except OSError:
            return AppSettings()
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return AppSettings()
        if not isinstance(data, dict):
            return AppSettings()
        value = data.get("normalization_warning_shown", False)
        raw_models_directory = data.get("models_directory")
        models_directory: str | None = None
        if isinstance(raw_models_directory, str) and raw_models_directory.strip():
            models_directory = raw_models_directory
        return AppSettings(
            normalization_warning_shown=value if isinstance(value, bool) else False,
            models_directory=models_directory,
        )

    def save(self, settings: AppSettings) -> None:
        payload: dict[str, object] = {
            "normalization_warning_shown": bool(settings.normalization_warning_shown),
        }
        if settings.models_directory:
            payload["models_directory"] = settings.models_directory
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        target = extended_length_path(self._path)
        directory = target.parent
        directory.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{self._path.name}.",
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
        finally:
            if tmp_path is not None:
                with contextlib.suppress(OSError):
                    tmp_path.unlink()
