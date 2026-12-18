"""GUI-тесты главного окна без открытия системных диалогов."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtWidgets import QApplication

from genealogy_htr.application.duplicate_detection import normalize_source_path
from genealogy_htr.application.import_result import (
    ImportErrorCode,
    ImportFileError,
    ImportResult,
)
from genealogy_htr.domain import Document, Page, PageStatus
from genealogy_htr.ui.main_window import MainWindow
from tests.helpers import create_image


def _document(name: str, pages: int = 2, source_path: Path | None = None) -> Document:
    document = Document(
        name=name,
        source_path=source_path if source_path is not None else Path("/virtual") / name,
    )
    for number in range(1, pages + 1):
        document.add_page(Page(number=number, status=PageStatus.PENDING))
    return document


class FakeScenario:
    """Подставной прикладной сценарий импорта."""

    def __init__(self, handler: object | None = None) -> None:
        self.calls: list[list[Path]] = []
        self._handler = handler

    def import_files(self, paths: Sequence[Path]) -> ImportResult:
        path_list = [Path(path) for path in paths]
        self.calls.append(path_list)
        if callable(self._handler):
            return self._handler(path_list)
        return ImportResult(
            documents=[
                _document(path.name, pages=1, source_path=normalize_source_path(path))
                for path in path_list
            ]
        )


def _tree_texts(window: MainWindow) -> list[tuple[str, list[str]]]:
    result: list[tuple[str, list[str]]] = []
    for index in range(window.document_tree.topLevelItemCount()):
        item = window.document_tree.topLevelItem(index)
        children = [item.child(child_index).text(0) for child_index in range(item.childCount())]
        result.append((item.text(0), children))
    return result


def test_add_files_button_exists(qapp: QApplication, tmp_path: Path) -> None:
    window = MainWindow(scenario=FakeScenario(), working_directory=tmp_path, file_dialog=lambda: [])
    try:
        assert window.add_files_button.text() == "Добавить файлы"
    finally:
        window.close()


def test_button_passes_selected_paths_to_scenario_and_updates_tree(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    first = tmp_path / "b.png"
    second = tmp_path / "a.pdf"
    scenario = FakeScenario(
        lambda paths: ImportResult(
            documents=[
                _document(path.name, pages=2, source_path=normalize_source_path(path))
                for path in paths
            ]
        )
    )
    window = MainWindow(
        scenario=scenario,
        working_directory=tmp_path / "work",
        file_dialog=lambda: [str(first), str(second)],
        error_reporter=lambda title, message: None,
    )
    try:
        window.add_files_button.click()

        assert scenario.calls == [[first, second]]
        assert _tree_texts(window) == [
            ("b.png", ["Страница 1 — Ожидает", "Страница 2 — Ожидает"]),
            ("a.pdf", ["Страница 1 — Ожидает", "Страница 2 — Ожидает"]),
        ]
        assert [document.name for document in window.project.documents] == ["b.png", "a.pdf"]
    finally:
        window.close()


def test_cancel_dialog_does_not_call_scenario(qapp: QApplication, tmp_path: Path) -> None:
    scenario = FakeScenario()
    window = MainWindow(
        scenario=scenario,
        working_directory=tmp_path,
        file_dialog=lambda: [],
    )
    try:
        window.add_files_button.click()

        assert scenario.calls == []
        assert window.document_tree.topLevelItemCount() == 0
    finally:
        window.close()


def test_real_import_shows_document_and_creates_workspace_files(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "source" / "скан 1.png")
    work = tmp_path / "work"
    errors: list[tuple[str, str]] = []
    window = MainWindow(
        working_directory=work,
        file_dialog=lambda: [str(source)],
        error_reporter=lambda title, message: errors.append((title, message)),
    )
    try:
        window.add_files_button.click()

        assert errors == []
        assert work.exists()
        assert len(list(work.glob("*.png"))) == 1
        assert _tree_texts(window) == [("скан 1.png", ["Страница 1 — Ожидает"])]
    finally:
        window.close()


def test_existing_documents_survive_error_in_later_import(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    good = create_image(tmp_path / "good.png")
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    errors: list[tuple[str, str]] = []
    window = MainWindow(
        working_directory=tmp_path / "work",
        file_dialog=lambda: [str(good), str(bad)],
        error_reporter=lambda title, message: errors.append((title, message)),
    )
    try:
        window.add_files_button.click()

        assert _tree_texts(window) == [("good.png", ["Страница 1 — Ожидает"])]
        assert len(errors) == 1
        assert errors[0][0] == "Ошибка импорта"
        assert "bad.pdf" in errors[0][1]
        assert len(window.project.documents) == 1
    finally:
        window.close()


def test_fake_scenario_error_keeps_successful_documents(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    good = tmp_path / "good.png"
    bad = tmp_path / "bad.png"
    errors: list[tuple[str, str]] = []

    def handler(paths: Sequence[Path]) -> ImportResult:
        return ImportResult(
            documents=[_document(paths[0].name, pages=1, source_path=paths[0].resolve())],
            errors=[
                ImportFileError(
                    source_path=paths[1],
                    code=ImportErrorCode.INVALID_IMAGE,
                    message="Файл «bad.png»: изображение повреждено.",
                )
            ],
        )

    window = MainWindow(
        scenario=FakeScenario(handler),
        working_directory=tmp_path,
        file_dialog=lambda: [str(good), str(bad)],
        error_reporter=lambda title, message: errors.append((title, message)),
    )
    try:
        window.add_files_button.click()

        assert _tree_texts(window) == [("good.png", ["Страница 1 — Ожидает"])]
        assert errors == [("Ошибка импорта", "Файл «bad.png»: изображение повреждено.")]
    finally:
        window.close()


def test_duplicate_declined_is_skipped_and_does_not_add_document(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png")
    scenario = FakeScenario()
    confirmations: list[Path] = []
    window = MainWindow(
        scenario=scenario,
        working_directory=tmp_path / "work",
        file_dialog=lambda: [str(source)],
        confirm_duplicate=lambda path: (confirmations.append(path) or False),
    )
    try:
        window.add_files_button.click()
        duplicate_selection = str(source.parent / "." / source.name)
        window._file_dialog = lambda: [duplicate_selection]  # type: ignore[method-assign]
        window.add_files_button.click()

        assert len(scenario.calls) == 1
        assert len(confirmations) == 1
        assert confirmations[0] == Path(duplicate_selection)
        assert _tree_texts(window) == [("scan.png", ["Страница 1 — Ожидает"])]
    finally:
        window.close()


def test_duplicate_confirmed_creates_separate_document(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png")
    scenario = FakeScenario()
    confirmations: list[Path] = []
    window = MainWindow(
        scenario=scenario,
        working_directory=tmp_path / "work",
        file_dialog=lambda: [str(source)],
        confirm_duplicate=lambda path: (confirmations.append(path) or True),
    )
    try:
        window.add_files_button.click()
        window._file_dialog = lambda: [str(source.parent / ".." / source.parent.name / source.name)]  # type: ignore[method-assign]
        window.add_files_button.click()

        assert len(scenario.calls) == 2
        assert len(confirmations) == 1
        assert len(window.project.documents) == 2
        assert window.project.documents[0] is not window.project.documents[1]
        assert [name for name, _ in _tree_texts(window)] == ["scan.png", "scan.png"]
    finally:
        window.close()


def test_duplicate_decision_does_not_affect_other_files(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    existing = create_image(tmp_path / "existing.png")
    new_first = tmp_path / "first.png"
    new_last = tmp_path / "last.png"
    scenario = FakeScenario()
    window = MainWindow(
        scenario=scenario,
        working_directory=tmp_path / "work",
        file_dialog=lambda: [str(existing)],
        confirm_duplicate=lambda path: False,
    )
    try:
        window.add_files_button.click()
        window._file_dialog = lambda: [str(new_first), str(existing), str(new_last)]  # type: ignore[method-assign]
        window.add_files_button.click()

        assert scenario.calls[-1] == [new_first, new_last]
        assert [name for name, _ in _tree_texts(window)] == [
            "existing.png",
            "first.png",
            "last.png",
        ]
    finally:
        window.close()


def test_real_duplicate_confirmation_creates_separate_working_copy(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png")
    work = tmp_path / "work"
    decisions = iter([False, True])
    window = MainWindow(
        working_directory=work,
        file_dialog=lambda: [str(source)],
        confirm_duplicate=lambda path: next(decisions),
    )
    try:
        window.add_files_button.click()
        window.add_files_button.click()
        assert len(window.project.documents) == 1

        window.add_files_button.click()
        assert len(window.project.documents) == 2
        first_page = window.project.documents[0].pages[0]
        second_page = window.project.documents[1].pages[0]
        assert first_page.image_path != second_page.image_path
        assert len(list(work.glob("*.png"))) == 2
        assert _tree_texts(window) == [
            ("scan.png", ["Страница 1 — Ожидает"]),
            ("scan.png", ["Страница 1 — Ожидает"]),
        ]
    finally:
        window.close()


def test_window_owns_and_cleans_working_directory_on_close(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window = MainWindow(scenario=FakeScenario(), file_dialog=lambda: [])
    workspace_path = window.working_directory
    assert workspace_path.exists()

    window.close()

    assert not workspace_path.exists()


def test_provided_working_directory_is_not_deleted_by_window(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    window = MainWindow(
        scenario=FakeScenario(),
        working_directory=work,
        file_dialog=lambda: [],
    )

    window.close()

    assert work.exists()


def test_application_starts_with_offscreen_platform(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    process = subprocess.Popen(
        [sys.executable, "-m", "genealogy_htr"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        time.sleep(1.0)
        assert process.poll() is None
    finally:
        process.terminate()
        _, stderr = process.communicate(timeout=10)

    assert b"Traceback" not in stderr
