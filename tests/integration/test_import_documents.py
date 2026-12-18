"""Интеграционные тесты импорта изображений, TIFF и PDF."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from PIL import Image

from genealogy_htr.application.import_documents import ImportDocuments
from genealogy_htr.application.import_result import (
    ImportErrorCode,
    ImportResult,
    ReaderError,
)
from genealogy_htr.domain import PageStatus
from genealogy_htr.infrastructure.import_service import create_import_scenario
from tests.helpers import (
    create_encrypted_pdf,
    create_image,
    create_multipage_tiff,
    create_pdf,
    file_sha256,
    pixel_at,
)


class StubReader:
    """Подставной читатель страниц для сценариев без реального файла."""

    def __init__(
        self,
        *,
        result: Sequence[Path] = (),
        error: BaseException | None = None,
    ) -> None:
        self.result = list(result)
        self.error = error
        self.calls: list[tuple[Path, Path, str]] = []

    def read_pages(self, source_path: Path, output_dir: Path, file_token: str) -> list[Path]:
        self.calls.append((source_path, output_dir, file_token))
        if self.error is not None:
            raise self.error
        return list(self.result)


def _scenario(tmp_path: Path) -> ImportDocuments:
    return create_import_scenario(tmp_path / "work")


def test_single_png_import_creates_document_and_pending_page(tmp_path: Path) -> None:
    source = create_image(tmp_path / "source" / "page.png")
    original_hash = file_sha256(source)
    working_dir = tmp_path / "work"

    result = create_import_scenario(working_dir).import_files([source])

    assert result.errors == []
    assert len(result.documents) == 1
    document = result.documents[0]
    assert document.name == "page.png"
    assert document.source_path == source.resolve()
    assert len(document.pages) == 1
    page = document.pages[0]
    assert page.number == 1
    assert page.status == PageStatus.PENDING
    assert page.status == "Ожидает"
    assert page.image_path is not None
    assert page.image_path.exists()
    assert page.image_path.suffix == ".png"
    assert page.image_path.is_relative_to(working_dir)
    assert file_sha256(source) == original_hash
    assert list(tmp_path.joinpath("source").iterdir()) == [source]


def test_cyrillic_and_spaces_in_filename_with_uppercase_extension(tmp_path: Path) -> None:
    source = create_image(tmp_path / "Метрическая книга 1912 (скан).PNG")

    result = _scenario(tmp_path).import_files([source])

    assert result.errors == []
    assert [document.name for document in result.documents] == [
        "Метрическая книга 1912 (скан).PNG"
    ]
    assert result.documents[0].pages[0].image_path is not None
    assert result.documents[0].pages[0].image_path.exists()


def test_jpg_and_jpeg_are_supported(tmp_path: Path) -> None:
    jpg = create_image(tmp_path / "a.jpg")
    jpeg = create_image(tmp_path / "b.JPEG")

    result = _scenario(tmp_path).import_files([jpg, jpeg])

    assert result.errors == []
    assert [document.name for document in result.documents] == ["a.jpg", "b.JPEG"]
    assert all(len(document.pages) == 1 for document in result.documents)


def test_multipage_tiff_preserves_frame_order(tmp_path: Path) -> None:
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    source = create_multipage_tiff(tmp_path / "книга.tiff", colors)
    original_hash = file_sha256(source)

    result = _scenario(tmp_path).import_files([source])

    assert result.errors == []
    assert len(result.documents) == 1
    document = result.documents[0]
    assert [page.number for page in document.pages] == [1, 2, 3]
    assert [pixel_at(page.image_path) for page in document.pages if page.image_path] == colors
    assert all(page.status == PageStatus.PENDING for page in document.pages)
    assert file_sha256(source) == original_hash


def test_multipage_pdf_renders_pages_in_order_at_300_dpi(tmp_path: Path) -> None:
    source = create_pdf(
        tmp_path / "дело.pdf",
        [
            (72, 72, (255, 0, 0)),
            (144, 72, (0, 255, 0)),
            (72, 144, (0, 0, 255)),
        ],
    )
    original_hash = file_sha256(source)

    result = _scenario(tmp_path).import_files([source])

    assert result.errors == []
    assert len(result.documents) == 1
    document = result.documents[0]
    assert [page.number for page in document.pages] == [1, 2, 3]
    sizes = []
    for page in document.pages:
        assert page.image_path is not None
        with Image.open(page.image_path) as image:
            sizes.append(image.size)
    assert sizes == [(300, 300), (600, 300), (300, 600)]
    assert [pixel_at(page.image_path) for page in document.pages if page.image_path] == [
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
    ]
    assert file_sha256(source) == original_hash


def test_order_of_selected_documents_and_pages_is_preserved(tmp_path: Path) -> None:
    first = create_image(tmp_path / "b.png")
    second = create_pdf(
        tmp_path / "a.pdf",
        [(72, 72, (10, 20, 30)), (72, 72, (40, 50, 60))],
    )
    third = create_image(tmp_path / "c.png")
    work = tmp_path / "work"

    result = create_import_scenario(work).import_files([first, second, third])

    assert result.errors == []
    assert [document.name for document in result.documents] == ["b.png", "a.pdf", "c.png"]
    assert [len(document.pages) for document in result.documents] == [1, 2, 1]
    assert [document.pages[0].number for document in result.documents] == [1, 1, 1]
    working_files = list(work.glob("*.png"))
    assert len(working_files) == 4
    assert len({path.name for path in working_files}) == 4


def test_reimporting_same_source_does_not_overwrite_working_files(tmp_path: Path) -> None:
    source = create_image(tmp_path / "уникальное_имя_скана.png")
    scenario = _scenario(tmp_path)

    first = scenario.import_files([source])
    second = scenario.import_files([source])

    assert len(first.documents) == 1
    assert len(second.documents) == 1
    first_path = first.documents[0].pages[0].image_path
    second_path = second.documents[0].pages[0].image_path
    assert first_path is not None and second_path is not None
    assert first_path != second_path
    assert first_path.exists() and second_path.exists()
    assert "уникальное_имя_скана" not in first_path.name
    assert "уникальное_имя_скана" not in second_path.name


def test_working_pngs_are_created_only_inside_passed_working_directory(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    source = create_image(source_dir / "scan.png")
    work = tmp_path / "session" / "work"

    result = create_import_scenario(work).import_files([source])

    assert result.errors == []
    page = result.documents[0].pages[0]
    assert page.image_path is not None
    assert page.image_path.is_relative_to(work)
    assert page.image_path.exists()
    assert sorted(path.name for path in source_dir.iterdir()) == ["scan.png"]
    assert sorted(path.name for path in work.iterdir()) == [page.image_path.name]


def test_unsupported_format_returns_controlled_error(tmp_path: Path) -> None:
    source = tmp_path / "notes.txt"
    source.write_text("не документ", encoding="utf-8")

    result = _scenario(tmp_path).import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    error = result.errors[0]
    assert error.source_path == source
    assert error.code is ImportErrorCode.UNSUPPORTED_FORMAT
    assert error.code == "unsupported_format"
    assert "notes.txt" in error.message


def test_missing_file_returns_file_not_found(tmp_path: Path) -> None:
    missing = tmp_path / "missing.pdf"

    result = _scenario(tmp_path).import_files([missing])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.FILE_NOT_FOUND
    assert "missing.pdf" in result.errors[0].message


def test_corrupted_image_returns_invalid_image(tmp_path: Path) -> None:
    source = tmp_path / "broken.png"
    source.write_bytes(b"this is not an image")

    result = _scenario(tmp_path).import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.INVALID_IMAGE
    assert "broken.png" in result.errors[0].message


def test_corrupted_tiff_returns_invalid_image(tmp_path: Path) -> None:
    source = tmp_path / "broken.tif"
    source.write_bytes(b"II*\x00broken tiff")

    result = _scenario(tmp_path).import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.INVALID_IMAGE


def test_corrupted_pdf_returns_invalid_pdf(tmp_path: Path) -> None:
    source = tmp_path / "broken.pdf"
    source.write_bytes(b"this is not a pdf")

    result = _scenario(tmp_path).import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.INVALID_PDF
    assert "broken.pdf" in result.errors[0].message


def test_password_protected_pdf_returns_controlled_error(tmp_path: Path) -> None:
    source = create_encrypted_pdf(tmp_path / "secret.pdf")

    result = _scenario(tmp_path).import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.PASSWORD_PROTECTED_PDF


def test_file_without_pages_returns_no_pages(tmp_path: Path) -> None:
    source = tmp_path / "empty.pdf"
    source.write_bytes(b"%PDF-1.4 placeholder")
    reader = StubReader(result=[])
    scenario = ImportDocuments(
        working_directory=tmp_path / "work",
        image_reader=StubReader(),
        pdf_reader=reader,
    )

    result = scenario.import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.NO_PAGES
    assert reader.calls and reader.calls[0][0] == source


def test_batch_import_continues_after_file_error(tmp_path: Path) -> None:
    good_first = create_image(tmp_path / "first.png")
    unsupported = tmp_path / "bad.xyz"
    unsupported.write_text("x", encoding="utf-8")
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"broken")
    good_last = create_image(tmp_path / "last.png")

    result = _scenario(tmp_path).import_files([good_first, unsupported, broken, good_last])

    assert [document.name for document in result.documents] == ["first.png", "last.png"]
    assert [error.code for error in result.errors] == [
        ImportErrorCode.UNSUPPORTED_FORMAT,
        ImportErrorCode.INVALID_IMAGE,
    ]


def test_unexpected_reader_exception_becomes_read_error(tmp_path: Path) -> None:
    source = create_image(tmp_path / "page.png")
    scenario = ImportDocuments(
        working_directory=tmp_path / "work",
        image_reader=StubReader(error=OSError("disk failure")),
        pdf_reader=StubReader(),
    )

    result = scenario.import_files([source])

    assert result.documents == []
    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.READ_ERROR
    assert "disk failure" not in result.errors[0].message


def test_reader_error_code_and_message_are_forwarded(tmp_path: Path) -> None:
    source = create_image(tmp_path / "page.png")
    scenario = ImportDocuments(
        working_directory=tmp_path / "work",
        image_reader=StubReader(
            error=ReaderError(ImportErrorCode.NO_PAGES, "файл пуст.")
        ),
        pdf_reader=StubReader(),
    )

    result = scenario.import_files([source])

    assert len(result.errors) == 1
    assert result.errors[0].code is ImportErrorCode.NO_PAGES
    assert result.errors[0].message == "Файл «page.png»: файл пуст."


def test_process_control_exceptions_are_not_swallowed(tmp_path: Path) -> None:
    source = create_image(tmp_path / "page.png")
    scenario = ImportDocuments(
        working_directory=tmp_path / "work",
        image_reader=StubReader(error=KeyboardInterrupt()),
        pdf_reader=StubReader(),
    )

    with pytest.raises(KeyboardInterrupt):
        scenario.import_files([source])


def test_result_is_structured_not_only_string(tmp_path: Path) -> None:
    source = create_image(tmp_path / "page.png")
    scenario = ImportDocuments(
        working_directory=tmp_path / "work",
        image_reader=StubReader(error=OSError("boom")),
        pdf_reader=StubReader(),
    )

    result = scenario.import_files([source])

    assert isinstance(result, ImportResult)
    assert isinstance(result.documents, list)
    assert isinstance(result.errors, list)
    assert isinstance(result.errors[0].code, ImportErrorCode)


def test_factory_creates_scenario_with_working_directory(tmp_path: Path) -> None:
    work = tmp_path / "work"
    scenario = create_import_scenario(work)

    assert isinstance(scenario, ImportDocuments)
    assert scenario.working_directory == work
