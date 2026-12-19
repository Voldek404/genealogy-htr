"""Тесты каталога закреплённых моделей, проверки целостности и загрузки."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from genealogy_htr.infrastructure.app_settings import AppSettings
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.infrastructure.model_store import (
    CANCEL_MESSAGE,
    DOWNLOAD_ERROR_MESSAGE,
    INTEGRITY_ERROR_MESSAGE,
    WRITE_ERROR_MESSAGE,
    HttpsDownloader,
    ModelCatalogError,
    ModelDownloadCancelled,
    ModelDownloadError,
    ModelDownloadProgress,
    ModelStore,
    ModelStoreError,
    load_model_catalog,
    parse_model_catalog,
    resolve_models_directory,
)
from genealogy_htr.ui.workers import ModelDownloadWorker


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _catalog_data(
    *,
    content: bytes = b"model-bytes",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    files = [
        {
            "path": "weights.bin",
            "size": len(content),
            "sha256": _sha256(content),
        }
    ]
    if extra:
        files.append(extra)
    return {
        "schema_version": 1,
        "models": {
            "segmenter": {
                "title": "Test model",
                "repo_id": "example/model",
                "revision": "a" * 40,
                "license": "Apache-2.0",
                "files": files,
            }
        },
    }


def _small_catalog(content: bytes = b"model-bytes"):
    return parse_model_catalog(_catalog_data(content=content))


def _store(tmp_path: Path, catalog: Any, downloader: Any = None) -> ModelStore:
    return ModelStore(catalog, tmp_path / "models", downloader=downloader)


class RecordingDownloader:
    def __init__(self, payloads: dict[str, bytes]) -> None:
        self.payloads = payloads
        self.calls: list[Path] = []

    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Any = None,
        cancel_requested: Any = None,
    ) -> None:
        del cancel_requested
        self.calls.append(destination)
        payload = self.payloads[url]
        destination.write_bytes(payload)
        if on_progress is not None:
            on_progress(len(payload), len(payload))


class FailingDownloader:
    def download(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        raise AssertionError("Сеть не должна использоваться при локальных моделях")


def test_repository_models_toml_has_pinned_catalog() -> None:
    catalog_path = Path(__file__).resolve().parents[2] / "models.toml"
    catalog = load_model_catalog(catalog_path)

    assert catalog.schema_version == 1
    assert catalog.model_keys == ("segmenter", "recognizer")
    segmenter = catalog.spec("segmenter")
    assert segmenter.repo_id == "small-models-for-glam/kraken-blla-base"
    assert segmenter.revision == "3e91a744c37defc10c3714d9f0f4fa54174fe5c0"
    assert [item.path for item in segmenter.files] == ["blla.mlmodel"]
    assert segmenter.files[0].size_bytes == 5047641
    assert (
        segmenter.files[0].sha256
        == "a3ccc7309fe8df62d1cbd372706edc73db6a2a32806e3758522ed8528a734073"
    )

    recognizer = catalog.spec("recognizer")
    assert recognizer.repo_id == "Kansallisarkisto/cyrillic-large-handwritten"
    assert recognizer.revision == "e2f188dd4269b51fd3b4f0dfaccd0d2e39fd103f"
    assert [item.path for item in recognizer.files] == [
        "config.json",
        "generation_config.json",
        "model.safetensors",
        "processor_config.json",
        "tokenizer.json",
        "tokenizer_config.json",
    ]
    by_path = {item.path: item for item in recognizer.files}
    assert by_path["model.safetensors"].size_bytes == 2442307624
    assert (
        by_path["model.safetensors"].sha256
        == "b90967859aaad80491df4001209adf9a269ca1744a9134c20f3e0182e453da67"
    )
    assert catalog.pinned_versions == {
        "segmenter": segmenter.revision,
        "recognizer": recognizer.revision,
    }
    assert 2_400_000_000 < catalog.total_size_bytes < 2_500_000_000
    for key in catalog.model_keys:
        spec = catalog.spec(key)
        for item in spec.files:
            url = catalog.file_url(key, item.path)
            assert url.startswith("https://huggingface.co/")
            assert spec.revision in url
            assert item.path in url
            assert len(item.sha256) == 64
            assert len(spec.revision) == 40


def test_catalog_rejects_unpinned_or_malformed_data() -> None:
    parse_model_catalog(_catalog_data())

    with pytest.raises(ModelCatalogError):
        parse_model_catalog({"schema_version": 2, "models": {}})
    with pytest.raises(ModelCatalogError):
        parse_model_catalog({"schema_version": 1, "models": {}})

    unpinned = _catalog_data()
    unpinned["models"]["segmenter"]["revision"] = "main"
    with pytest.raises(ModelCatalogError):
        parse_model_catalog(unpinned)

    bad_hash = _catalog_data()
    bad_hash["models"]["segmenter"]["files"][0]["sha256"] = "not-a-sha"
    with pytest.raises(ModelCatalogError):
        parse_model_catalog(bad_hash)

    traversal = _catalog_data()
    traversal["models"]["segmenter"]["files"][0]["path"] = "../escape.bin"
    with pytest.raises(ModelCatalogError):
        parse_model_catalog(traversal)


def test_unknown_model_is_controlled_error(tmp_path: Path) -> None:
    store = _store(tmp_path, _small_catalog())

    with pytest.raises(ModelStoreError) as error:
        store.verify_model("missing")

    assert error.value.code == "unknown_model"


def test_models_directory_uses_settings_override(tmp_path: Path) -> None:
    default = tmp_path / "default-models"
    custom = tmp_path / "custom-models"

    assert resolve_models_directory(default, AppSettings()) == default
    assert (
        resolve_models_directory(default, AppSettings(models_directory=str(custom)))
        == custom
    )


def test_verify_detects_missing_size_and_hash_mismatch(tmp_path: Path) -> None:
    content = b"model-bytes"
    catalog = _small_catalog(content)
    store = _store(tmp_path, catalog)

    missing = store.verify_model("segmenter")
    assert missing.healthy is False
    assert "weights.bin:missing" in missing.issues

    target = store.file_path("segmenter", "weights.bin")
    target.parent.mkdir(parents=True)
    target.write_bytes(b"short")
    size_result = store.verify_model("segmenter")
    assert size_result.healthy is False
    assert "weights.bin:size_mismatch" in size_result.issues

    target.write_bytes(b"wrong-same!")
    assert len(target.read_bytes()) == len(content)
    hash_result = store.verify_model("segmenter")
    assert hash_result.healthy is False
    assert "weights.bin:hash_mismatch" in hash_result.issues
    assert store.is_ready() is False


def test_ensure_ready_downloads_verifies_and_skips_network_when_local(
    tmp_path: Path,
) -> None:
    content = b"model-bytes"
    catalog = _small_catalog(content)
    url = catalog.file_url("segmenter", "weights.bin")
    downloader = RecordingDownloader({url: content})
    store = _store(tmp_path, catalog, downloader)
    progress: list[ModelDownloadProgress] = []

    outcome = store.ensure_ready(on_progress=progress.append)

    assert outcome.already_ready is False
    assert outcome.downloaded_files == ("segmenter/weights.bin",)
    assert len(downloader.calls) == 1
    assert store.is_ready() is True
    assert progress[-1].percent == 100
    assert progress[-1].files_done == 1
    assert [item.downloaded_bytes for item in progress] == sorted(
        item.downloaded_bytes for item in progress
    )

    offline_store = _store(tmp_path, catalog, FailingDownloader())
    second = offline_store.ensure_ready()
    assert second.already_ready is True
    assert second.downloaded_files == ()


def test_ensure_ready_retry_skips_completed_file_and_cleans_partial(
    tmp_path: Path,
) -> None:
    first = b"first-file"
    second = b"second-file"
    extra = {
        "path": "second.bin",
        "size": len(second),
        "sha256": _sha256(second),
    }
    catalog = parse_model_catalog(_catalog_data(content=first, extra=extra))
    first_url = catalog.file_url("segmenter", "weights.bin")
    second_url = catalog.file_url("segmenter", "second.bin")

    class FailSecondDownloader:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def download(
            self,
            url: str,
            destination: Path,
            *,
            on_progress: Any = None,
            cancel_requested: Any = None,
        ) -> None:
            del on_progress, cancel_requested
            self.calls.append(url)
            if url == second_url:
                destination.write_bytes(b"partial")
                raise ModelDownloadError("network_error", DOWNLOAD_ERROR_MESSAGE)
            destination.write_bytes(first)

    failing = FailSecondDownloader()
    store = _store(tmp_path, catalog, failing)

    with pytest.raises(ModelDownloadError) as error:
        store.ensure_ready()

    assert error.value.code == "network_error"
    assert store.file_path("segmenter", "weights.bin").read_bytes() == first
    assert not store.file_path("segmenter", "second.bin").exists()
    part_files = list((tmp_path / "models").rglob("*.part"))
    assert part_files == []
    assert store.is_ready() is False

    retry_calls: list[str] = []

    class RetryDownloader:
        def download(
            self,
            url: str,
            destination: Path,
            *,
            on_progress: Any = None,
            cancel_requested: Any = None,
        ) -> None:
            del on_progress, cancel_requested
            retry_calls.append(url)
            destination.write_bytes(second)

    store_retry = _store(tmp_path, catalog, RetryDownloader())
    outcome = store_retry.ensure_ready()
    assert outcome.downloaded_files == ("segmenter/second.bin",)
    assert retry_calls == [second_url]
    assert first_url not in retry_calls
    assert store_retry.is_ready() is True


def test_ensure_ready_rejects_corrupted_download_without_leaving_ready_file(
    tmp_path: Path,
) -> None:
    content = b"expected-bytes"
    catalog = _small_catalog(content)
    url = catalog.file_url("segmenter", "weights.bin")
    store = _store(
        tmp_path,
        catalog,
        RecordingDownloader({url: b"corrupted-bytes!"}),
    )

    with pytest.raises(ModelDownloadError) as error:
        store.ensure_ready()

    assert error.value.code == "integrity_error"
    assert error.value.message == INTEGRITY_ERROR_MESSAGE
    assert "corrupted" not in error.value.message
    assert not store.file_path("segmenter", "weights.bin").exists()
    assert list((tmp_path / "models").rglob("*.part")) == []
    assert store.is_ready() is False

    fixed = _store(tmp_path, catalog, RecordingDownloader({url: content}))
    assert fixed.ensure_ready().already_ready is False
    assert fixed.is_ready() is True


def test_ensure_ready_cancellation_cleans_temp_and_can_resume(tmp_path: Path) -> None:
    content = b"long-model-payload"
    catalog = _small_catalog(content)
    store = _store(tmp_path, catalog, RecordingDownloader({}))

    with pytest.raises(ModelDownloadCancelled) as error:
        store.ensure_ready(cancel_requested=lambda: True)

    assert error.value.code == "cancelled"
    assert error.value.message == CANCEL_MESSAGE
    assert list((tmp_path / "models").rglob("*")) == []
    assert store.is_ready() is False

    class PartialCancelDownloader:
        def download(
            self,
            url: str,
            destination: Path,
            *,
            on_progress: Any = None,
            cancel_requested: Any = None,
        ) -> None:
            del url, on_progress, cancel_requested
            destination.write_bytes(b"partial")
            raise ModelDownloadCancelled()

    partial_store = _store(tmp_path, catalog, PartialCancelDownloader())
    with pytest.raises(ModelDownloadCancelled):
        partial_store.ensure_ready()

    assert not partial_store.file_path("segmenter", "weights.bin").exists()
    assert list((tmp_path / "models").rglob("*.part")) == []

    url = catalog.file_url("segmenter", "weights.bin")
    resume_store = _store(tmp_path, catalog, RecordingDownloader({url: content}))
    assert resume_store.ensure_ready().already_ready is False
    assert resume_store.is_ready() is True


def test_ensure_ready_write_error_is_controlled(tmp_path: Path) -> None:
    catalog = _small_catalog()
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("file", encoding="utf-8")
    store = ModelStore(catalog, blocked, downloader=RecordingDownloader({}))

    with pytest.raises(ModelDownloadError) as error:
        store.ensure_ready()

    assert error.value.code == "write_error"
    assert error.value.message == WRITE_ERROR_MESSAGE


def test_https_downloader_rejects_non_https_url(tmp_path: Path) -> None:
    with pytest.raises(ModelDownloadError) as error:
        HttpsDownloader().download("http://example.com/model", tmp_path / "out")

    assert error.value.code == "invalid_url"


def test_https_downloader_falls_back_to_direct_connection_on_urlerror(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import io
    import urllib.error
    import urllib.request

    payload = b"model-bytes"
    direct_urls: list[str] = []

    class FakeResponse(io.BytesIO):
        headers = {"Content-Length": str(len(payload))}

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            self.close()

    def failing_urlopen(*args: Any, **kwargs: Any) -> Any:
        del args, kwargs
        raise urllib.error.URLError("proxy connection refused")

    class FakeOpener:
        def open(self, request: urllib.request.Request, timeout: int = 30) -> FakeResponse:
            del timeout
            direct_urls.append(request.full_url)
            return FakeResponse(payload)

    monkeypatch.setattr(urllib.request, "urlopen", failing_urlopen)
    monkeypatch.setattr(
        urllib.request,
        "build_opener",
        lambda *handlers: FakeOpener(),
    )

    destination = tmp_path / "model.bin"
    HttpsDownloader().download("https://example.com/model.bin", destination)

    assert destination.read_bytes() == payload
    assert direct_urls == ["https://example.com/model.bin"]


def test_model_download_worker_has_no_widgets_and_logs_only_error_metadata(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    secret = "СЕКРЕТНЫЕ_ДАННЫЕ_МОДЕЛИ"
    log_path = configure_logging(tmp_path / "logs")
    try:

        class BrokenDownloader:
            def download(self, *args: Any, **kwargs: Any) -> None:
                del args, kwargs
                raise RuntimeError(secret)

        store = _store(tmp_path, _small_catalog(), BrokenDownloader())
        worker = ModelDownloadWorker(store)
        assert not any(isinstance(value, QWidget) for value in vars(worker).values())

        failed: list[tuple[str, str]] = []
        finished: list[int] = []
        worker.failed.connect(lambda code, message: failed.append((code, message)))
        worker.finished.connect(lambda: finished.append(1))
        worker.run()

        assert finished == [1]
        assert failed == [("download_error", DOWNLOAD_ERROR_MESSAGE)]
        assert secret not in failed[0][1]
        log_text = log_path.read_text(encoding="utf-8")
        assert "code=download_error" in log_text
        assert "error_type=RuntimeError" in log_text
        assert secret not in log_text
    finally:
        reset_logging()
