"""Временный рабочий каталог сеанса приложения."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from types import TracebackType


class SessionWorkingDirectory:
    """Создаёт временный каталог и удаляет его при завершении сеанса."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._cleaned_up = False

    @classmethod
    def create(cls, prefix: str = "genealogy-htr-") -> SessionWorkingDirectory:
        """Создаёт новый временный каталог сеанса."""
        return cls(Path(tempfile.mkdtemp(prefix=prefix)))

    @property
    def path(self) -> Path:
        """Путь к рабочему каталогу."""
        return self._path

    def cleanup(self) -> None:
        """Удаляет рабочий каталог; повторный вызов безопасен."""
        if self._cleaned_up:
            return
        shutil.rmtree(self._path, ignore_errors=True)
        self._cleaned_up = True

    def __enter__(self) -> SessionWorkingDirectory:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.cleanup()
