"""Тесты единого списка поддерживаемых форматов."""

from __future__ import annotations

from pathlib import Path

from genealogy_htr.application.supported_formats import (
    IMAGE_EXTENSIONS,
    PDF_EXTENSIONS,
    SUPPORTED_EXTENSION_SET,
    SUPPORTED_EXTENSIONS,
    is_image_path,
    is_pdf_path,
    is_supported_path,
)


def test_supported_extensions_cover_required_formats() -> None:
    assert set(SUPPORTED_EXTENSIONS) == {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".pdf"}
    assert frozenset(SUPPORTED_EXTENSIONS) == SUPPORTED_EXTENSION_SET
    assert IMAGE_EXTENSIONS | PDF_EXTENSIONS == SUPPORTED_EXTENSION_SET
    assert IMAGE_EXTENSIONS.isdisjoint(PDF_EXTENSIONS)


def test_format_checks_are_case_insensitive() -> None:
    assert is_supported_path(Path("СКАН.JPG"))
    assert is_supported_path(Path("scan.PdF"))
    assert is_image_path(Path("scan.TiFf"))
    assert is_pdf_path(Path("scan.PDF"))
    assert not is_supported_path(Path("notes.txt"))
    assert not is_supported_path(Path("no_extension"))
