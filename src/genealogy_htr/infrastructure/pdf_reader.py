"""Чтение и рендеринг PDF через PyMuPDF."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from genealogy_htr.application.import_result import ImportErrorCode, ReaderError
from genealogy_htr.platform_paths import extended_length_path

PDF_RENDER_DPI = 300


class PdfReader:
    """Рендерит страницы PDF в рабочие PNG с целевым разрешением 300 DPI."""

    def read_pages(self, source_path: Path, output_dir: Path, file_token: str) -> list[Path]:
        try:
            document = pymupdf.open(str(extended_length_path(source_path)))
        except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError, ValueError) as exc:
            raise ReaderError(
                ImportErrorCode.INVALID_PDF,
                "PDF повреждён или не является PDF-файлом.",
            ) from exc

        try:
            if getattr(document, "needs_pass", False):
                raise ReaderError(
                    ImportErrorCode.PASSWORD_PROTECTED_PDF,
                    "PDF защищён паролем.",
                )

            try:
                page_count = int(document.page_count)
            except (RuntimeError, ValueError) as exc:
                raise ReaderError(
                    ImportErrorCode.INVALID_PDF,
                    "PDF повреждён или не является PDF-файлом.",
                ) from exc

            if page_count < 1:
                raise ReaderError(
                    ImportErrorCode.NO_PAGES,
                    "файл не содержит доступных страниц.",
                )

            page_paths: list[Path] = []
            for page_index in range(page_count):
                try:
                    page = document.load_page(page_index)
                    pixmap = page.get_pixmap(
                        dpi=PDF_RENDER_DPI,
                        colorspace=pymupdf.csRGB,
                        alpha=False,
                    )
                except Exception as exc:  # noqa: BLE001 - повреждённая страница PDF
                    raise ReaderError(
                        ImportErrorCode.INVALID_PDF,
                        "не удалось прочитать одну из страниц PDF.",
                    ) from exc

                target = output_dir / f"{file_token}_page_{page_index + 1:04d}.png"
                try:
                    extended_length_path(output_dir).mkdir(parents=True, exist_ok=True)
                    extended_length_path(target).write_bytes(pixmap.tobytes("png"))
                except OSError as exc:
                    raise ReaderError(
                        ImportErrorCode.READ_ERROR,
                        "не удалось сохранить рабочее изображение страницы.",
                    ) from exc

                page_paths.append(target)
            return page_paths
        finally:
            document.close()
