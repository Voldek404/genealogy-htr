"""GUI-тесты этапа 2: автосохранение, восстановление и постоянный каталог данных."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from genealogy_htr.application.import_result import ImportResult
from genealogy_htr.domain import Document, DocumentProject, PageStatus
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.ui.main_window import MainWindow
from tests.helpers import create_image


class EmptyScenario:
    def import_files(self, paths: Sequence[Path]) -> ImportResult:
        return ImportResult(documents=[Document(name=Path(path).name) for path in paths])


class FailingSaveRepository:
    def load(self, path: Path) -> DocumentProject:
        raise FileNotFoundError(path)

    def save(self, project: DocumentProject, path: Path) -> None:
        raise OSError("disk full")


def _window(
    tmp_path: Path,
    *,
    file_dialog: Sequence[str] | None = None,
    errors: list[tuple[str, str]] | None = None,
    **kwargs: object,
) -> MainWindow:
    return MainWindow(
        scenario=EmptyScenario(),
        working_directory=tmp_path / "work",
        file_dialog=lambda: list(file_dialog or []),
        error_reporter=(lambda title, message: errors.append((title, message)))
        if errors is not None
        else (lambda title, message: None),
        **kwargs,  # type: ignore[arg-type]
    )


def test_autosave_writes_within_two_seconds_after_edit(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "source" / "scan.png")
    project_file = tmp_path / "project.ghtr"
    window = MainWindow(
        working_directory=tmp_path / "work",
        project_path=project_file,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
    )
    try:
        window.add_files_button.click()
        window.transcription_editor.text_edit.setPlainText("Ручная правка")

        QTest.qWait(1200)

        assert project_file.exists()
        saved = json.loads(project_file.read_text(encoding="utf-8"))
        page = saved["documents"][0]["pages"][0]
        assert page["corrected_text"] == "Ручная правка"
        assert page["status"] == PageStatus.USER_CORRECTED.value
    finally:
        window.close()


def test_continuous_edits_do_not_postpone_autosave_past_max_delay(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png")
    project_file = tmp_path / "project.ghtr"
    window = MainWindow(
        working_directory=tmp_path / "work",
        project_path=project_file,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
        autosave_debounce_ms=400,
        autosave_max_delay_ms=500,
    )
    try:
        window.add_files_button.click()
        QTest.qWait(650)
        assert project_file.exists()

        window.transcription_editor.text_edit.setPlainText("Первое")
        QTest.qWait(250)
        window.transcription_editor.text_edit.setPlainText("Второе")
        QTest.qWait(350)

        saved = json.loads(project_file.read_text(encoding="utf-8"))
        assert saved["documents"][0]["pages"][0]["corrected_text"] == "Второе"
    finally:
        window.close()


def test_persistent_data_directory_restores_project_after_restart(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    source = create_image(tmp_path / "source" / "скан 1.png")
    first = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
        autosave_debounce_ms=50,
    )
    try:
        first.add_files_button.click()
        page = first.project.documents[0].pages[0]
        assert page.image_path is not None
        working_path = page.image_path
        assert data_dir.resolve() in working_path.resolve().parents
        assert first.project_path == data_dir / "projects" / "current.ghtr"

        first.transcription_editor.text_edit.setPlainText("Исправлено после распознавания")
        first.page_viewer.rotate_clockwise()
        QTest.qWait(150)
    finally:
        first.close()

    assert working_path.exists()
    assert (data_dir / "projects" / "current.ghtr").exists()

    second = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [],
        error_reporter=lambda title, message: None,
    )
    try:
        assert len(second.project.documents) == 1
        restored_document = second.project.documents[0]
        assert restored_document.name == "скан 1.png"
        assert len(restored_document.pages) == 1
        restored_page = restored_document.pages[0]
        assert restored_page.corrected_text == "Исправлено после распознавания"
        assert restored_page.status is PageStatus.USER_CORRECTED
        assert restored_page.rotation == 90
        assert restored_page.image_path == working_path
        assert restored_page.image_path.exists()
        assert second.selected_page is restored_page
        assert second.page_viewer.has_image is True
        assert second.page_viewer.rendered_rotation == 90
        assert second.transcription_editor.text == "Исправлено после распознавания"
    finally:
        second.close()


def test_deleted_source_uses_saved_working_copy_and_missing_copy_shows_placeholder(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    source = create_image(tmp_path / "source.png")
    first = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
    )
    try:
        first.add_files_button.click()
        working_path = first.project.documents[0].pages[0].image_path
        assert working_path is not None
    finally:
        first.close()

    assert working_path.exists()
    source.unlink()

    second = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [],
        error_reporter=lambda title, message: None,
    )
    try:
        restored_page = second.project.documents[0].pages[0]
        assert second.page_viewer.has_image is True
        assert restored_page.source_path == source.resolve()
    finally:
        second.close()

    working_path.unlink()

    third = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [],
        error_reporter=lambda title, message: None,
    )
    try:
        assert len(third.project.documents) == 1
        assert third.page_viewer.has_image is False
        assert third.page_viewer.is_placeholder_shown is True
        assert "недоступно" in third.page_viewer.placeholder_text
    finally:
        third.close()


def test_corrupted_project_file_reports_controlled_error(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = tmp_path / "broken.ghtr"
    project_file.write_text("{broken", encoding="utf-8")
    errors: list[tuple[str, str]] = []
    window = _window(tmp_path, project_path=project_file, errors=errors)
    try:
        assert window.project.documents == []
        assert len(errors) == 1
        assert errors[0][0] == "Ошибка проекта"
        assert errors[0][1]
        assert "поврежд" in errors[0][1].lower()
    finally:
        window.close()

    assert project_file.read_text(encoding="utf-8") == "{broken"


def test_autosave_failure_shows_message_and_logs_without_document_text(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    log_path = configure_logging(tmp_path / "logs")
    try:
        source = create_image(tmp_path / "scan.png")
        secret_text = "СЕКРЕТНЫЙ_ТЕКСТ_ДЛЯ_ЛОГА"
        project_file = tmp_path / "project.ghtr"
        window = MainWindow(
            working_directory=tmp_path / "work",
            project_path=project_file,
            project_repository=FailingSaveRepository(),
            file_dialog=lambda: [str(source)],
            error_reporter=lambda title, message: None,
            autosave_debounce_ms=50,
        )
        try:
            window.add_files_button.click()
            window.transcription_editor.text_edit.setPlainText(secret_text)
            QTest.qWait(200)

            assert "Не удалось сохранить проект" in window.message_label.text()
            assert not project_file.exists()
        finally:
            window.close()

        log_text = log_path.read_text(encoding="utf-8")
        assert secret_text not in log_text
        assert str(project_file) in log_text
        assert "code=write_error" in log_text
        assert "error_type=OSError" in log_text
    finally:
        reset_logging()


def test_closing_window_flushes_pending_changes(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png")
    project_file = tmp_path / "project.ghtr"
    window = MainWindow(
        working_directory=tmp_path / "work",
        project_path=project_file,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
        autosave_debounce_ms=2000,
        autosave_max_delay_ms=2000,
    )
    try:
        window.add_files_button.click()
        window.transcription_editor.text_edit.setPlainText("Перед закрытием")
        assert not project_file.exists()
    finally:
        window.close()

    saved = json.loads(project_file.read_text(encoding="utf-8"))
    assert saved["documents"][0]["pages"][0]["corrected_text"] == "Перед закрытием"


def test_project_stores_pinned_model_versions_and_restores_them(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    source = create_image(tmp_path / "scan.png")
    versions = {"segmenter": "rev-segmenter", "recognizer": "rev-recognizer"}
    first = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
        autosave_debounce_ms=50,
        model_versions=versions,
    )
    try:
        first.add_files_button.click()
        QTest.qWait(150)
        assert first.project.model_versions == versions
    finally:
        first.close()

    saved = json.loads(
        (data_dir / "projects" / "current.ghtr").read_text(encoding="utf-8")
    )
    assert saved["model_versions"] == versions

    second = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [],
        error_reporter=lambda title, message: None,
        model_versions={"segmenter": "rev-new"},
    )
    try:
        assert second.project.model_versions == {
            "segmenter": "rev-segmenter",
            "recognizer": "rev-recognizer",
        }
    finally:
        second.close()

    (data_dir / "projects" / "current.ghtr").unlink()
    fresh = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [],
        error_reporter=lambda title, message: None,
        model_versions=versions,
    )
    try:
        assert fresh.project.model_versions == versions
    finally:
        fresh.close()
