"""GUI-тесты этапа 1: просмотр страницы, редактор и каркас главного окна."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtWidgets import QApplication

from genealogy_htr.application.duplicate_detection import normalize_source_path
from genealogy_htr.application.import_result import ImportResult
from genealogy_htr.domain import Document, Page, PageStatus
from genealogy_htr.ui.main_window import MainWindow
from tests.helpers import create_image, file_sha256


class FakeScenario:
    """Подставной сценарий импорта, возвращающий заранее заданные документы."""

    def __init__(self, documents: Sequence[Document]) -> None:
        self._documents = list(documents)
        self.calls: list[list[Path]] = []

    def import_files(self, paths: Sequence[Path]) -> ImportResult:
        self.calls.append([Path(path) for path in paths])
        return ImportResult(documents=list(self._documents))


def _window(
    tmp_path: Path,
    documents: Sequence[Document] | None = None,
    **kwargs: object,
) -> MainWindow:
    scenario = FakeScenario(documents or [])
    return MainWindow(
        scenario=scenario,
        working_directory=tmp_path / "work",
        file_dialog=lambda: [],
        error_reporter=lambda title, message: None,
        **kwargs,  # type: ignore[arg-type]
    )


def _tree_texts(window: MainWindow) -> list[tuple[str, list[str]]]:
    result: list[tuple[str, list[str]]] = []
    for index in range(window.document_tree.topLevelItemCount()):
        item = window.document_tree.topLevelItem(index)
        children = [item.child(i).text(0) for i in range(item.childCount())]
        result.append((item.text(0), children))
    return result


def _page_item(window: MainWindow, document_index: int = 0, page_index: int = 0):
    top = window.document_tree.topLevelItem(document_index)
    assert top is not None
    child = top.child(page_index)
    assert child is not None
    return child


def test_top_bar_has_exact_russian_labels_and_states(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window = _window(tmp_path)
    try:
        assert window.add_files_button.text() == "Добавить файлы"
        assert window.recognize_button.text() == "Распознать"
        assert window.cancel_button.text() == "Отменить"
        assert window.save_txt_button.text() == "Сохранить TXT"
        assert window.open_result_folder_button.text() == "Открыть папку результата"

        assert window.add_files_button.isEnabled() is True
        assert window.recognize_button.isEnabled() is False
        assert window.cancel_button.isEnabled() is False
        assert window.save_txt_button.isEnabled() is False
        assert window.open_result_folder_button.isEnabled() is False
    finally:
        window.close()


def test_buttons_enable_after_documents_are_imported(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    image = create_image(tmp_path / "scan.png")
    document = Document(
        name="scan.png",
        source_path=normalize_source_path(image),
        pages=[Page(number=1, image_path=image)],
    )
    window = _window(tmp_path, [document])
    try:
        window.import_paths([image])

        assert window.recognize_button.isEnabled() is True
        assert window.save_txt_button.isEnabled() is True
        assert window.cancel_button.isEnabled() is False
        assert window.open_result_folder_button.isEnabled() is False
    finally:
        window.close()


def test_selecting_page_shows_image_and_editor_text(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    first_image = create_image(tmp_path / "first.png", color=(200, 10, 10))
    second_image = create_image(tmp_path / "second.png", color=(10, 10, 200))
    document = Document(
        name="документ.pdf",
        pages=[
            Page(number=1, image_path=first_image, machine_text="Первый текст"),
            Page(number=2, image_path=second_image, machine_text="Второй текст"),
        ],
    )
    window = _window(tmp_path, [document])
    try:
        window.import_paths([Path("документ.pdf")])

        assert window.selected_page is document.pages[0]
        assert window.page_viewer.image_path == first_image
        assert window.page_viewer.has_image is True
        assert window.page_viewer.is_placeholder_shown is False
        assert window.transcription_editor.text == "Первый текст"
        assert window.transcription_editor.isEnabled() is True

        window.document_tree.setCurrentItem(_page_item(window, page_index=1))

        assert window.selected_page is document.pages[1]
        assert window.page_viewer.image_path == second_image
        assert window.transcription_editor.text == "Второй текст"
    finally:
        window.close()


def test_page_viewer_zoom_controls_change_scale(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    image = create_image(tmp_path / "scan.png", size=(80, 60))
    document = Document(name="scan.png", pages=[Page(number=1, image_path=image)])
    window = _window(tmp_path, [document])
    try:
        window.show()
        window.import_paths([Path("scan.png")])
        qapp.processEvents()

        viewer = window.page_viewer
        assert viewer.has_image is True
        initial_zoom = viewer.zoom_factor
        assert initial_zoom > 0

        viewer.zoom_in()
        assert viewer.zoom_factor > initial_zoom
        zoomed_in = viewer.zoom_factor

        viewer.zoom_out()
        assert viewer.zoom_factor < zoomed_in

        viewer.actual_size()
        assert viewer.zoom_factor == 1.0

        viewer.fit_to_window()
        assert viewer.zoom_factor > 0
    finally:
        window.close()


def test_page_viewer_exposes_mouse_controls_for_zoom_and_rotation(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png", size=(120, 90))
    source_sha = file_sha256(source)
    document = Document(name="scan.png", pages=[Page(number=1, image_path=source)])
    window = _window(tmp_path, [document])
    try:
        window.show()
        viewer = window.page_viewer
        assert viewer.zoom_in_button.text() == "Увеличить"
        assert viewer.zoom_out_button.text() == "Уменьшить"
        assert viewer.fit_button.text() == "По размеру"
        assert viewer.actual_size_button.text() == "100%"
        assert viewer.rotate_counterclockwise_button.text() == "Против часовой"
        assert viewer.rotate_clockwise_button.text() == "По часовой"
        assert viewer.reset_rotation_button.text() == "Сбросить поворот"
        assert viewer.zoom_in_button.isEnabled() is False

        window.import_paths([Path("scan.png")])
        qapp.processEvents()
        assert viewer.zoom_in_button.isEnabled() is True
        assert viewer.rotate_clockwise_button.isEnabled() is True

        viewer.actual_size_button.click()
        assert viewer.zoom_factor == 1.0
        viewer.zoom_in_button.click()
        assert viewer.zoom_factor > 1.0
        zoomed_in = viewer.zoom_factor
        viewer.zoom_out_button.click()
        assert viewer.zoom_factor < zoomed_in
        viewer.fit_button.click()
        assert viewer.zoom_factor > 0

        page = document.pages[0]
        viewer.rotate_clockwise_button.click()
        assert page.rotation == 90
        assert viewer.rendered_rotation == 90
        viewer.rotate_counterclockwise_button.click()
        assert page.rotation == 0
        viewer.rotate_clockwise_button.click()
        viewer.reset_rotation_button.click()
        assert page.rotation == 0
        assert viewer.rendered_rotation == 0
        assert file_sha256(source) == source_sha
    finally:
        window.close()


def test_rotation_updates_domain_without_modifying_files_and_is_not_doubled(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "source" / "scan.png")
    source_sha = file_sha256(source)
    errors: list[tuple[str, str]] = []
    window = MainWindow(
        working_directory=tmp_path / "work",
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: errors.append((title, message)),
    )
    try:
        window.add_files_button.click()
        assert errors == []
        page = window.project.documents[0].pages[0]
        assert page.image_path is not None
        working_sha = file_sha256(page.image_path)
        viewer = window.page_viewer

        viewer.rotate_clockwise()
        assert page.rotation == 90
        assert viewer.rotation == 90
        assert viewer.rendered_rotation == 90
        assert file_sha256(source) == source_sha
        assert file_sha256(page.image_path) == working_sha

        viewer.rotate_clockwise()
        assert page.rotation == 180
        assert viewer.rendered_rotation == 180

        # Повторный показ страницы применяет доменный поворот как абсолютный.
        viewer.set_page_image(page.image_path, page.rotation)
        assert viewer.rendered_rotation == 180

        viewer.rotate_counterclockwise()
        assert page.rotation == 90
        assert viewer.rendered_rotation == 90

        viewer.reset_rotation()
        assert page.rotation == 0
        assert viewer.rendered_rotation == 0
        assert file_sha256(source) == source_sha
    finally:
        window.close()


def test_manual_edit_updates_domain_status_and_tree(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    image = create_image(tmp_path / "scan.png")
    document = Document(
        name="scan.png",
        pages=[Page(number=1, image_path=image, machine_text="Машинный текст")],
    )
    window = _window(tmp_path, [document])
    try:
        window.import_paths([Path("scan.png")])
        page = document.pages[0]
        assert _tree_texts(window) == [("scan.png", ["Страница 1 — Ожидает"])]

        window.transcription_editor.text_edit.setPlainText("Исправленный текст")

        assert page.corrected_text == "Исправленный текст"
        assert page.machine_text == "Машинный текст"
        assert page.status is PageStatus.USER_CORRECTED
        assert _tree_texts(window) == [
            ("scan.png", ["Страница 1 — Исправлено пользователем"])
        ]

        window.document_tree.setCurrentItem(_page_item(window))
        assert window.transcription_editor.text == "Исправленный текст"
    finally:
        window.close()


def test_tree_shows_non_empty_thumbnails_for_images_and_placeholders(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    image = create_image(tmp_path / "scan.png")
    document = Document(
        name="scan.png",
        pages=[
            Page(number=1, image_path=image, status=PageStatus.DONE),
            Page(number=2, image_path=tmp_path / "missing.png"),
        ],
    )
    window = _window(tmp_path, [document])
    try:
        window.import_paths([Path("scan.png")])

        first_icon = _page_item(window, page_index=0).icon(0)
        second_icon = _page_item(window, page_index=1).icon(0)
        assert not first_icon.pixmap(32, 32).isNull()
        assert not second_icon.pixmap(32, 32).isNull()
        assert _tree_texts(window) == [
            ("scan.png", ["Страница 1 — Готово", "Страница 2 — Ожидает"])
        ]
    finally:
        window.close()


def test_missing_page_image_shows_neutral_placeholder(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    document = Document(
        name="missing.png",
        pages=[Page(number=1, image_path=tmp_path / "no-such-file.png")],
    )
    window = _window(tmp_path, [document])
    try:
        window.import_paths([Path("missing.png")])

        assert window.page_viewer.has_image is False
        assert window.page_viewer.is_placeholder_shown is True
        assert "недоступно" in window.page_viewer.placeholder_text
    finally:
        window.close()


def test_editor_hint_empty_state_and_font_size(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window = _window(tmp_path)
    try:
        editor = window.transcription_editor
        assert "ѣ" in editor.hint_label.text()
        assert "і" in editor.hint_label.text()
        assert "нормализ" in editor.hint_label.text().lower()
        assert editor.text_edit.placeholderText() != ""
        assert editor.isEnabled() is False
        assert editor.text_edit.font().pixelSize() >= 14
    finally:
        window.close()


def test_bottom_bar_shows_device_and_progress(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    image = create_image(tmp_path / "scan.png")
    document = Document(name="scan.png", pages=[Page(number=1, image_path=image)])
    window = _window(tmp_path, [document], device_provider=lambda: "NVIDIA GPU")
    try:
        assert "NVIDIA GPU" in window.device_label.text()

        window.import_paths([Path("scan.png")])
        assert "1" in window.progress_bar.format()
        assert window.operation_label.text() == "Страница 1"
    finally:
        window.close()

    cpu_window = _window(tmp_path, device_provider=lambda: "CPU")
    try:
        assert "CPU" in cpu_window.device_label.text()
    finally:
        cpu_window.close()


def test_device_provider_failure_falls_back_to_cpu(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    def broken_provider() -> str:
        raise RuntimeError("no device info")

    window = _window(tmp_path, device_provider=broken_provider)
    try:
        assert "CPU" in window.device_label.text()
    finally:
        window.close()
