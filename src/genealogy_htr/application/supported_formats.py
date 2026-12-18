"""Единый список поддерживаемых форматов документов."""

from __future__ import annotations

from pathlib import Path

# Порядок используется для формирования фильтра диалога выбора файлов.
SUPPORTED_EXTENSIONS: tuple[str, ...] = (
    ".jpg",
    ".jpeg",
    ".png",
    ".tif",
    ".tiff",
    ".pdf",
)

IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff"})
PDF_EXTENSIONS: frozenset[str] = frozenset({".pdf"})
SUPPORTED_EXTENSION_SET: frozenset[str] = frozenset(SUPPORTED_EXTENSIONS)


def normalized_extension(path: Path) -> str:
    """Возвращает расширение файла в нижнем регистре."""
    return path.suffix.lower()


def is_supported_path(path: Path) -> bool:
    """Проверяет, поддерживается ли расширение файла."""
    return normalized_extension(path) in SUPPORTED_EXTENSION_SET


def is_image_path(path: Path) -> bool:
    """Проверяет, относится ли файл к поддерживаемым обычным изображениям и TIFF."""
    return normalized_extension(path) in IMAGE_EXTENSIONS


def is_pdf_path(path: Path) -> bool:
    """Проверяет, относится ли файл к PDF."""
    return normalized_extension(path) in PDF_EXTENSIONS
