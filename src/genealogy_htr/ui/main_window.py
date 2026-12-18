"""Главное окно приложения."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from genealogy_htr.application.device import select_recognition_device
from genealogy_htr.application.duplicate_detection import select_paths_for_import
from genealogy_htr.application.export_text import (
    ExportMode,
    ExportRequest,
    TextFileWriter,
    default_document_filename,
    default_page_filename,
    default_project_filename,
    run_export,
)
from genealogy_htr.application.import_documents import ImportScenario
from genealogy_htr.application.import_result import ImportResult
from genealogy_htr.application.project_repository import ProjectRepository
from genealogy_htr.application.project_session import ProjectSession
from genealogy_htr.application.recognize_pages import (
    MODELS_UNAVAILABLE_ERROR,
    RecognitionProgress,
    RecognitionRunResult,
    RecognitionService,
)
from genealogy_htr.application.save_project import (
    DEFAULT_AUTOSAVE_DEBOUNCE_MS,
    DEFAULT_AUTOSAVE_MAX_DELAY_MS,
    AutosaveController,
    load_project,
    save_project,
)
from genealogy_htr.application.supported_formats import SUPPORTED_EXTENSIONS
from genealogy_htr.domain import Document, DocumentProject, Page, PageStatus
from genealogy_htr.infrastructure.app_paths import AppDataPaths
from genealogy_htr.infrastructure.app_settings import (
    InMemorySettingsStore,
    JsonSettingsStore,
    SettingsStore,
)
from genealogy_htr.infrastructure.device_probe import lazy_torch_cuda_available
from genealogy_htr.infrastructure.import_service import create_import_scenario
from genealogy_htr.infrastructure.project_repository import JsonProjectRepository
from genealogy_htr.infrastructure.text_writer import AtomicTextWriter
from genealogy_htr.infrastructure.working_directory import SessionWorkingDirectory
from genealogy_htr.platform_paths import extended_length_path
from genealogy_htr.ui.page_viewer import PageViewer
from genealogy_htr.ui.thumbnails import THUMBNAIL_SIZE, make_thumbnail_icon
from genealogy_htr.ui.transcription_editor import TranscriptionEditor
from genealogy_htr.ui.workers import RecognitionWorker

logger = logging.getLogger(__name__)

NORMALIZATION_WARNING_TITLE = "Ограничение распознавания"
NORMALIZATION_WARNING_TEXT = (
    "Модель может нормализовать некоторые дореформенные символы, например "
    "«ѣ» → «е» и «і» → «и», и не гарантирует сохранение дореформенной орфографии."
)
MODELS_MENU_TITLE = "Модели"
MODELS_ACTION_TEXT = "Загрузка моделей и каталог..."
MODELS_NOT_READY_MESSAGE = (
    "Модели распознавания не загружены. Скачайте модели в окне «Модели → "
    "Загрузка моделей и каталог...» и повторите распознавание."
)
MODELS_MANAGER_UNAVAILABLE_MESSAGE = "Управление моделями недоступно в этом режиме."
MODELS_MANAGER_OPEN_ERROR_MESSAGE = "Не удалось открыть окно управления моделями."


class MainWindow(QMainWindow):
    """Главное окно: импорт, дерево документов, просмотр страницы и редактор."""

    def __init__(
        self,
        *,
        scenario: ImportScenario | None = None,
        working_directory: Path | None = None,
        file_dialog: Callable[[], Sequence[str | Path]] | None = None,
        confirm_duplicate: Callable[[Path], bool] | None = None,
        error_reporter: Callable[[str, str], None] | None = None,
        device_provider: Callable[[], str] | None = None,
        open_result_folder: Callable[[Path], None] | None = None,
        export_request_provider: (
            Callable[[DocumentProject, Page | None], ExportRequest | None] | None
        ) = None,
        confirm_overwrite: Callable[[Path], bool] | None = None,
        text_writer: TextFileWriter | None = None,
        project_repository: ProjectRepository | None = None,
        project_path: Path | None = None,
        data_directory: Path | None = None,
        autosave_debounce_ms: int = DEFAULT_AUTOSAVE_DEBOUNCE_MS,
        autosave_max_delay_ms: int = DEFAULT_AUTOSAVE_MAX_DELAY_MS,
        recognition_service: RecognitionService | None = None,
        confirm_normalization_warning: Callable[[], bool] | None = None,
        settings_store: SettingsStore | None = None,
        model_versions: Mapping[str, str] | None = None,
        models_ready_provider: Callable[[], bool] | None = None,
        open_models_manager: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Genealogy HTR")
        self.setMinimumSize(1000, 700)

        data_paths = (
            AppDataPaths.resolve(data_directory) if data_directory is not None else None
        )
        self._workspace: SessionWorkingDirectory | None = None
        if working_directory is not None:
            self._working_directory = Path(working_directory)
        elif data_paths is not None:
            data_paths.ensure_directories()
            self._working_directory = data_paths.working_images_dir
        elif project_path is not None:
            self._working_directory = Path(project_path).parent / "working"
            extended_length_path(self._working_directory).mkdir(parents=True, exist_ok=True)
        else:
            self._workspace = SessionWorkingDirectory.create()
            self._working_directory = self._workspace.path

        if project_path is not None:
            self._project_path: Path | None = Path(project_path)
        elif data_paths is not None:
            self._project_path = data_paths.current_project_path
        else:
            self._project_path = None
        self._project_repository: ProjectRepository = (
            project_repository if project_repository is not None else JsonProjectRepository()
        )

        self._scenario: ImportScenario = (
            scenario if scenario is not None else create_import_scenario(self._working_directory)
        )
        self._file_dialog = file_dialog or self._open_file_dialog
        self._confirm_duplicate = confirm_duplicate or self._ask_duplicate_confirmation
        self._error_reporter = error_reporter or self._show_error_message
        self._device_provider = device_provider
        self._open_result_folder = open_result_folder or self._open_folder_with_desktop
        self._export_request_provider = (
            export_request_provider or self._ask_export_request
        )
        self._confirm_overwrite = confirm_overwrite or self._ask_overwrite_confirmation
        self._text_writer: TextFileWriter = (
            text_writer if text_writer is not None else AtomicTextWriter()
        )
        self._recognition_service = recognition_service
        self._confirm_normalization_warning = (
            confirm_normalization_warning or self._ask_normalization_warning
        )
        if settings_store is not None:
            self._settings_store: SettingsStore = settings_store
        elif data_paths is not None:
            self._settings_store = JsonSettingsStore(data_paths.settings_path)
        else:
            self._settings_store = InMemorySettingsStore()
        self._model_versions = dict(model_versions or {})
        self._models_ready_provider = models_ready_provider
        self._open_models_manager = open_models_manager
        self._session = ProjectSession()
        self._apply_model_versions(self._session.project, overwrite=True)
        self._busy = False
        self._cancel_requested = False
        self._worker: RecognitionWorker | None = None
        self._worker_thread: QThread | None = None
        self._last_progress: RecognitionProgress | None = None
        self._last_export_dir: Path | None = None
        self._document_items: list[tuple[QTreeWidgetItem, Document]] = []
        self._page_entries: list[tuple[QTreeWidgetItem, Document, Page]] = []

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.timeout.connect(self._on_autosave_timeout)
        self._autosave = AutosaveController(
            self._perform_autosave,
            debounce_ms=autosave_debounce_ms,
            max_delay_ms=autosave_max_delay_ms,
        )

        self._build_ui()
        self._restore_project_if_available()
        self._update_action_states()
        self._refresh_progress()

    @property
    def working_directory(self) -> Path:
        """Рабочий каталог текущего сеанса."""
        return self._working_directory

    @property
    def project_path(self) -> Path | None:
        """Путь к файлу проекта, если автосохранение включено."""
        return self._project_path

    @property
    def project(self) -> DocumentProject:
        """Текущий проект с импортированными документами."""
        return self._session.project

    @property
    def selected_page(self) -> Page | None:
        """Выбранная страница проекта."""
        return self._session.selected_page

    @property
    def is_busy(self) -> bool:
        """Идёт ли сейчас фоновая операция."""
        return self._busy

    def _build_ui(self) -> None:
        central = QWidget(self)
        base_font = central.font()
        base_font.setPixelSize(14)
        central.setFont(base_font)
        root_layout = QVBoxLayout(central)
        root_layout.setSpacing(6)

        self.models_menu = self.menuBar().addMenu(MODELS_MENU_TITLE)
        self.models_action = QAction(MODELS_ACTION_TEXT, self)
        self.models_action.setObjectName("modelsManagerAction")
        self.models_action.triggered.connect(self._on_models_manager_triggered)
        self.models_menu.addAction(self.models_action)

        top_bar = QHBoxLayout()
        self.add_files_button = QPushButton("Добавить файлы", central)
        self.add_files_button.setObjectName("addFilesButton")
        self.add_files_button.clicked.connect(self._on_add_files_clicked)
        top_bar.addWidget(self.add_files_button)

        self.recognize_button = QPushButton("Распознать", central)
        self.recognize_button.setObjectName("recognizeButton")
        self.recognize_button.clicked.connect(self._on_recognize_clicked)
        top_bar.addWidget(self.recognize_button)

        self.cancel_button = QPushButton("Отменить", central)
        self.cancel_button.setObjectName("cancelButton")
        self.cancel_button.clicked.connect(self._on_cancel_clicked)
        top_bar.addWidget(self.cancel_button)

        self.save_txt_button = QPushButton("Сохранить TXT", central)
        self.save_txt_button.setObjectName("saveTxtButton")
        self.save_txt_button.clicked.connect(self._on_save_txt_clicked)
        top_bar.addWidget(self.save_txt_button)

        self.open_result_folder_button = QPushButton("Открыть папку результата", central)
        self.open_result_folder_button.setObjectName("openResultFolderButton")
        self.open_result_folder_button.clicked.connect(self._on_open_result_folder_clicked)
        top_bar.addWidget(self.open_result_folder_button)
        top_bar.addStretch(1)
        root_layout.addLayout(top_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal, central)

        self.document_tree = QTreeWidget(splitter)
        self.document_tree.setObjectName("documentTree")
        self.document_tree.setHeaderLabel("Документы и страницы")
        self.document_tree.setIconSize(QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        self.document_tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.document_tree.currentItemChanged.connect(self._on_current_item_changed)

        self.page_viewer = PageViewer(splitter)
        self.page_viewer.setObjectName("pageViewer")
        self.page_viewer.rotation_changed.connect(self._on_viewer_rotation_changed)

        self.transcription_editor = TranscriptionEditor(splitter)
        self.transcription_editor.setObjectName("transcriptionEditorPanel")
        self.transcription_editor.user_text_changed.connect(self._on_user_text_changed)
        self.transcription_editor.setEnabled(False)

        splitter.addWidget(self.document_tree)
        splitter.addWidget(self.page_viewer)
        splitter.addWidget(self.transcription_editor)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setStretchFactor(2, 2)
        splitter.setSizes([300, 500, 320])
        root_layout.addWidget(splitter, 1)

        bottom_bar = QHBoxLayout()
        self.progress_bar = QProgressBar(central)
        self.progress_bar.setObjectName("overallProgressBar")
        self.progress_bar.setMaximumWidth(220)
        bottom_bar.addWidget(self.progress_bar)

        self.operation_label = QLabel("Готово", central)
        self.operation_label.setObjectName("currentOperationLabel")
        bottom_bar.addWidget(self.operation_label)

        self.message_label = QLabel("", central)
        self.message_label.setObjectName("statusMessageLabel")
        self.message_label.setWordWrap(True)
        bottom_bar.addWidget(self.message_label, 1)

        self.device_label = QLabel(f"Устройство: {self._resolve_device_name()}", central)
        self.device_label.setObjectName("deviceLabel")
        bottom_bar.addWidget(self.device_label)
        root_layout.addLayout(bottom_bar)

        self.setCentralWidget(central)
        self.statusBar().showMessage("Готово")

    def _resolve_device_name(self) -> str:
        if self._device_provider is None:
            return select_recognition_device(lazy_torch_cuda_available).label
        try:
            name = self._device_provider()
        except Exception:  # noqa: BLE001 - сбой определения устройства не должен ломать окно
            return "CPU"
        return name or "CPU"

    def _open_file_dialog(self) -> list[str]:
        patterns = " ".join(f"*{extension}" for extension in SUPPORTED_EXTENSIONS)
        file_filter = f"Поддерживаемые документы ({patterns});;Все файлы (*)"
        selected, _ = QFileDialog.getOpenFileNames(self, "Добавить файлы", "", file_filter)
        return list(selected)

    def _on_add_files_clicked(self) -> None:
        if self._busy:
            return
        selected = self._file_dialog()
        if not selected:
            return
        self.import_paths([Path(path) for path in selected])

    def import_paths(self, paths: Sequence[Path | str]) -> ImportResult | None:
        """Обрабатывает выбранные пути: дубликаты, импорт и обновление дерева."""
        selected_paths = [Path(path) for path in paths]
        if not selected_paths:
            return None

        selection = select_paths_for_import(
            selected_paths,
            self._session.project.documents,
            self._confirm_duplicate,
        )
        if not selection.accepted:
            self._set_message("Новые файлы не выбраны")
            return ImportResult()

        result = self._scenario.import_files(selection.accepted)
        for document in result.documents:
            self._session.add_document(document)
            self._append_document_item(document)

        for document in result.documents:
            page = self._session.select_first_page(document)
            if page is not None:
                item = self._find_page_item(page)
                if item is not None:
                    self.document_tree.setCurrentItem(item)
                break

        self._refresh_progress()
        self._update_action_states()
        if result.documents:
            self._schedule_autosave()

        if result.errors:
            message = "\n".join(error.message for error in result.errors)
            self._error_reporter("Ошибка импорта", message)
            self._set_message(f"Импорт завершён с ошибками: {len(result.errors)}")
        elif result.documents:
            self._set_message(f"Импортировано документов: {len(result.documents)}")
        return result

    def _append_document_item(self, document: Document) -> None:
        item = QTreeWidgetItem([document.name])
        if document.source_path is not None:
            item.setToolTip(0, str(document.source_path))
        self.document_tree.addTopLevelItem(item)
        self._document_items.append((item, document))
        for page in document.pages:
            child = QTreeWidgetItem([self._page_item_text(page)])
            child.setIcon(0, make_thumbnail_icon(page.image_path))
            if page.image_path is not None:
                child.setToolTip(0, str(page.image_path))
            item.addChild(child)
            self._page_entries.append((child, document, page))
        item.setExpanded(True)

    @staticmethod
    def _page_item_text(page: Page) -> str:
        return f"Страница {page.number} — {page.status}"

    def _find_page_entry(
        self,
        item: QTreeWidgetItem,
    ) -> tuple[QTreeWidgetItem, Document, Page] | None:
        for entry in self._page_entries:
            if entry[0] is item:
                return entry
        return None

    def _find_page_item(self, page: Page) -> QTreeWidgetItem | None:
        for item, _document, entry_page in self._page_entries:
            if entry_page is page:
                return item
        return None

    def _refresh_page_item(self, page: Page) -> None:
        item = self._find_page_item(page)
        if item is not None:
            item.setText(0, self._page_item_text(page))

    def _on_current_item_changed(
        self,
        current: QTreeWidgetItem | None,
        previous: QTreeWidgetItem | None,
    ) -> None:
        del previous
        if current is None:
            self._session.select_page(None)
            self._show_page(None)
            return

        entry = self._find_page_entry(current)
        if entry is not None:
            _item, _document, page = entry
            self._session.select_page(page)
            self._show_page(page)
            return

        for document_item, document in self._document_items:
            if document_item is current:
                if document.pages:
                    first_item = self._find_page_item(document.pages[0])
                    if first_item is not None:
                        self.document_tree.setCurrentItem(first_item)
                else:
                    self._session.select_page(None)
                    self._show_page(None)
                return

    def _show_page(self, page: Page | None) -> None:
        if page is None:
            self.page_viewer.set_page_image(None)
            self.page_viewer.set_placeholder_message("Выберите страницу для просмотра")
            self.transcription_editor.set_text("")
            self._update_editor_enabled()
            self.operation_label.setText("Страница не выбрана")
            return

        self._update_editor_enabled()
        self.transcription_editor.set_text(page.display_text)
        loaded = self.page_viewer.set_page_image(page.image_path, page.rotation)
        if not loaded and page.image_path is None:
            self.page_viewer.set_placeholder_message("Изображение страницы недоступно")
        self.operation_label.setText(f"Страница {page.number}")

    def _on_user_text_changed(self, text: str) -> None:
        page = self._session.selected_page
        if page is None:
            return
        self._session.update_page_text(page, text)
        self._refresh_page_item(page)
        self._refresh_progress()
        self._update_action_states()
        self._schedule_autosave()

    def _on_viewer_rotation_changed(self, rotation: int) -> None:
        page = self._session.selected_page
        if page is None:
            return
        self._session.set_page_rotation(page, rotation)
        self._refresh_page_item(page)
        self._set_message(f"Страница повёрнута: {rotation}°")
        self._schedule_autosave()

    def _on_recognize_clicked(self) -> None:
        if self._busy or not self._session.has_pages():
            return
        if self._recognition_service is None:
            self._set_message("Распознавание недоступно: модели не подключены")
            return
        pages = [
            page
            for page in self._session.pages
            if page.status not in {PageStatus.DONE, PageStatus.USER_CORRECTED}
        ]
        if not pages:
            self._set_message("Все страницы уже распознаны")
            return
        if not self._ensure_models_ready_for_recognition():
            return
        if not self._confirm_normalization_warning_once():
            self._set_message("Распознавание отменено")
            return
        self._run_recognition(pages)

    def _ensure_models_ready_for_recognition(self) -> bool:
        if self._models_ready_provider is None:
            return True
        try:
            ready = bool(self._models_ready_provider())
        except Exception as exc:  # noqa: BLE001 - проверка не должна ронять окно
            logger.warning(
                "Models readiness check failed: code=models_check_error error_type=%s",
                type(exc).__name__,
            )
            ready = False
        if ready:
            return True
        self._set_message(MODELS_NOT_READY_MESSAGE)
        self._open_models_manager_dialog()
        return False

    def _on_models_manager_triggered(self) -> None:
        self._open_models_manager_dialog()

    def _open_models_manager_dialog(self) -> None:
        if self._busy:
            return
        if self._open_models_manager is None:
            self._set_message(MODELS_MANAGER_UNAVAILABLE_MESSAGE)
            return
        try:
            self._open_models_manager()
        except Exception as exc:  # noqa: BLE001 - сбой открытия окна не роняет приложение
            logger.warning(
                "Models manager open failed: code=ui_error error_type=%s",
                type(exc).__name__,
            )
            self._set_message(MODELS_MANAGER_OPEN_ERROR_MESSAGE)

    def _confirm_normalization_warning_once(self) -> bool:
        settings = self._settings_store.load()
        if settings.normalization_warning_shown:
            return True
        confirmed = self._confirm_normalization_warning()
        settings.normalization_warning_shown = True
        try:
            self._settings_store.save(settings)
        except OSError as exc:
            logger.warning(
                "Settings save failed: code=write_error error_type=%s",
                type(exc).__name__,
            )
        return confirmed

    def _run_recognition(self, pages: Sequence[Page]) -> None:
        service = self._recognition_service
        if service is None:
            return
        self._busy = True
        self._cancel_requested = False
        self._last_progress = RecognitionProgress(
            total_pages=len(pages),
            stage="starting",
        )
        self._update_action_states()
        self._set_message("Идёт распознавание...")
        self.operation_label.setText("Подготовка")

        thread = QThread(self)
        worker = RecognitionWorker(service, pages)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.status_changed.connect(self._on_recognition_status_changed)
        worker.progress_changed.connect(self._on_recognition_progress)
        worker.failed.connect(self._on_recognition_failed)
        worker.finished.connect(self._on_recognition_finished)
        # Worker удаляется в главном потоке после thread.finished. Раньше здесь
        # был worker.deleteLater: удаление Python-обёртки в рабочем потоке
        # могло одновременно требовать GIL, пока главный поток в деструкторе
        # QThread ждал завершения потока, что давало взаимную блокировку.
        worker.finished.connect(thread.quit)
        thread.finished.connect(self._on_worker_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._worker = worker
        self._worker_thread = thread
        thread.start()

    def _on_recognition_status_changed(self, page: Page) -> None:
        self._ensure_gui_thread()
        self._refresh_page_item(page)
        self._refresh_progress()
        self.operation_label.setText(f"Страница {page.number}: {page.status}")

    def _on_recognition_progress(self, progress: RecognitionProgress) -> None:
        self._ensure_gui_thread()
        self._last_progress = progress
        total = max(1, progress.total_pages)
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(min(progress.completed_pages, total))
        self.progress_bar.setFormat(
            f"{progress.completed_pages} / {progress.total_pages}"
        )
        self.operation_label.setText(progress.operation_label)

    def _on_recognition_failed(self, title: str, message: str) -> None:
        self._ensure_gui_thread()
        self._error_reporter(title, message)
        self._set_message(message)

    def _on_recognition_finished(
        self,
        run_result: RecognitionRunResult | None,
    ) -> None:
        self._ensure_gui_thread()
        self._busy = False
        self._cancel_requested = False
        self._update_action_states()
        self._refresh_progress()
        selected = self._session.selected_page
        if selected is not None:
            self.transcription_editor.set_text(selected.display_text)
        if run_result is not None:
            if run_result.cancelled or (
                run_result.cancelled_count and not run_result.failed
            ):
                self._set_message(
                    f"Распознавание отменено: готово {run_result.succeeded}"
                )
                self.operation_label.setText("Отменено")
            elif run_result.failed:
                self._set_message(self._failed_recognition_message(run_result))
                self.operation_label.setText("Ошибка")
            else:
                self._set_message(
                    f"Распознавание завершено: готово {run_result.succeeded}"
                )
        self._schedule_autosave()

    def _on_worker_thread_finished(self) -> None:
        sender = self.sender()
        if sender is self._worker_thread:
            self._worker = None
            self._worker_thread = None

    @staticmethod
    def _ensure_gui_thread() -> None:
        app = QApplication.instance()
        if app is None:
            return
        if QThread.currentThread() is not app.thread():
            logger.warning("UI update ignored: code=wrong_thread")

    def _ask_normalization_warning(self) -> bool:
        QMessageBox.information(
            self,
            NORMALIZATION_WARNING_TITLE,
            NORMALIZATION_WARNING_TEXT,
        )
        return True

    def _on_cancel_clicked(self) -> None:
        if not self._busy or self._cancel_requested:
            return
        self._cancel_requested = True
        worker = self._worker
        if worker is not None:
            worker.request_cancel()
        self._set_message("Отмена обработки...")
        self._update_action_states()

    def _on_save_txt_clicked(self) -> None:
        if self._busy or not self._session.has_pages():
            return
        request = self._export_request_provider(
            self._session.project,
            self._session.selected_page,
        )
        if request is None:
            self._set_message("Экспорт отменён")
            return
        result = run_export(
            self._session.project,
            self._session.selected_page,
            request,
            writer=self._text_writer,
            confirm_overwrite=self._confirm_overwrite,
        )
        if result.files:
            self._last_export_dir = result.directory
        if result.error_message:
            self._error_reporter("Ошибка экспорта", result.error_message)
            self._set_message(result.error_message)
        elif result.files:
            message = f"Экспортировано файлов: {len(result.files)}"
            if result.skipped:
                message += f", пропущено: {len(result.skipped)}"
            self._set_message(message)
        elif result.skipped:
            self._set_message("Экспорт отменён: существующие файлы не изменены")
        else:
            self._set_message("Экспорт не выполнен")
        self._update_action_states()

    def _ask_export_request(
        self,
        project: DocumentProject,
        selected_page: Page | None,
    ) -> ExportRequest | None:
        mode_labels = [
            ("Выбранная страница", ExportMode.PAGE),
            ("Выбранный документ", ExportMode.DOCUMENT),
            ("Весь проект в один TXT", ExportMode.PROJECT),
            ("Каждый документ в отдельный TXT", ExportMode.EACH_DOCUMENT),
        ]
        labels = [label for label, _mode in mode_labels]
        choice, accepted = QInputDialog.getItem(
            self,
            "Сохранить TXT",
            "Что экспортировать:",
            labels,
            0,
            False,
        )
        if not accepted:
            return None
        mode = dict(mode_labels).get(choice, ExportMode.DOCUMENT)

        selected_document: Document | None = None
        if selected_page is not None:
            for document in project.documents:
                if any(page is selected_page for page in document.pages):
                    selected_document = document
                    break
        if selected_document is None and len(project.documents) == 1:
            selected_document = project.documents[0]

        initial_dir = str(self._last_export_dir) if self._last_export_dir else ""
        if mode is ExportMode.EACH_DOCUMENT:
            directory = QFileDialog.getExistingDirectory(
                self,
                "Выберите папку для экспорта TXT",
                initial_dir,
            )
            if not directory:
                return None
            return ExportRequest(mode=mode, destination=Path(directory))

        if mode is ExportMode.PAGE and selected_page is not None and selected_document is not None:
            suggested_name = default_page_filename(selected_document, selected_page)
        elif mode is ExportMode.PAGE:
            self._set_message("Сначала выберите страницу для экспорта")
            return None
        elif mode is ExportMode.PROJECT:
            suggested_name = default_project_filename(project)
        elif selected_document is not None:
            suggested_name = default_document_filename(selected_document)
        else:
            suggested_name = "документ.txt"

        initial_path = (
            str(Path(initial_dir) / suggested_name) if initial_dir else suggested_name
        )
        selected, _filter = QFileDialog.getSaveFileName(
            self,
            "Сохранить TXT",
            initial_path,
            "Текстовый файл (*.txt)",
        )
        if not selected:
            return None
        destination = Path(selected)
        if not destination.suffix:
            destination = destination.with_suffix(".txt")
        return ExportRequest(mode=mode, destination=destination)

    def _ask_overwrite_confirmation(self, path: Path) -> bool:
        answer = QMessageBox.question(
            self,
            "Файл уже существует",
            f"Файл «{path.name}» уже существует. Перезаписать его?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _on_open_result_folder_clicked(self) -> None:
        if self._last_export_dir is None:
            self._set_message("Папка результата ещё не создана")
            return
        self._open_result_folder(self._last_export_dir)

    def _open_folder_with_desktop(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _update_action_states(self) -> None:
        has_pages = self._session.has_pages()
        self.add_files_button.setEnabled(not self._busy)
        self.models_action.setEnabled(not self._busy)
        self.recognize_button.setEnabled(has_pages and not self._busy)
        self.cancel_button.setEnabled(self._busy and not self._cancel_requested)
        self.save_txt_button.setEnabled(has_pages and not self._busy)
        self.open_result_folder_button.setEnabled(
            self._last_export_dir is not None and not self._busy
        )
        self._update_editor_enabled()

    def _update_editor_enabled(self) -> None:
        self.transcription_editor.setEnabled(
            not self._busy and self._session.selected_page is not None
        )

    def _page_location_label(self, page: Page) -> str:
        for document in self._session.project.documents:
            if any(candidate is page for candidate in document.pages):
                return f"Файл «{document.name}», страница {page.number}"
        return f"Страница {page.number}"

    def _failed_recognition_message(self, run_result: RecognitionRunResult) -> str:
        failures = [
            result
            for result in run_result.results
            if not result.success and not result.cancelled
        ]
        message = (
            "Распознавание завершено: готово "
            f"{run_result.succeeded}, ошибок {run_result.failed}."
        )
        if failures and all(
            result.error_code == MODELS_UNAVAILABLE_ERROR for result in failures
        ):
            return (
                "Распознавание не выполнено: модели недоступны. Откройте «Модели → "
                "Загрузка моделей и каталог...», скачайте модели и повторите распознавание."
            )
        if failures:
            first = failures[0]
            reason = first.error_message or "Не удалось обработать страницу."
            message += f" {self._page_location_label(first.page)}: {reason}"
            remaining = len(failures) - 1
            if remaining > 0:
                message += f" И ещё страниц с ошибкой: {remaining}."
            message += " Проверьте файл и повторите распознавание."
        return message

    def _refresh_progress(self) -> None:
        pages = self._session.pages
        total = len(pages)
        completed = sum(
            1
            for page in pages
            if page.status in {PageStatus.DONE, PageStatus.USER_CORRECTED}
        )
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(completed)
        self.progress_bar.setFormat(f"{completed} / {total}")

    def _set_message(self, message: str) -> None:
        self.message_label.setText(message)
        self.statusBar().showMessage(message)

    def _ask_duplicate_confirmation(self, path: Path) -> bool:
        answer = QMessageBox.question(
            self,
            "Повторное добавление",
            f"Файл «{path.name}» уже добавлен. Добавить его ещё раз?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _show_error_message(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)

    def _restore_project_if_available(self) -> None:
        if self._project_path is None:
            return
        result = load_project(self._project_repository, self._project_path)
        if result.missing:
            return
        if result.project is None:
            message = result.error_message or "Не удалось открыть проект."
            self._set_message(message)
            self._error_reporter("Ошибка проекта", message)
            return
        self._session = ProjectSession(result.project)
        self._apply_model_versions(self._session.project, overwrite=False)
        self._document_items.clear()
        self._page_entries.clear()
        for document in result.project.documents:
            self._append_document_item(document)
        pages = self._session.pages
        if pages:
            first_page = pages[0]
            self._session.select_page(first_page)
            item = self._find_page_item(first_page)
            if item is not None:
                self.document_tree.setCurrentItem(item)
            else:
                self._show_page(first_page)
        self._set_message(f"Проект восстановлен: страниц {len(pages)}")

    def _apply_model_versions(self, project: DocumentProject, *, overwrite: bool) -> None:
        if not self._model_versions:
            return
        if overwrite:
            project.model_versions.update(self._model_versions)
            return
        for key, revision in self._model_versions.items():
            project.model_versions.setdefault(key, revision)

    def _schedule_autosave(self) -> None:
        if self._project_path is None:
            return
        delay = self._autosave.mark_dirty()
        self._autosave_timer.stop()
        self._autosave_timer.start(delay)

    def _on_autosave_timeout(self) -> None:
        self._autosave.flush()

    def _perform_autosave(self) -> None:
        if self._project_path is None:
            return
        result = save_project(
            self._session.project,
            self._project_repository,
            self._project_path,
        )
        if not result.success:
            self._set_message(result.error_message or "Не удалось сохранить проект.")

    def _flush_pending_autosave(self) -> None:
        self._autosave_timer.stop()
        self._autosave.flush()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stop_recognition_worker()
        self._flush_pending_autosave()
        if self._workspace is not None:
            self._workspace.cleanup()
        super().closeEvent(event)

    def _stop_recognition_worker(self) -> None:
        worker = self._worker
        thread = self._worker_thread
        if worker is not None:
            worker.request_cancel()
        if thread is None:
            return
        if thread.isRunning():
            thread.quit()
            # wait() освобождает GIL, позволяя рабочему потоку корректно
            # завершить текущую операцию и выйти из своего цикла событий.
            if not thread.wait(5000):
                logger.warning(
                    "Recognition worker did not stop in time: code=worker_stop_timeout"
                )
                return
        # Даём главному потоку обработать отложенные сигналы завершения,
        # чтобы ссылки на worker и QThread были освобождены до закрытия окна.
        QApplication.processEvents()
