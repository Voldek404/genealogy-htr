"""Сборка прикладного сценария импорта с инфраструктурными читателями."""

from __future__ import annotations

from pathlib import Path

from genealogy_htr.application.import_documents import ImportDocuments
from genealogy_htr.infrastructure.image_reader import ImageReader
from genealogy_htr.infrastructure.pdf_reader import PdfReader


def create_import_scenario(working_directory: Path) -> ImportDocuments:
    """Создаёт готовый сценарий импорта для указанного рабочего каталога."""
    return ImportDocuments(
        working_directory=working_directory,
        image_reader=ImageReader(),
        pdf_reader=PdfReader(),
    )
