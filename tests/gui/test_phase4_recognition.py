"""GUI-тесты этапа 4: предупреждение о нормализации, распознавание и E2E-сценарий."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from genealogy_htr.application.export_text import ExportMode, ExportRequest
from genealogy_htr.application.recognize_pages import (
    RecognitionConfig,
    RecognitionModels,
    RecognitionService,
)
from genealogy_htr.domain import DocumentProject, PageStatus
from genealogy_htr.infrastructure.image_preprocessing import PillowImagePreprocessor
from genealogy_htr.ui.main_window import MainWindow
from tests.fakes import FakePageSegmenter, FakeTextRecognizer
from tests.helpers import create_image, create_pdf, file_sha256


def _wait_until_idle(window: MainWindow, timeout_ms: int = 5000) -> None:
    elapsed = 0
    while window.is_busy and elapsed < timeout_ms:
        QTest.qWait(10)
        elapsed += 10
    assert window.is_busy is False, "Фоновая задача не завершилась вовремя"


def _service(
    *,
    segmenter: Any = None,
    recognizer: Any = None,
    config: RecognitionConfig | None = None,
    factory_calls: list[int] | None = None,
) -> RecognitionService:
    calls = factory_calls if factory_calls is not None else []
    seg = segmenter if segmenter is not None else FakePageSegmenter()
    rec = recognizer if recognizer is not None else FakeTextRecognizer()

    def factory() -> RecognitionModels:
        calls.append(1)
        return RecognitionModels(segmenter=seg, recognizer=rec)

    return RecognitionService(
        model_factory=factory,
        preprocessor=PillowImagePreprocessor(),
        config=config,
    )


def _window(
    data_dir: Path,
    *,
    files: list[Path] | None = None,
    service: RecognitionService | None = None,
    warning_callback: Callable[[], bool] | None = None,
    export_request_provider: Callable[[DocumentProject, Any], ExportRequest | None]
    | None = None,
    opened_folders: list[Path] | None = None,
) -> MainWindow:
    warnings = warning_callback if warning_callback is not None else (lambda: True)
    opened = opened_folders if opened_folders is not None else []
    return MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [str(path) for path in (files or [])],
        error_reporter=lambda title, message: None,
        recognition_service=service,
        confirm_normalization_warning=warnings,
        export_request_provider=export_request_provider,
        confirm_overwrite=lambda path: True,
        open_result_folder=lambda path: opened.append(path),
        autosave_debounce_ms=50,
    )


def test_normalization_warning_is_shown_once_persisted_and_not_in_project(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    first_source = create_image(tmp_path / "source" / "scan1.png", size=(200, 120))
    warnings_one: list[int] = []
    service_one = _service()
    first = _window(
        data_dir,
        files=[first_source],
        service=service_one,
        warning_callback=lambda: warnings_one.append(1) or True,
    )
    try:
        first.add_files_button.click()
        first.recognize_button.click()
        _wait_until_idle(first)

        assert len(warnings_one) == 1
        page = first.project.documents[0].pages[0]
        assert page.status is PageStatus.DONE
        assert "Строка" in first.transcription_editor.text
        assert "Готово" in first.document_tree.topLevelItem(0).child(0).text(0)

        QTest.qWait(200)
        raw_project = (data_dir / "projects" / "current.ghtr").read_text(encoding="utf-8")
        assert "normalization_warning_shown" not in raw_project
        settings = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
        assert settings["normalization_warning_shown"] is True
    finally:
        first.close()

    second_source = create_image(tmp_path / "source" / "scan2.png", size=(180, 100))
    warnings_two: list[int] = []
    second = _window(
        data_dir,
        files=[second_source],
        service=_service(),
        warning_callback=lambda: warnings_two.append(1) or True,
    )
    try:
        second.add_files_button.click()
        second.recognize_button.click()
        _wait_until_idle(second)

        assert warnings_two == []
        restored_page = second.project.documents[0].pages[0]
        assert restored_page.status is PageStatus.DONE
        new_page = second.project.documents[-1].pages[0]
        assert new_page.status is PageStatus.DONE
    finally:
        second.close()


def test_declined_normalization_warning_does_not_start_recognition(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    source = create_image(tmp_path / "scan.png", size=(200, 120))
    warnings: list[int] = []
    factory_calls: list[int] = []
    window = _window(
        data_dir,
        files=[source],
        service=_service(factory_calls=factory_calls),
        warning_callback=lambda: warnings.append(1) or False,
    )
    try:
        window.add_files_button.click()
        window.recognize_button.click()

        assert len(warnings) == 1
        assert factory_calls == []
        assert window.project.documents[0].pages[0].status is PageStatus.PENDING
        assert "отменено" in window.message_label.text().lower()
    finally:
        window.close()


def test_page_error_in_ui_does_not_stop_other_pages(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    good_source = create_image(tmp_path / "good.png", size=(200, 120))
    bad_source = create_image(tmp_path / "bad.png", size=(150, 100))
    segmenter = FakePageSegmenter(
        fail_for=lambda image: getattr(image, "size", None) == (150, 100)
    )
    window = _window(
        data_dir,
        files=[good_source, bad_source],
        service=_service(segmenter=segmenter),
    )
    try:
        window.add_files_button.click()
        window.recognize_button.click()
        _wait_until_idle(window)

        good_page = window.project.documents[0].pages[0]
        bad_page = window.project.documents[1].pages[0]
        assert good_page.status is PageStatus.DONE
        assert good_page.machine_text
        assert bad_page.status is PageStatus.ERROR
        assert window.document_tree.topLevelItem(0).child(0).text(0).endswith("Готово")
        assert window.document_tree.topLevelItem(1).child(0).text(0).endswith("Ошибка")
        message = window.message_label.text()
        assert "ошибок 1" in message
        assert "bad.png" in message
        assert "страница 1" in message
        assert "Не удалось обработать страницу." in message
        assert "повторите распознавание" in message.lower()
    finally:
        window.close()


def test_recognition_checks_models_and_models_menu_opens_manager(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    source = create_image(tmp_path / "source.png", size=(200, 120))
    ready = {"value": False}
    opened: list[int] = []
    warnings: list[int] = []
    window = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
        recognition_service=_service(),
        confirm_normalization_warning=lambda: warnings.append(1) or True,
        models_ready_provider=lambda: ready["value"],
        open_models_manager=lambda: opened.append(1),
        autosave_debounce_ms=50,
    )
    try:
        assert window.models_menu.title() == "Модели"
        assert window.models_action.text() == "Загрузка моделей и каталог..."
        assert window.models_action.isEnabled() is True

        window.models_action.trigger()
        assert len(opened) == 1

        window.add_files_button.click()
        page = window.project.documents[0].pages[0]
        assert page.status is PageStatus.PENDING

        window.recognize_button.click()

        assert window.is_busy is False
        assert page.status is PageStatus.PENDING
        assert warnings == []
        assert len(opened) == 2
        assert "Модели распознавания не загружены" in window.message_label.text()
        assert "Загрузка моделей и каталог" in window.message_label.text()

        ready["value"] = True
        window.recognize_button.click()
        _wait_until_idle(window)

        assert page.status is PageStatus.DONE
        assert warnings == [1]
        assert len(opened) == 2
        assert window.transcription_editor.text == page.machine_text
    finally:
        window.close()


def test_models_unavailable_service_error_suggests_model_menu(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    source = create_image(tmp_path / "source.png", size=(200, 120))

    def failing_factory() -> RecognitionModels:
        raise RuntimeError("models missing")

    service = RecognitionService(
        model_factory=failing_factory,
        preprocessor=PillowImagePreprocessor(),
    )
    window = MainWindow(
        data_directory=data_dir,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: None,
        recognition_service=service,
        confirm_normalization_warning=lambda: True,
        autosave_debounce_ms=50,
    )
    try:
        window.add_files_button.click()
        window.recognize_button.click()
        _wait_until_idle(window)

        page = window.project.documents[0].pages[0]
        message = window.message_label.text()
        assert page.status is PageStatus.ERROR
        assert "модели недоступны" in message
        assert "Модели → Загрузка моделей и каталог" in message
        assert "Проверьте файл" not in message
    finally:
        window.close()


def test_full_e2e_fake_models_edit_restart_and_export(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    pdf_source = create_pdf(
        tmp_path / "source" / "метрика 1850.pdf",
        [
            (100, 100, (240, 240, 240)),
            (100, 100, (220, 220, 220)),
            (100, 100, (200, 200, 200)),
        ],
    )
    image_source = create_image(
        tmp_path / "source" / "скан.png",
        color=(235, 235, 235),
        size=(240, 160),
    )
    pdf_digest = file_sha256(pdf_source)
    image_digest = file_sha256(image_source)
    output_txt = tmp_path / "export" / "проект.txt"
    opened_folders: list[Path] = []
    request = ExportRequest(mode=ExportMode.PROJECT, destination=output_txt)

    first = _window(
        data_dir,
        files=[pdf_source, image_source],
        service=_service(),
        export_request_provider=lambda project, page: request,
        opened_folders=opened_folders,
    )
    try:
        first.add_files_button.click()
        assert [document.name for document in first.project.documents] == [
            "метрика 1850.pdf",
            "скан.png",
        ]
        assert [len(document.pages) for document in first.project.documents] == [3, 1]
        assert [page.number for page in first.project.documents[0].pages] == [1, 2, 3]
        pages = [
            page
            for document in first.project.documents
            for page in document.pages
        ]
        assert all(
            page.image_path is not None and page.image_path.exists() for page in pages
        )
        assert all(
            data_dir.resolve() in page.image_path.resolve().parents
            for page in pages
            if page.image_path is not None
        )
        assert first.selected_page is pages[0]
        assert first.page_viewer.has_image is True

        first.recognize_button.click()
        _wait_until_idle(first)

        assert all(page.status is PageStatus.DONE for page in pages)
        assert all(page.machine_text for page in pages)
        assert all(len(page.lines) == 2 for page in pages)
        assert first.transcription_editor.text == pages[0].machine_text
        assert "Готово" in first.document_tree.topLevelItem(0).child(0).text(0)

        corrected = "Исправлено: ѣ і кириллица"
        first.transcription_editor.text_edit.setPlainText(corrected)
        assert pages[0].corrected_text == corrected
        assert pages[0].status is PageStatus.USER_CORRECTED
        QTest.qWait(200)
        assert (data_dir / "projects" / "current.ghtr").exists()
        working_paths = [page.image_path for page in pages]
    finally:
        first.close()

    assert all(path is not None and path.exists() for path in working_paths)
    assert file_sha256(pdf_source) == pdf_digest
    assert file_sha256(image_source) == image_digest

    second = _window(
        data_dir,
        service=_service(),
        export_request_provider=lambda project, page: request,
        opened_folders=opened_folders,
    )
    try:
        assert len(second.project.documents) == 2
        assert [len(document.pages) for document in second.project.documents] == [3, 1]
        restored_pages = [
            page
            for document in second.project.documents
            for page in document.pages
        ]
        assert [page.image_path for page in restored_pages] == working_paths
        assert [page.status for page in restored_pages] == [
            PageStatus.USER_CORRECTED,
            PageStatus.DONE,
            PageStatus.DONE,
            PageStatus.DONE,
        ]
        assert restored_pages[0].corrected_text == corrected
        assert second.selected_page is restored_pages[0]
        assert second.transcription_editor.text == corrected
        assert second.page_viewer.has_image is True

        second.save_txt_button.click()

        assert output_txt.exists()
        exported = output_txt.read_text(encoding="utf-8")
        assert exported == (
            "--- Страница 1 ---\n"
            "Исправлено: ѣ і кириллица\n"
            "--- Страница 2 ---\n"
            "Строка 3\n"
            "Строка 4\n"
            "--- Страница 3 ---\n"
            "Строка 5\n"
            "Строка 6\n"
            "--- Страница 4 ---\n"
            "Строка 7\n"
            "Строка 8"
        )
        assert second.open_result_folder_button.isEnabled() is True
        second.open_result_folder_button.click()
        assert opened_folders == [output_txt.parent]
    finally:
        second.close()
