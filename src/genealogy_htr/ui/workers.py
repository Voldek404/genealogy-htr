"""Фоновые worker-задачи интерфейса: только сигналы, без доступа к виджетам."""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence

from PySide6.QtCore import QObject, Signal, Slot

from genealogy_htr.application.recognize_pages import (
    RecognitionRunResult,
    RecognitionService,
)
from genealogy_htr.domain import Page

logger = logging.getLogger(__name__)


class RecognitionWorker(QObject):
    """Выполняет распознавание в отдельном потоке и сообщает о ходе через сигналы."""

    status_changed = Signal(object)
    progress_changed = Signal(object)
    finished = Signal(object)
    failed = Signal(str, str)

    def __init__(
        self,
        service: RecognitionService,
        pages: Sequence[Page],
    ) -> None:
        super().__init__()
        self._service = service
        self._pages = list(pages)
        self._cancel_event = threading.Event()

    @property
    def cancel_requested(self) -> bool:
        """Был ли запрошен кооперативный отказ от дальнейшей обработки."""
        return self._cancel_event.is_set()

    def request_cancel(self) -> None:
        """Устанавливает потокобезопасный флаг отмены."""
        self._cancel_event.set()

    @Slot()
    def run(self) -> None:
        """Точка входа в рабочем потоке; напрямую не трогает интерфейс."""
        result: RecognitionRunResult | None
        try:
            result = self._service.recognize_pages(
                self._pages,
                on_status_changed=self.status_changed.emit,
                on_progress=self.progress_changed.emit,
                cancel_requested=self._cancel_event.is_set,
            )
        except Exception as exc:  # noqa: BLE001 - сбой worker не должен ронять поток
            logger.error(
                "Recognition worker failed: code=worker_error error_type=%s",
                type(exc).__name__,
            )
            self.failed.emit(
                "Ошибка распознавания",
                "Не удалось выполнить распознавание. Подробности записаны в журнал.",
            )
            result = None
        self.finished.emit(result)
