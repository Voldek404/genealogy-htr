"""GUI-тесты этапа 3: кнопка «Сохранить TXT» и папка результата."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtWidgets import QApplication

from genealogy_htr.application.export_text import ExportMode, ExportRequest
from genealogy_htr.application.import_result import ImportResult
from genealogy_htr.domain import Document, Page, PageStatus
from genealogy_htr.ui.main_window import MainWindow


class FakeScenario:
    def __init__(self, documents: Sequence[Document]) -> None:
        self._documents = list(documents)

    def import_files(self, paths: Sequence[Path]) -> ImportResult:
        return ImportResult(documents=list(self._documents))


def _project_documents() -> list[Document]:
    return [
        Document(
            name="метрика 1850.pdf",
            pages=[
                Page(number=1, machine_text="Первый лист", status=PageStatus.DONE),
                Page(
                    number=2,
                    machine_text="Второй лист",
                    corrected_text="Второй исправлен",
                    status=PageStatus.USER_CORRECTED,
                ),
            ],
        ),
        Document(
            name="исповедка.pdf",
            pages=[Page(number=1, machine_text="Третий лист", status=PageStatus.DONE)],
        ),
    ]


def _window(
    tmp_path: Path,
    *,
    request: ExportRequest | None = None,
    errors: list[tuple[str, str]] | None = None,
    opened_folders: list[Path] | None = None,
    confirm_overwrite=None,
    text_writer=None,
    documents: Sequence[Document] | None = None,
) -> MainWindow:
    error_list = errors if errors is not None else []
    folder_list = opened_folders if opened_folders is not None else []
    return MainWindow(
        scenario=FakeScenario(documents if documents is not None else _project_documents()),
        working_directory=tmp_path / "work",
        file_dialog=lambda: [],
        error_reporter=lambda title, message: error_list.append((title, message)),
        open_result_folder=lambda path: folder_list.append(path),
        export_request_provider=lambda project, page: request,
        confirm_overwrite=confirm_overwrite or (lambda path: False),
        text_writer=text_writer,
    )


def test_save_txt_exports_project_and_open_result_folder_uses_last_export_dir(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    target = tmp_path / "out" / "результат.txt"
    opened: list[Path] = []
    window = _window(
        tmp_path,
        request=ExportRequest(mode=ExportMode.PROJECT, destination=target),
        opened_folders=opened,
    )
    try:
        window.import_paths([Path("метрика 1850.pdf")])
        assert window.open_result_folder_button.isEnabled() is False

        window.save_txt_button.click()

        assert target.exists()
        assert target.read_text(encoding="utf-8") == (
            "--- Страница 1 ---\nПервый лист\n"
            "--- Страница 2 ---\nВторой исправлен\n"
            "--- Страница 3 ---\nТретий лист"
        )
        assert window.open_result_folder_button.isEnabled() is True
        window.open_result_folder_button.click()
        assert opened == [tmp_path / "out"]
    finally:
        window.close()


def test_save_txt_selected_page_has_no_marker(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    target = tmp_path / "page.txt"
    window = _window(
        tmp_path,
        request=ExportRequest(mode=ExportMode.PAGE, destination=target),
    )
    try:
        window.import_paths([Path("метрика 1850.pdf")])
        window.save_txt_button.click()
        assert target.read_text(encoding="utf-8") == "Первый лист"
    finally:
        window.close()


def test_save_txt_each_document_writes_directory(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    destination = tmp_path / "txt"
    opened: list[Path] = []
    window = _window(
        tmp_path,
        request=ExportRequest(mode=ExportMode.EACH_DOCUMENT, destination=destination),
        opened_folders=opened,
    )
    try:
        window.import_paths([Path("метрика 1850.pdf")])
        window.save_txt_button.click()
        assert (destination / "метрика 1850.txt").exists()
        assert (destination / "исповедка.txt").exists()
        window.open_result_folder_button.click()
        assert opened == [destination]
    finally:
        window.close()


def test_save_txt_requires_overwrite_confirmation(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    target = tmp_path / "result.txt"
    target.write_text("старое", encoding="utf-8")
    errors: list[tuple[str, str]] = []
    window = _window(
        tmp_path,
        request=ExportRequest(mode=ExportMode.PROJECT, destination=target),
        errors=errors,
        confirm_overwrite=lambda path: False,
    )
    try:
        window.import_paths([Path("метрика 1850.pdf")])
        window.save_txt_button.click()
        assert target.read_text(encoding="utf-8") == "старое"
        assert errors == []
        assert window.open_result_folder_button.isEnabled() is False
        assert "не изменены" in window.message_label.text()
    finally:
        window.close()

    accepted = _window(
        tmp_path,
        request=ExportRequest(mode=ExportMode.PROJECT, destination=target),
        confirm_overwrite=lambda path: True,
    )
    try:
        accepted.import_paths([Path("метрика 1850.pdf")])
        accepted.save_txt_button.click()
        assert target.read_text(encoding="utf-8").startswith("--- Страница 1 ---")
    finally:
        accepted.close()


def test_save_txt_cancel_and_write_error_are_reported_in_ui(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    cancelled = _window(tmp_path, request=None)
    try:
        cancelled.import_paths([Path("метрика 1850.pdf")])
        cancelled.save_txt_button.click()
        assert cancelled.message_label.text() == "Экспорт отменён"
    finally:
        cancelled.close()

    class FailingWriter:
        def write_text(self, path: Path, text: str) -> None:
            raise OSError("disk full")

    errors: list[tuple[str, str]] = []
    failing = _window(
        tmp_path,
        request=ExportRequest(mode=ExportMode.PROJECT, destination=tmp_path / "x.txt"),
        errors=errors,
        text_writer=FailingWriter(),
    )
    try:
        failing.import_paths([Path("метрика 1850.pdf")])
        failing.save_txt_button.click()
        assert len(errors) == 1
        assert errors[0][0] == "Ошибка экспорта"
        assert "проверьте права" in errors[0][1]
        assert failing.open_result_folder_button.isEnabled() is False
    finally:
        failing.close()
