"""Точка запуска приложения: ``python -m genealogy_htr``."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from genealogy_htr.infrastructure.app_paths import AppDataPaths
from genealogy_htr.infrastructure.logging_config import configure_logging
from genealogy_htr.ui.main_window import MainWindow


def main() -> int:
    """Создаёт и показывает главное окно с постоянным каталогом данных."""
    app = QApplication(sys.argv)
    paths = AppDataPaths.resolve()
    paths.ensure_directories()
    configure_logging(paths.logs_dir)
    window = MainWindow(data_directory=paths.root)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
