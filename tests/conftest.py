"""Общая настройка тестов."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault(
    "GENEALOGY_HTR_DATA_DIR",
    tempfile.mkdtemp(prefix="genealogy-htr-test-data-"),
)

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp() -> Iterator[QApplication]:
    """Создаёт один QApplication на весь тестовый сеанс."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        yield existing
        return
    app = QApplication([])
    yield app
