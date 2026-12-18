"""Точка запуска приложения: ``python -m genealogy_htr``."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from genealogy_htr.infrastructure.app_paths import AppDataPaths
from genealogy_htr.infrastructure.app_settings import JsonSettingsStore
from genealogy_htr.infrastructure.logging_config import configure_logging
from genealogy_htr.infrastructure.model_store import (
    ModelCatalogError,
    ModelStore,
    load_model_catalog,
    locate_models_catalog,
    resolve_models_directory,
)
from genealogy_htr.infrastructure.recognition_factory import (
    build_default_recognition_service,
)
from genealogy_htr.ui.first_run import FirstRunDialog
from genealogy_htr.ui.main_window import MainWindow

logger = logging.getLogger(__name__)


def main() -> int:
    """Создаёт и показывает главное окно с постоянным каталогом данных."""
    app = QApplication(sys.argv)
    paths = AppDataPaths.resolve()
    paths.ensure_directories()
    configure_logging(paths.logs_dir)
    settings_store = JsonSettingsStore(paths.settings_path)

    recognition_service = None
    store: ModelStore | None = None
    catalog = None
    try:
        catalog = load_model_catalog(locate_models_catalog())
    except ModelCatalogError as exc:
        logger.warning("Models catalog unavailable: code=%s", exc.code)
    else:
        settings = settings_store.load()
        models_directory = resolve_models_directory(paths.models_dir, settings)
        store = ModelStore(catalog, models_directory)
        recognition_service = build_default_recognition_service(store)

    window = MainWindow(
        data_directory=paths.root,
        settings_store=settings_store,
        recognition_service=recognition_service,
        model_versions=catalog.pinned_versions if catalog is not None else None,
    )
    window.show()

    first_run_dialog: FirstRunDialog | None = None
    if catalog is not None and store is not None and not store.is_ready(check_hashes=False):
        first_run_dialog = FirstRunDialog(
            catalog=catalog,
            store=store,
            settings_store=settings_store,
            parent=window,
        )
        first_run_dialog.show()

    result = app.exec()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
