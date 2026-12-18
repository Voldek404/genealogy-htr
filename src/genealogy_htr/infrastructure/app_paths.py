"""Постоянные каталоги данных приложения."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from genealogy_htr.platform_paths import extended_length_path

DATA_DIR_ENV = "GENEALOGY_HTR_DATA_DIR"
APP_DIR_NAME = "GenealogyHTR"


def default_data_root() -> Path:
    """Возвращает каталог данных по умолчанию для текущей платформы."""
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / APP_DIR_NAME
        return Path.home() / "AppData" / "Local" / APP_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DIR_NAME


def resolve_data_root(override: Path | None = None) -> Path:
    """Определяет корневой каталог данных с учётом override и переменной окружения."""
    if override is not None:
        return Path(override).expanduser().resolve()
    from_env = os.environ.get(DATA_DIR_ENV)
    if from_env:
        return Path(from_env).expanduser().resolve()
    return default_data_root()


@dataclass(frozen=True, slots=True)
class AppDataPaths:
    """Набор постоянных каталогов приложения внутри корня данных."""

    root: Path

    @classmethod
    def resolve(cls, override: Path | None = None) -> AppDataPaths:
        """Создаёт описание путей по override, переменной окружения или платформе."""
        return cls(root=resolve_data_root(override))

    @property
    def projects_dir(self) -> Path:
        return self.root / "projects"

    @property
    def working_images_dir(self) -> Path:
        return self.projects_dir / "working"

    @property
    def current_project_path(self) -> Path:
        return self.projects_dir / "current.ghtr"

    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def settings_path(self) -> Path:
        return self.root / "settings.json"

    def ensure_directories(self) -> None:
        """Создаёт основные каталоги, если они ещё не существуют."""
        extended_length_path(self.projects_dir).mkdir(parents=True, exist_ok=True)
        extended_length_path(self.working_images_dir).mkdir(parents=True, exist_ok=True)
        extended_length_path(self.models_dir).mkdir(parents=True, exist_ok=True)
        extended_length_path(self.logs_dir).mkdir(parents=True, exist_ok=True)
