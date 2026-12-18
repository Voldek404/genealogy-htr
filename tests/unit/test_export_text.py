"""Тесты прикладного экспорта TXT: формат, имена файлов и запись."""

from __future__ import annotations

from pathlib import Path

import pytest

from genealogy_htr.application.export_text import (
    ExportMode,
    ExportRequest,
    build_export_text,
    default_document_filename,
    default_page_filename,
    document_export_text,
    plan_export,
    project_export_text,
    run_export,
    sanitize_filename_component,
    unique_filenames,
)
from genealogy_htr.domain import Document, DocumentProject, Page, PageStatus
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.infrastructure.text_writer import AtomicTextWriter


def _project() -> DocumentProject:
    project = DocumentProject(name="Архив")
    first = Document(
        name="метрика 1850.pdf",
        pages=[
            Page(number=1, machine_text="Машинный первый", status=PageStatus.DONE),
            Page(
                number=2,
                machine_text="Машинный второй",
                corrected_text="Исправленный второй",
                status=PageStatus.USER_CORRECTED,
            ),
        ],
    )
    second = Document(
        name="исповедка.pdf",
        pages=[
            Page(number=1, machine_text="Третий текст", status=PageStatus.DONE),
            Page(number=2, machine_text="", status=PageStatus.DONE),
        ],
    )
    project.add_document(first)
    project.add_document(second)
    return project


def test_build_export_text_marker_rules() -> None:
    assert build_export_text([]) == ""
    assert build_export_text(["Один"]) == "Один"
    assert build_export_text([""]) == ""
    assert (
        build_export_text(["Первый", "Второй"])
        == "--- Страница 1 ---\nПервый\n--- Страница 2 ---\nВторой"
    )
    assert (
        build_export_text(["", "Второй"])
        == "--- Страница 1 ---\n\n--- Страница 2 ---\nВторой"
    )


def test_document_and_project_text_use_corrected_text_and_sequential_markers() -> None:
    project = _project()
    first, second = project.documents

    assert (
        document_export_text(first)
        == "--- Страница 1 ---\nМашинный первый\n--- Страница 2 ---\nИсправленный второй"
    )
    expected_project = (
        "--- Страница 1 ---\nМашинный первый\n"
        "--- Страница 2 ---\nИсправленный второй\n"
        "--- Страница 3 ---\nТретий текст\n"
        "--- Страница 4 ---\n"
    )
    assert project_export_text(project) == expected_project


def test_single_page_export_has_no_marker() -> None:
    page = Page(number=1, machine_text="Только текст", status=PageStatus.DONE)
    document = Document(name="один.pdf", pages=[page])
    project = DocumentProject(name="Проект")
    project.add_document(document)

    assert document_export_text(document) == "Только текст"
    assert project_export_text(project) == "Только текст"
    planned = plan_export(
        project,
        page,
        ExportRequest(mode=ExportMode.PAGE, destination=Path("one.txt")),
    )
    assert planned[0].text == "Только текст"


def test_default_filenames_preserve_cyrillic_and_spaces_and_sanitize() -> None:
    document = Document(
        name="метрика 1850.pdf",
        pages=[Page(number=2)],
    )

    assert default_document_filename(document) == "метрика 1850.txt"
    assert default_page_filename(document, document.pages[0]) == "метрика 1850_страница_2.txt"
    assert sanitize_filename_component('отчёт: 2025?*') == "отчёт_ 2025__"
    assert sanitize_filename_component("CON") == "_CON"
    assert sanitize_filename_component("   ...") == "документ"
    assert sanitize_filename_component("") == "документ"


def test_unique_filenames_adds_deterministic_suffixes() -> None:
    assert unique_filenames(["скан.txt", "скан.txt", "скан.txt", "другой.txt"]) == [
        "скан.txt",
        "скан_2.txt",
        "скан_3.txt",
        "другой.txt",
    ]
    assert unique_filenames(["СКАН.txt", "скан.txt"]) == ["СКАН.txt", "скан_2.txt"]


def test_plan_each_document_starts_numbering_from_one_and_deduplicates_names() -> None:
    project = DocumentProject(name="Проект")
    for _ in range(2):
        project.add_document(
            Document(
                name="скан.pdf",
                pages=[
                    Page(number=1, machine_text="Строка 1"),
                    Page(number=2, machine_text="Строка 2"),
                ],
            )
        )

    planned = plan_export(
        project,
        project.documents[0].pages[0],
        ExportRequest(mode=ExportMode.EACH_DOCUMENT, destination=Path("out")),
    )

    assert [item.path.name for item in planned] == ["скан.txt", "скан_2.txt"]
    for item in planned:
        assert item.text == "--- Страница 1 ---\nСтрока 1\n--- Страница 2 ---\nСтрока 2"


def test_export_writes_utf8_cyrillic_and_reads_back(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "результат.txt"

    result = run_export(
        project,
        project.documents[0].pages[0],
        ExportRequest(mode=ExportMode.PROJECT, destination=target),
        writer=AtomicTextWriter(),
        confirm_overwrite=lambda path: False,
    )

    assert result.success is True
    assert result.files == [target]
    assert result.directory == tmp_path
    assert target.read_text(encoding="utf-8") == project_export_text(project)
    assert [item.name for item in tmp_path.iterdir()] == ["результат.txt"]


def test_export_each_document_writes_separate_files(tmp_path: Path) -> None:
    project = _project()
    destination = tmp_path / "txt"

    result = run_export(
        project,
        None,
        ExportRequest(mode=ExportMode.EACH_DOCUMENT, destination=destination),
        writer=AtomicTextWriter(),
        confirm_overwrite=lambda path: False,
    )

    assert result.success is True
    assert result.directory == destination
    assert sorted(path.name for path in result.files) == ["исповедка.txt", "метрика 1850.txt"]
    assert (destination / "метрика 1850.txt").read_text(encoding="utf-8").startswith(
        "--- Страница 1 ---"
    )
    assert (destination / "исповедка.txt").read_text(encoding="utf-8") == (
        "--- Страница 1 ---\nТретий текст\n--- Страница 2 ---\n"
    )


def test_export_refuses_overwrite_without_confirmation_and_overwrites_with_it(
    tmp_path: Path,
) -> None:
    project = _project()
    target = tmp_path / "result.txt"
    target.write_text("старое содержимое", encoding="utf-8")
    request = ExportRequest(mode=ExportMode.PROJECT, destination=target)

    refused = run_export(
        project,
        None,
        request,
        writer=AtomicTextWriter(),
        confirm_overwrite=lambda path: False,
    )
    assert refused.success is True
    assert refused.files == []
    assert refused.skipped == [target]
    assert target.read_text(encoding="utf-8") == "старое содержимое"

    requested_paths: list[Path] = []

    def confirm(path: Path) -> bool:
        requested_paths.append(path)
        return True

    accepted = run_export(
        project,
        None,
        request,
        writer=AtomicTextWriter(),
        confirm_overwrite=confirm,
    )
    assert accepted.success is True
    assert requested_paths == [target]
    assert target.read_text(encoding="utf-8") == project_export_text(project)


def test_export_write_error_is_controlled_and_logs_without_document_text(
    tmp_path: Path,
) -> None:
    project = _project()
    target = tmp_path / "result.txt"
    logs_dir = tmp_path / "logs"
    configure_logging(logs_dir)
    try:
        class FailingWriter:
            def write_text(self, path: Path, text: str) -> None:
                raise OSError("disk full")

        result = run_export(
            project,
            None,
            ExportRequest(mode=ExportMode.PROJECT, destination=target),
            writer=FailingWriter(),
            confirm_overwrite=lambda path: False,
        )
    finally:
        reset_logging()

    assert result.success is False
    assert result.error_code == "write_error"
    assert result.error_message is not None
    assert "проверьте права" in result.error_message
    assert not target.exists()
    log_text = (logs_dir / "genealogy-htr.log").read_text(encoding="utf-8")
    assert str(target) in log_text
    assert "Машинный первый" not in log_text
    assert "Исправленный второй" not in log_text


def test_atomic_text_writer_replaces_existing_and_cleans_temp_files(tmp_path: Path) -> None:
    target = tmp_path / "file.txt"
    writer = AtomicTextWriter()
    writer.write_text(target, "первая версия")
    writer.write_text(target, "вторая версия")

    assert target.read_text(encoding="utf-8") == "вторая версия"
    assert [item.name for item in tmp_path.iterdir()] == ["file.txt"]

    blocker = tmp_path / "blocker"
    blocker.write_text("не каталог", encoding="utf-8")
    with pytest.raises(OSError):
        writer.write_text(blocker / "nested" / "file.txt", "текст")


def test_export_request_errors_are_controlled(tmp_path: Path) -> None:
    project = _project()
    result = run_export(
        project,
        None,
        ExportRequest(mode=ExportMode.PAGE, destination=tmp_path / "x.txt"),
        writer=AtomicTextWriter(),
        confirm_overwrite=lambda path: False,
    )

    assert result.success is False
    assert result.error_code == "no_page"
    assert result.error_message == "Выберите страницу для экспорта."
