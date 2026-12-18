"""Настройка локального файлового журнала без содержимого документов."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from genealogy_htr.platform_paths import (
    extended_length_path,
    strip_extended_length_prefix,
)

LOGGER_NAME = "genealogy_htr"
LOG_FILE_NAME = "genealogy-htr.log"
MAX_LOG_BYTES = 1_000_000
BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

_FILE_HANDLER_MARKER = "_genealogy_htr_file_handler"
_configured_path: Path | None = None


def configure_logging(logs_dir: Path) -> Path:
    """Настраивает ротационный файловый обработчик и возвращает путь к логу."""
    global _configured_path
    target_dir = Path(logs_dir)
    extended_length_path(target_dir).mkdir(parents=True, exist_ok=True)
    log_path = strip_extended_length_prefix(
        extended_length_path(target_dir / LOG_FILE_NAME).resolve()
    )

    logger = logging.getLogger(LOGGER_NAME)
    if _configured_path == log_path and any(
        getattr(handler, _FILE_HANDLER_MARKER, False) for handler in logger.handlers
    ):
        return log_path

    for handler in list(logger.handlers):
        if getattr(handler, _FILE_HANDLER_MARKER, False):
            logger.removeHandler(handler)
            handler.close()

    handler = RotatingFileHandler(
        str(extended_length_path(log_path)),
        maxBytes=MAX_LOG_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    setattr(handler, _FILE_HANDLER_MARKER, True)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    _configured_path = log_path
    return log_path


def reset_logging() -> None:
    """Закрывает установленный приложением файловый обработчик."""
    global _configured_path
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        if getattr(handler, _FILE_HANDLER_MARKER, False):
            logger.removeHandler(handler)
            handler.close()
    logger.propagate = True
    _configured_path = None


def configured_log_path() -> Path | None:
    """Возвращает путь настроенного лога или None."""
    return _configured_path
