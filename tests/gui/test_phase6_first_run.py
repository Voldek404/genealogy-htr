"""GUI-тесты первого запуска и загрузки моделей без сети и реальных ML-моделей."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from genealogy_htr.infrastructure.app_settings import (
    InMemorySettingsStore,
    JsonSettingsStore,
)
from genealogy_htr.infrastructure.model_store import (
    CANCEL_MESSAGE,
    INTEGRITY_ERROR_MESSAGE,
    ModelCatalog,
    ModelDownloadCancelled,
    ModelDownloadError,
    ModelStore,
    load_model_catalog,
    parse_model_catalog,
)
from genealogy_htr.ui.first_run import (
    FIRST_RUN_TITLE,
    MODELS_MANAGER_TITLE,
    NOT_READY_STATUS,
    READY_STATUS,
    FirstRunDialog,
)


def _wait_until(predicate: Callable[[], bool], timeout_ms: int = 5000) -> None:
    elapsed = 0
    while not predicate() and elapsed < timeout_ms:
        QTest.qWait(10)
        elapsed += 10
    assert predicate(), "Условие не выполнилось вовремя"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _small_catalog(content: bytes = b"0123456789") -> ModelCatalog:
    return parse_model_catalog(
        {
            "schema_version": 1,
            "models": {
                "segmenter": {
                    "title": "Test",
                    "repo_id": "example/model",
                    "revision": "b" * 40,
                    "license": "Apache-2.0",
                    "files": [
                        {
                            "path": "weights.bin",
                            "size": len(content),
                            "sha256": _sha256(content),
                        }
                    ],
                }
            },
        }
    )


class NeverCalledDownloader:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def download(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        self.calls.append("called")
        raise AssertionError("Сеть не должна вызываться")


class GatedDownloader:
    def __init__(self, content: bytes) -> None:
        self.content = content
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Any = None,
        cancel_requested: Any = None,
    ) -> None:
        del url, cancel_requested
        self.calls += 1
        half = len(self.content) // 2
        destination.write_bytes(self.content[:half])
        if on_progress is not None:
            on_progress(half, len(self.content))
        self.started.set()
        assert self.release.wait(timeout=5)
        destination.write_bytes(self.content)
        if on_progress is not None:
            on_progress(len(self.content), len(self.content))


class FlakyDownloader:
    def __init__(self, content: bytes) -> None:
        self.content = content
        self.calls = 0

    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Any = None,
        cancel_requested: Any = None,
    ) -> None:
        del url, cancel_requested
        self.calls += 1
        if self.calls == 1:
            destination.write_bytes(b"bad")
            if on_progress is not None:
                on_progress(len(b"bad"), len(self.content))
            return
        destination.write_bytes(self.content)
        if on_progress is not None:
            on_progress(len(self.content), len(self.content))


class SlowCancelDownloader:
    def __init__(self, content: bytes) -> None:
        self.content = content
        self.started = threading.Event()
        self.calls = 0

    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Any = None,
        cancel_requested: Any = None,
    ) -> None:
        del url
        self.calls += 1
        destination.write_bytes(self.content[:4])
        if on_progress is not None:
            on_progress(4, len(self.content))
        self.started.set()
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if cancel_requested is not None and cancel_requested():
                raise ModelDownloadCancelled()
            time.sleep(0.01)
        raise ModelDownloadError("network_error", "timeout")


class FailingDownloader:
    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Any = None,
        cancel_requested: Any = None,
    ) -> None:
        del url, destination, on_progress, cancel_requested
        raise ModelDownloadError("network_error", "не удалось скачать")


def test_first_run_dialog_shows_purpose_volume_directory_and_does_not_download(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    catalog_path = Path(__file__).resolve().parents[2] / "models.toml"
    catalog = load_model_catalog(catalog_path)
    downloader = NeverCalledDownloader()
    store = ModelStore(catalog, tmp_path / "models", downloader=downloader)
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        assert dialog.windowTitle() == FIRST_RUN_TITLE
        description = dialog.findChild(
            type(dialog.status_label), "firstRunDescriptionLabel"
        )
        assert description is not None
        assert "модели" in description.text().lower()
        assert "интернет" in description.text().lower()
        size_label = dialog.findChild(type(dialog.status_label), "downloadSizeLabel")
        assert size_label is not None
        assert "2,5 ГБ" in size_label.text()
        assert str(tmp_path / "models") in dialog.models_directory_label.text()
        assert dialog.status_label.text() == NOT_READY_STATUS
        assert dialog.download_button.text() == "Скачать модели"
        assert dialog.download_button.isEnabled() is True
        assert dialog.cancel_button.isEnabled() is False
        assert dialog.close_button.text() == "Позже"
        assert dialog.progress_bar.value() == 0
        assert dialog.is_ready is False
        assert downloader.calls == []
    finally:
        dialog.close()


def test_first_run_download_shows_progress_verifies_and_finishes(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    downloader = GatedDownloader(content)
    store = ModelStore(catalog, tmp_path / "models", downloader=downloader)
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    ready_signals: list[int] = []
    dialog.models_ready.connect(lambda: ready_signals.append(1))
    target = tmp_path / "models" / "segmenter" / "weights.bin"
    try:
        dialog.download_button.click()

        assert dialog.is_busy is True
        assert dialog.download_button.isEnabled() is False
        assert dialog.choose_directory_button.isEnabled() is False
        assert dialog.cancel_button.isEnabled() is True
        assert dialog.close_button.isEnabled() is False

        _wait_until(
            lambda: downloader.started.is_set() and dialog.progress_bar.value() == 50
        )
        assert dialog.is_ready is False
        assert not target.exists()
        assert "50%" in dialog.status_label.text()

        downloader.release.set()
        _wait_until(lambda: not dialog.is_busy and dialog.is_ready)

        assert dialog.progress_bar.value() == 100
        assert dialog.status_label.text() == READY_STATUS
        assert dialog.download_button.isEnabled() is False
        assert dialog.cancel_button.isEnabled() is False
        assert dialog.close_button.text() == "Закрыть"
        assert ready_signals == [1]
        assert target.read_bytes() == content
        assert downloader.calls == 1
        assert list((tmp_path / "models").rglob("*.part")) == []
        assert store.is_ready() is True
    finally:
        downloader.release.set()
        dialog.close()


def test_first_run_failure_shows_safe_message_and_retry_succeeds(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    downloader = FlakyDownloader(content)
    store = ModelStore(catalog, tmp_path / "models", downloader=downloader)
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        dialog.download_button.click()
        _wait_until(lambda: not dialog.is_busy)

        assert dialog.is_ready is False
        assert dialog.status_label.text() == INTEGRITY_ERROR_MESSAGE
        assert dialog.download_button.text() == "Повторить загрузку"
        assert dialog.download_button.isEnabled() is True
        assert dialog.close_button.text() == "Позже"
        assert not (tmp_path / "models" / "segmenter" / "weights.bin").exists()

        dialog.download_button.click()
        _wait_until(lambda: not dialog.is_busy)

        assert dialog.is_ready is True
        assert dialog.status_label.text() == READY_STATUS
        assert dialog.progress_bar.value() == 100
        assert dialog.download_button.isEnabled() is False
        assert downloader.calls == 2
        assert (
            tmp_path / "models" / "segmenter" / "weights.bin"
        ).read_bytes() == content
    finally:
        dialog.close()


def test_first_run_cancel_stops_download_without_ready_model(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    downloader = SlowCancelDownloader(content)
    store = ModelStore(catalog, tmp_path / "models", downloader=downloader)
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        dialog.download_button.click()
        _wait_until(lambda: downloader.started.is_set())
        dialog.cancel_button.click()

        _wait_until(lambda: not dialog.is_busy)

        assert dialog.is_ready is False
        assert dialog.status_label.text() == CANCEL_MESSAGE
        assert dialog.download_button.isEnabled() is True
        assert dialog.download_button.text() == "Скачать модели"
        assert dialog.cancel_button.isEnabled() is False
        assert not (tmp_path / "models" / "segmenter" / "weights.bin").exists()
        assert list((tmp_path / "models").rglob("*.part")) == []
        assert downloader.calls == 1
    finally:
        dialog.close()


def test_first_run_close_during_download_cancels_and_stops_worker(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"model-bytes"
    catalog = _small_catalog(content)
    downloader = SlowCancelDownloader(content)
    store = ModelStore(catalog, tmp_path / "models", downloader=downloader)
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        dialog.download_button.click()
        _wait_until(lambda: downloader.started.is_set())
        started = time.monotonic()
        dialog.close()
        elapsed = time.monotonic() - started

        assert elapsed < 4.0
        assert dialog.is_busy is False
        assert dialog._worker_resources == []  # type: ignore[attr-defined]
        assert store.is_ready(check_hashes=False) is False
    finally:
        dialog.close()


def test_first_run_choose_directory_updates_settings_and_ready_state(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    default_dir = tmp_path / "default-models"
    custom_dir = tmp_path / "custom-models"
    target = custom_dir / "segmenter" / "weights.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    downloader = NeverCalledDownloader()
    store = ModelStore(catalog, default_dir, downloader=downloader)
    settings_path = tmp_path / "data" / "settings.json"
    settings_store = JsonSettingsStore(settings_path)
    responses: list[Path | None] = [None, custom_dir]
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=settings_store,
        directory_chooser=lambda _current: responses.pop(0),
    )
    try:
        dialog.choose_directory_button.click()
        assert dialog.is_ready is False
        assert store.root == default_dir
        assert not settings_path.exists()

        dialog.choose_directory_button.click()

        assert dialog.is_ready is True
        assert store.root == custom_dir
        assert str(custom_dir) in dialog.models_directory_label.text()
        assert dialog.status_label.text() == READY_STATUS
        assert dialog.download_button.isEnabled() is False
        assert dialog.close_button.text() == "Закрыть"
        assert settings_store.load().models_directory == str(custom_dir)
        saved_settings = json.loads(settings_path.read_text(encoding="utf-8"))
        assert saved_settings["models_directory"] == str(custom_dir)
        assert downloader.calls == []
    finally:
        dialog.close()


def test_first_run_refresh_state_tracks_models_and_ready_title(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    target = tmp_path / "models" / "segmenter" / "weights.bin"
    store = ModelStore(catalog, tmp_path / "models", downloader=NeverCalledDownloader())
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        assert dialog.is_ready is False
        assert dialog.windowTitle() == FIRST_RUN_TITLE
        assert dialog.title_label.text() == FIRST_RUN_TITLE

        target.parent.mkdir(parents=True)
        target.write_bytes(content)
        dialog.refresh_state()

        assert dialog.is_ready is True
        assert dialog.windowTitle() == MODELS_MANAGER_TITLE
        assert dialog.title_label.text() == MODELS_MANAGER_TITLE
        assert dialog.status_label.text() == READY_STATUS
        assert dialog.progress_bar.value() == 100
        assert dialog.download_button.isEnabled() is False
        assert dialog.close_button.text() == "Закрыть"

        target.unlink()
        dialog.refresh_state()

        assert dialog.is_ready is False
        assert dialog.windowTitle() == FIRST_RUN_TITLE
        assert dialog.status_label.text() == NOT_READY_STATUS
        assert dialog.progress_bar.value() == 0
        assert dialog.download_button.isEnabled() is True
        assert dialog.download_button.text() == "Скачать модели"
        assert dialog.close_button.text() == "Позже"
    finally:
        dialog.close()


def test_first_run_ready_dialog_disables_download(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    target = tmp_path / "models" / "segmenter" / "weights.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    downloader = NeverCalledDownloader()
    store = ModelStore(catalog, tmp_path / "models", downloader=downloader)
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        assert dialog.is_ready is True
        assert dialog.status_label.text() == READY_STATUS
        assert dialog.download_button.isEnabled() is False
        assert dialog.close_button.text() == "Закрыть"
    finally:
        dialog.close()


def test_first_run_download_failure_shows_safe_error_and_retry_available(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    content = b"0123456789"
    catalog = _small_catalog(content)
    store = ModelStore(catalog, tmp_path / "models", downloader=FailingDownloader())
    dialog = FirstRunDialog(
        catalog=catalog,
        store=store,
        settings_store=InMemorySettingsStore(),
    )
    try:
        dialog.download_button.click()
        _wait_until(lambda: not dialog.is_busy)

        assert dialog.status_label.text() == "не удалось скачать"
        assert dialog.download_button.text() == "Повторить загрузку"
        assert dialog.download_button.isEnabled() is True
        assert dialog.close_button.isEnabled() is True
    finally:
        dialog.close()
