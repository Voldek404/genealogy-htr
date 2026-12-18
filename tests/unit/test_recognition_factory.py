"""Тесты сборки рабочего сервиса распознавания из локального каталога моделей."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from genealogy_htr.application.recognize_pages import MODELS_UNAVAILABLE_ERROR
from genealogy_htr.domain import Page, PageStatus
from genealogy_htr.infrastructure.image_preprocessing import PillowImagePreprocessor
from genealogy_htr.infrastructure.model_store import (
    ModelStore,
    ModelStoreError,
    parse_model_catalog,
)
from genealogy_htr.infrastructure.recognition_factory import (
    build_default_recognition_service,
)
from tests.fakes import FakeImagePreprocessor


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_store(tmp_path: Path, *, with_files: bool) -> ModelStore:
    segmenter_content = b"blla-model"
    recognizer_content = b"{}"
    catalog = parse_model_catalog(
        {
            "schema_version": 1,
            "models": {
                "segmenter": {
                    "title": "Segmenter",
                    "repo_id": "example/segmenter",
                    "revision": "a" * 40,
                    "license": "Apache-2.0",
                    "files": [
                        {
                            "path": "blla.mlmodel",
                            "size": len(segmenter_content),
                            "sha256": _sha256(segmenter_content),
                        }
                    ],
                },
                "recognizer": {
                    "title": "Recognizer",
                    "repo_id": "example/recognizer",
                    "revision": "b" * 40,
                    "license": "Apache-2.0",
                    "files": [
                        {
                            "path": "config.json",
                            "size": len(recognizer_content),
                            "sha256": _sha256(recognizer_content),
                        }
                    ],
                },
            },
        }
    )
    store = ModelStore(catalog, tmp_path / "models")
    if with_files:
        segmenter_path = store.file_path("segmenter", "blla.mlmodel")
        recognizer_path = store.file_path("recognizer", "config.json")
        segmenter_path.parent.mkdir(parents=True, exist_ok=True)
        recognizer_path.parent.mkdir(parents=True, exist_ok=True)
        segmenter_path.write_bytes(segmenter_content)
        recognizer_path.write_bytes(recognizer_content)
    return store


def _recording_factories() -> tuple[
    list[tuple[Path, str]],
    list[tuple[Path, str]],
    Any,
    Any,
]:
    segmenter_calls: list[tuple[Path, str]] = []
    recognizer_calls: list[tuple[Path, str]] = []

    class FakeSegmenter:
        def find_lines(self, image: Any) -> list[Any]:
            del image
            return []

    class FakeRecognizer:
        def recognize(self, line_images: list[Any]) -> list[str]:
            del line_images
            return []

    def segmenter_factory(path: Path, *, device: str) -> Any:
        segmenter_calls.append((Path(path), device))
        return FakeSegmenter()

    def recognizer_factory(path: Path, *, device: str) -> Any:
        recognizer_calls.append((Path(path), device))
        return FakeRecognizer()

    return segmenter_calls, recognizer_calls, segmenter_factory, recognizer_factory


def test_factory_resolves_local_model_paths_and_device_once(tmp_path: Path) -> None:
    store = _make_store(tmp_path, with_files=True)
    segmenter_calls, recognizer_calls, seg_factory, rec_factory = _recording_factories()
    service = build_default_recognition_service(
        store,
        device_kind_provider=lambda: "cuda",
        preprocessor=FakeImagePreprocessor(),
        segmenter_factory=seg_factory,
        recognizer_factory=rec_factory,
    )
    page = Page(number=1, image_path=tmp_path / "page.png")

    result = service.recognize_pages([page])
    assert result.succeeded == 1
    assert page.status is PageStatus.DONE
    assert segmenter_calls == [
        (store.file_path("segmenter", "blla.mlmodel"), "cuda")
    ]
    assert recognizer_calls == [(store.model_directory("recognizer"), "cuda")]

    second_page = Page(number=2, image_path=tmp_path / "page2.png")
    second_result = service.recognize_pages([second_page])
    assert second_result.succeeded == 1
    assert len(segmenter_calls) == 1
    assert len(recognizer_calls) == 1


def test_factory_marks_pages_unavailable_when_model_files_missing(tmp_path: Path) -> None:
    store = _make_store(tmp_path, with_files=False)
    segmenter_calls, recognizer_calls, seg_factory, rec_factory = _recording_factories()
    service = build_default_recognition_service(
        store,
        device_kind_provider=lambda: "cpu",
        preprocessor=FakeImagePreprocessor(),
        segmenter_factory=seg_factory,
        recognizer_factory=rec_factory,
    )
    page = Page(number=1, image_path=tmp_path / "page.png")

    result = service.recognize_pages([page])

    assert result.failed == 1
    assert result.results[0].error_code == MODELS_UNAVAILABLE_ERROR
    assert page.status is PageStatus.ERROR
    assert segmenter_calls == []
    assert recognizer_calls == []
    assert service.models_loaded is False


def test_factory_uses_pillow_preprocessor_by_default(tmp_path: Path) -> None:
    store = _make_store(tmp_path, with_files=True)
    service = build_default_recognition_service(
        store,
        device_kind_provider=lambda: "cpu",
        segmenter_factory=_recording_factories()[2],
        recognizer_factory=_recording_factories()[3],
    )
    assert isinstance(service._preprocessor, PillowImagePreprocessor)  # noqa: SLF001


def test_model_directory_validates_key_and_returns_subdirectory(tmp_path: Path) -> None:
    store = _make_store(tmp_path, with_files=True)
    assert store.model_directory("recognizer") == tmp_path / "models" / "recognizer"
    try:
        store.model_directory("unknown")
    except ModelStoreError as exc:
        assert exc.code == "unknown_model"
    else:
        raise AssertionError("Неизвестный ключ модели должен давать ModelStoreError")
