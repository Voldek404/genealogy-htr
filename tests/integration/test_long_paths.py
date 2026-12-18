"""Интеграционный сценарий импорта, проекта и экспорта в длинных путях."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from genealogy_htr.application.export_text import ExportMode, ExportRequest, run_export
from genealogy_htr.application.save_project import load_project, save_project
from genealogy_htr.domain import Document, DocumentProject, PageStatus
from genealogy_htr.infrastructure.app_settings import AppSettings, JsonSettingsStore
from genealogy_htr.infrastructure.import_service import create_import_scenario
from genealogy_htr.infrastructure.logging_config import (
    configure_logging,
    configured_log_path,
    reset_logging,
)
from genealogy_htr.infrastructure.model_store import ModelStore, parse_model_catalog
from genealogy_htr.infrastructure.project_repository import JsonProjectRepository
from genealogy_htr.infrastructure.text_writer import AtomicTextWriter
from tests.helpers import create_image, file_sha256


def _deep_directory(base: Path) -> Path:
    segment = "длинный_путь_архивного_дела_" * 3
    deep = base
    for _ in range(4):
        deep = deep / segment
    return deep


def _project_from_documents(documents: list[Document]) -> DocumentProject:
    project = DocumentProject(name="Проект")
    for document in documents:
        project.add_document(document)
    return project


def test_import_project_settings_export_logs_and_models_in_long_paths(tmp_path: Path) -> None:
    root = _deep_directory(tmp_path / "данные")
    assert len(str(root)) > 300
    source_dir = root / "исходники"
    working_dir = root / "рабочие"
    source_dir.mkdir(parents=True)
    source = create_image(source_dir / "Метрическая книга 1912 (скан).png")
    original_hash = file_sha256(source)

    import_result = create_import_scenario(working_dir).import_files([source])

    assert import_result.errors == []
    document = import_result.documents[0]
    page = document.pages[0]
    assert page.status == PageStatus.PENDING
    assert page.image_path is not None
    assert page.image_path.is_relative_to(working_dir)
    assert page.image_path.exists()
    assert file_sha256(source) == original_hash

    project = _project_from_documents(import_result.documents)
    page.machine_text = "Машинный текст"
    page.corrected_text = "Исправленный текст"
    page.status = PageStatus.USER_CORRECTED

    project_path = _deep_directory(tmp_path / "проект") / "current.ghtr"
    saved = save_project(project, JsonProjectRepository(), project_path)
    assert saved.success is True
    assert project_path.is_file()

    loaded = load_project(JsonProjectRepository(), project_path)
    assert loaded.error_code is None
    assert loaded.project is not None
    restored_page = loaded.project.documents[0].pages[0]
    assert restored_page.corrected_text == "Исправленный текст"
    assert restored_page.status == PageStatus.USER_CORRECTED
    assert restored_page.image_path == page.image_path

    settings_path = root / "settings.json"
    settings_store = JsonSettingsStore(settings_path)
    settings_store.save(
        AppSettings(
            normalization_warning_shown=True,
            models_directory=str(root / "модели"),
        )
    )
    assert settings_store.load() == AppSettings(
        normalization_warning_shown=True,
        models_directory=str(root / "модели"),
    )

    export_dir = root / "результаты экспорта"
    export_target = export_dir / "Метрическая книга 1912.txt"
    export_result = run_export(
        loaded.project,
        restored_page,
        ExportRequest(mode=ExportMode.PAGE, destination=export_target),
        writer=AtomicTextWriter(),
        confirm_overwrite=lambda _path: False,
    )
    assert export_result.success is True
    assert export_target.read_text(encoding="utf-8") == "Исправленный текст"
    assert [item.name for item in export_dir.iterdir()] == [export_target.name]

    logs_dir = root / "журналы"
    try:
        log_path = configure_logging(logs_dir)
        assert configured_log_path() == log_path
        logging.getLogger("genealogy_htr").info("Long path check: code=ok")
        assert log_path.is_file()
        assert "Long path check" in log_path.read_text(encoding="utf-8")
    finally:
        reset_logging()

    model_payload = b"tiny-model-payload"
    catalog = parse_model_catalog(
        {
            "schema_version": 1,
            "models": {
                "segmenter": {
                    "title": "Test",
                    "repo_id": "example/model",
                    "revision": "a" * 40,
                    "license": "MIT",
                    "files": [
                        {
                            "path": "blla.mlmodel",
                            "size": len(model_payload),
                            "sha256": hashlib.sha256(model_payload).hexdigest(),
                        }
                    ],
                }
            },
        }
    )
    model_store = ModelStore(catalog, _deep_directory(tmp_path / "модели"))
    model_file = model_store.file_path("segmenter", "blla.mlmodel")
    model_file.parent.mkdir(parents=True)
    model_file.write_bytes(model_payload)
    assert model_store.is_ready() is True
