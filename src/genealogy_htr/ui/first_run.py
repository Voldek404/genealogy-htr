"""Экран первого запуска: подтверждение, загрузка и проверка моделей."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from genealogy_htr.infrastructure.app_settings import SettingsStore
from genealogy_htr.infrastructure.model_store import (
    CANCEL_MESSAGE,
    DOWNLOAD_ERROR_MESSAGE,
    WRITE_ERROR_MESSAGE,
    ModelCatalog,
    ModelDownloadProgress,
    ModelStore,
)
from genealogy_htr.platform_paths import extended_length_path
from genealogy_htr.ui.workers import ModelDownloadWorker

logger = logging.getLogger(__name__)

FIRST_RUN_TITLE = "Первый запуск: загрузка моделей"
MODELS_MANAGER_TITLE = "Модели распознавания"
FIRST_RUN_DESCRIPTION = (
    "Для локального распознавания нужно один раз скачать модели сегментации и "
    "распознавания рукописного текста. Документы не отправляются в интернет; "
    "после загрузки приложение работает без сети."
)
READY_STATUS = "Модели загружены и проверены. Приложение может работать без интернета."
NOT_READY_STATUS = "Модели ещё не загружены."
DOWNLOADING_STATUS = "Загрузка моделей..."
CANCELLING_STATUS = "Отмена загрузки..."


def format_approximate_size(size_bytes: int) -> str:
    """Форматирует примерный объём загрузки с округлением вверх до 0,1 ГБ."""
    if size_bytes <= 0:
        return "0 ГБ"
    gigabytes = size_bytes / 1_000_000_000
    if gigabytes >= 1:
        rounded = math.ceil(gigabytes * 10) / 10
        text = f"{rounded:.1f}".replace(".", ",")
        return f"{text} ГБ"
    megabytes = max(1, math.ceil(size_bytes / 1_000_000))
    return f"{megabytes} МБ"


class FirstRunDialog(QDialog):
    """Диалог первого запуска моделей с внедряемыми выбором каталога и загрузчиком."""

    models_ready = Signal()

    def __init__(
        self,
        *,
        catalog: ModelCatalog,
        store: ModelStore,
        settings_store: SettingsStore,
        directory_chooser: Callable[[Path], Path | None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._catalog = catalog
        self._store = store
        self._settings_store = settings_store
        self._directory_chooser = directory_chooser or self._choose_directory
        self._busy = False
        self._cancel_requested = False
        self._failed = False
        self._worker: ModelDownloadWorker | None = None
        self._worker_thread: QThread | None = None
        # Держим ссылки на worker/thread до сигнала thread.finished, чтобы
        # немедленный повтор загрузки не уничтожил Python-обёртку работающего worker.
        self._worker_resources: list[tuple[QThread, ModelDownloadWorker]] = []
        self._ready = self._store.is_ready(check_hashes=False)

        self.setWindowTitle(
            MODELS_MANAGER_TITLE if self._ready else FIRST_RUN_TITLE
        )
        self.setMinimumWidth(560)
        self.setModal(False)
        font = self.font()
        font.setPixelSize(14)
        self.setFont(font)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.title_label = QLabel(
            MODELS_MANAGER_TITLE if self._ready else FIRST_RUN_TITLE,
            self,
        )
        title_font = self.title_label.font()
        title_font.setPixelSize(18)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        description_label = QLabel(FIRST_RUN_DESCRIPTION, self)
        description_label.setObjectName("firstRunDescriptionLabel")
        description_label.setWordWrap(True)
        layout.addWidget(description_label)

        size_label = QLabel(
            "Примерный объём загрузки: "
            f"{format_approximate_size(self._catalog.total_size_bytes)}",
            self,
        )
        size_label.setObjectName("downloadSizeLabel")
        layout.addWidget(size_label)

        self.models_directory_label = QLabel(
            f"Каталог хранения: {self._store.root}",
            self,
        )
        self.models_directory_label.setObjectName("modelsDirectoryLabel")
        self.models_directory_label.setWordWrap(True)
        self.models_directory_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.models_directory_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("firstRunProgressBar")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p%")
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel(
            READY_STATUS if self._ready else NOT_READY_STATUS,
            self,
        )
        self.status_label.setObjectName("firstRunStatusLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        self.download_button = QPushButton("Скачать модели", self)
        self.download_button.setObjectName("downloadModelsButton")
        self.download_button.clicked.connect(self._on_download_clicked)
        buttons.addWidget(self.download_button)

        self.choose_directory_button = QPushButton("Выбрать каталог...", self)
        self.choose_directory_button.setObjectName("chooseModelsDirectoryButton")
        self.choose_directory_button.clicked.connect(self._on_choose_directory_clicked)
        buttons.addWidget(self.choose_directory_button)

        self.cancel_button = QPushButton("Отменить загрузку", self)
        self.cancel_button.setObjectName("cancelDownloadButton")
        self.cancel_button.clicked.connect(self._on_cancel_clicked)
        buttons.addWidget(self.cancel_button)

        buttons.addStretch(1)
        self.close_button = QPushButton("Закрыть" if self._ready else "Позже", self)
        self.close_button.setObjectName("closeFirstRunButton")
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self._update_state()

    @property
    def is_busy(self) -> bool:
        """Идёт ли сейчас загрузка моделей."""
        return self._busy

    @property
    def is_ready(self) -> bool:
        """Готовы ли модели в текущем каталоге."""
        return self._ready

    def refresh_state(self) -> None:
        """Перепроверяет модели и обновляет окно перед повторным показом."""
        if self._busy:
            return
        self._ready = self._store.is_ready(check_hashes=False)
        self._failed = False
        title = MODELS_MANAGER_TITLE if self._ready else FIRST_RUN_TITLE
        self.setWindowTitle(title)
        self.title_label.setText(title)
        self.models_directory_label.setText(
            f"Каталог хранения: {self._store.root}"
        )
        if self._ready:
            self.status_label.setText(READY_STATUS)
            self.progress_bar.setValue(100)
        else:
            self.status_label.setText(NOT_READY_STATUS)
            self.progress_bar.setValue(0)
        self._update_state()

    def _update_state(self) -> None:
        if self._busy:
            self.download_button.setEnabled(False)
            self.choose_directory_button.setEnabled(False)
            self.cancel_button.setEnabled(not self._cancel_requested)
            self.close_button.setEnabled(False)
            return
        self.download_button.setEnabled(not self._ready)
        self.download_button.setText(
            "Повторить загрузку" if self._failed else "Скачать модели"
        )
        self.choose_directory_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.close_button.setEnabled(True)
        self.close_button.setText("Закрыть" if self._ready else "Позже")

    def _choose_directory(self, current: Path) -> Path | None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Каталог моделей",
            str(current),
        )
        return Path(selected) if selected else None

    def _on_choose_directory_clicked(self) -> None:
        if self._busy:
            return
        selected = self._directory_chooser(self._store.root)
        if selected is None:
            return
        new_directory = Path(selected).expanduser()
        settings = self._settings_store.load()
        settings.models_directory = str(new_directory)
        try:
            extended_length_path(new_directory).mkdir(parents=True, exist_ok=True)
            self._settings_store.save(settings)
        except OSError as exc:
            logger.warning(
                "Models directory change failed: code=write_error error_type=%s",
                type(exc).__name__,
            )
            self.status_label.setText(WRITE_ERROR_MESSAGE)
            return
        self._store.set_root(new_directory)
        self._failed = False
        self._ready = self._store.is_ready(check_hashes=False)
        self.models_directory_label.setText(
            f"Каталог хранения: {self._store.root}"
        )
        self.status_label.setText(READY_STATUS if self._ready else NOT_READY_STATUS)
        if self._ready:
            self.progress_bar.setValue(100)
        else:
            self.progress_bar.setValue(0)
        self._update_state()

    def _on_download_clicked(self) -> None:
        if self._busy or self._ready:
            return
        self._start_download()

    def _start_download(self) -> None:
        self._busy = True
        self._cancel_requested = False
        self._failed = False
        self.progress_bar.setValue(0)
        self.status_label.setText(DOWNLOADING_STATUS)
        self._update_state()

        thread = QThread(self)
        worker = ModelDownloadWorker(self._store)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress_changed.connect(self._on_download_progress)
        worker.succeeded.connect(self._on_download_succeeded)
        worker.failed.connect(self._on_download_failed)
        worker.cancelled.connect(self._on_download_cancelled)
        # Worker удаляется в главном потоке после thread.finished (см.
        # _on_worker_thread_finished), чтобы не удалять Python-обёртку в
        # рабочем потоке одновременно с деструктором QThread в главном: такая
        # гонка за GIL приводила к взаимной блокировке.
        worker.finished.connect(thread.quit)
        thread.finished.connect(self._on_worker_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._worker = worker
        self._worker_thread = thread
        self._worker_resources.append((thread, worker))
        thread.start()

    def _on_download_progress(self, progress: ModelDownloadProgress) -> None:
        self._ensure_gui_thread()
        self.progress_bar.setValue(progress.percent)
        if progress.current_file:
            self.status_label.setText(
                f"Загрузка моделей: {progress.percent}% ({progress.current_file})"
            )
        else:
            self.status_label.setText(f"Загрузка моделей: {progress.percent}%")

    def _on_download_succeeded(self, _outcome: object) -> None:
        self._ensure_gui_thread()
        self._busy = False
        self._cancel_requested = False
        self._failed = False
        self._ready = True
        self.progress_bar.setValue(100)
        self.status_label.setText(READY_STATUS)
        self._update_state()
        self.models_ready.emit()

    def _on_download_failed(self, code: str, message: str) -> None:
        self._ensure_gui_thread()
        self._busy = False
        self._cancel_requested = False
        self._failed = True
        self._ready = False
        logger.warning("Model download UI failure: code=%s", code)
        self.status_label.setText(message or DOWNLOAD_ERROR_MESSAGE)
        self._update_state()

    def _on_download_cancelled(self) -> None:
        self._ensure_gui_thread()
        self._busy = False
        self._cancel_requested = False
        self._failed = False
        self._ready = False
        self.status_label.setText(CANCEL_MESSAGE)
        self._update_state()

    def _on_cancel_clicked(self) -> None:
        if not self._busy or self._cancel_requested:
            return
        self._cancel_requested = True
        worker = self._worker
        if worker is not None:
            worker.request_cancel()
        self.status_label.setText(CANCELLING_STATUS)
        self._update_state()

    def _on_worker_thread_finished(self) -> None:
        sender = self.sender()
        for index, (thread, worker) in enumerate(self._worker_resources):
            if thread is sender:
                self._worker_resources.pop(index)
                if self._worker is worker:
                    self._worker = None
                    self._worker_thread = None
                break

    @staticmethod
    def _ensure_gui_thread() -> None:
        app = QApplication.instance()
        if app is None:
            return
        if QThread.currentThread() is not app.thread():
            logger.warning("First-run UI update ignored: code=wrong_thread")

    def _stop_worker(self) -> None:
        resources = list(self._worker_resources)
        for _thread, worker in resources:
            worker.request_cancel()
        deadline = time.monotonic() + 5.0
        for thread, _worker in resources:
            if not thread.isRunning():
                continue
            thread.quit()
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            # wait() освобождает GIL, позволяя потоку загрузки завершить
            # текущую операцию и не блокировать удаление объектов.
            if not thread.wait(remaining_ms):
                logger.warning(
                    "Model download worker did not stop in time: code=worker_stop_timeout"
                )
        QApplication.processEvents()
        if self._worker_resources:
            logger.warning(
                "Model download workers remain after wait: code=worker_stop_timeout"
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stop_worker()
        super().closeEvent(event)
