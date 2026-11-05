"""Главное окно приложения."""

from __future__ import annotations

from PySide6.QtWidgets import QMainWindow


class MainWindow(QMainWindow):
    """Минимальное главное окно каркаса приложения."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Genealogy HTR")
        self.setMinimumSize(1000, 700)
