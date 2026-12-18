"""Точка запуска приложения: ``python -m genealogy_htr``."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from genealogy_htr.infrastructure.working_directory import SessionWorkingDirectory
from genealogy_htr.ui.main_window import MainWindow


def main() -> int:
    """Создаёт и показывает главное окно приложения."""
    app = QApplication(sys.argv)
    workspace = SessionWorkingDirectory.create()
    try:
        window = MainWindow(working_directory=workspace.path)
        window.show()
        return app.exec()
    finally:
        workspace.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
