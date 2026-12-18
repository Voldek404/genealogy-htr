"""Главное окно приложения."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from genealogy_htr.application.duplicate_detection import select_paths_for_import
from genealogy_htr.application.import_documents import ImportScenario
from genealogy_htr.application.import_result import ImportResult
from genealogy_htr.application.supported_formats import SUPPORTED_EXTENSIONS
from genealogy_htr.domain import Document, DocumentProject
from genealogy_htr.infrastructure.import_service import create_import_scenario
from genealogy_htr.infrastructure.working_directory import SessionWorkingDirectory


class MainWindow(QMainWindow):
    """Главное окно: выбор файлов, дерево документов и рабочее состояние сеанса."""

    def __init__(
        self,
        *,
        scenario: ImportScenario | None = None,
        working_directory: Path | None = None,
        file_dialog: Callable[[], Sequence[str | Path]] | None = None,
        confirm_duplicate: Callable[[Path], bool] | None = None,
        error_reporter: Callable[[str, str], None] | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Genealogy HTR")
        self.setMinimumSize(1000, 700)

        self._workspace: SessionWorkingDirectory | None = None
        if working_directory is None:
            self._workspace = SessionWorkingDirectory.create()
            self._working_directory = self._workspace.path
        else:
            self._working_directory = Path(working_directory)

        self._scenario: ImportScenario = (
            scenario if scenario is not None else create_import_scenario(self._working_directory)
        )
        self._file_dialog = file_dialog or self._open_file_dialog
        self._confirm_duplicate = confirm_duplicate or self._ask_duplicate_confirmation
        self._error_reporter = error_reporter or self._show_error_message
        self._project = DocumentProject(name="Проект")

        self._build_ui()

    @property
    def working_directory(self) -> Path:
        """Рабочий каталог текущего сеанса."""
        return self._working_directory

    @property
    def project(self) -> DocumentProject:
        """Текущий проект с импортированными документами."""
        return self._project

    def _build_ui(self) -> None:
        central = QWidget(self)
        root_layout = QVBoxLayout(central)

        top_bar = QHBoxLayout()
        self.add_files_button = QPushButton("Добавить файлы", central)
        self.add_files_button.setObjectName("addFilesButton")
        self.add_files_button.clicked.connect(self._on_add_files_clicked)
        top_bar.addWidget(self.add_files_button)
        top_bar.addStretch(1)
        root_layout.addLayout(top_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self.document_tree = QTreeWidget(splitter)
        self.document_tree.setObjectName("documentTree")
        self.document_tree.setHeaderLabel("Документы")

        self.page_placeholder = QLabel("Выберите страницу для просмотра", splitter)
        self.page_placeholder.setObjectName("pagePlaceholder")
        self.page_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)

        splitter.addWidget(self.document_tree)
        splitter.addWidget(self.page_placeholder)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([320, 680])
        root_layout.addWidget(splitter, 1)

        self.setCentralWidget(central)
        self.statusBar().showMessage("Готово")

    def _open_file_dialog(self) -> list[str]:
        patterns = " ".join(f"*{extension}" for extension in SUPPORTED_EXTENSIONS)
        file_filter = f"Поддерживаемые документы ({patterns});;Все файлы (*)"
        selected, _ = QFileDialog.getOpenFileNames(self, "Добавить файлы", "", file_filter)
        return list(selected)

    def _on_add_files_clicked(self) -> None:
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
            self._project.documents,
            self._confirm_duplicate,
        )
        if not selection.accepted:
            self.statusBar().showMessage("Новые файлы не выбраны")
            return ImportResult()

        result = self._scenario.import_files(selection.accepted)
        for document in result.documents:
            self._project.add_document(document)
            self._append_document_item(document)

        if result.errors:
            message = "\n".join(error.message for error in result.errors)
            self._error_reporter("Ошибка импорта", message)
            self.statusBar().showMessage(
                f"Импорт завершён с ошибками: {len(result.errors)}"
            )
        elif result.documents:
            self.statusBar().showMessage(
                f"Импортировано документов: {len(result.documents)}"
            )
        return result

    def _append_document_item(self, document: Document) -> None:
        item = QTreeWidgetItem([document.name])
        if document.source_path is not None:
            item.setToolTip(0, str(document.source_path))
        for page in document.pages:
            child = QTreeWidgetItem([f"Страница {page.number} — {page.status}"])
            item.addChild(child)
        self.document_tree.addTopLevelItem(item)
        item.setExpanded(True)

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

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._workspace is not None:
            self._workspace.cleanup()
        super().closeEvent(event)
