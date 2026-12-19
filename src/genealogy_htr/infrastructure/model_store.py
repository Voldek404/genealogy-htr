"""Каталог закреплённых моделей, проверка целостности и загрузка по HTTPS."""

from __future__ import annotations

import hashlib
import http.client
import logging
import os
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from genealogy_htr.infrastructure.app_settings import AppSettings
from genealogy_htr.platform_paths import extended_length_path

logger = logging.getLogger(__name__)

CATALOG_SCHEMA_VERSION = 1
CATALOG_ENV = "GENEALOGY_HTR_MODELS_TOML"
DOWNLOAD_CHUNK_SIZE = 1024 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 30

DOWNLOAD_ERROR_MESSAGE = (
    "Не удалось скачать модели. Проверьте подключение к интернету и повторите попытку."
)
INTEGRITY_ERROR_MESSAGE = "Скачанные файлы моделей повреждены. Повторите загрузку."
CANCEL_MESSAGE = "Загрузка моделей отменена."
WRITE_ERROR_MESSAGE = (
    "Не удалось сохранить модели. Проверьте свободное место и права доступа к каталогу."
)
CATALOG_ERROR_MESSAGE = "Не удалось прочитать каталог моделей."


class ModelStoreError(Exception):
    """Контролируемая ошибка каталога или загрузки моделей."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ModelCatalogError(ModelStoreError):
    """Ошибка чтения или проверки models.toml."""

    def __init__(self, message: str = CATALOG_ERROR_MESSAGE) -> None:
        super().__init__("invalid_catalog", message)


class ModelDownloadError(ModelStoreError):
    """Ошибка сети, записи или целостности при загрузке модели."""


class ModelDownloadCancelled(ModelDownloadError):
    """Загрузка моделей отменена пользователем."""

    def __init__(self) -> None:
        super().__init__("cancelled", CANCEL_MESSAGE)


@dataclass(frozen=True, slots=True)
class ModelFile:
    """Один закреплённый файл модели."""

    path: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """Описание одной модели из models.toml."""

    key: str
    title: str
    repo_id: str
    revision: str
    license: str
    files: tuple[ModelFile, ...]

    @property
    def size_bytes(self) -> int:
        """Суммарный размер файлов модели."""
        return sum(item.size_bytes for item in self.files)


@dataclass(frozen=True, slots=True)
class ModelCatalog:
    """Каталог закреплённых моделей по HTTPS."""

    schema_version: int
    models: Mapping[str, ModelSpec]

    @property
    def total_size_bytes(self) -> int:
        """Суммарный размер всех файлов каталога."""
        return sum(spec.size_bytes for spec in self.models.values())

    @property
    def model_keys(self) -> tuple[str, ...]:
        """Ключи моделей в порядке каталога."""
        return tuple(self.models)

    @property
    def pinned_versions(self) -> dict[str, str]:
        """Закреплённые revision моделей для записи в проект."""
        return {key: spec.revision for key, spec in self.models.items()}

    def spec(self, key: str) -> ModelSpec:
        """Возвращает описание модели по ключу."""
        try:
            return self.models[key]
        except KeyError as exc:
            raise ModelStoreError("unknown_model", "Модель не найдена в каталоге.") from exc

    def file_url(self, model_key: str, relative_path: str) -> str:
        """Строит HTTPS-адрес закреплённого файла модели."""
        spec = self.spec(model_key)
        repo = urllib.parse.quote(spec.repo_id, safe="/")
        path = urllib.parse.quote(relative_path, safe="/")
        revision = urllib.parse.quote(spec.revision, safe="")
        return f"https://huggingface.co/{repo}/resolve/{revision}/{path}"


@dataclass(frozen=True, slots=True)
class FileVerification:
    """Результат проверки одного файла модели."""

    path: str
    healthy: bool
    issues: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ModelVerification:
    """Результат проверки всех файлов модели."""

    model_key: str
    files: tuple[FileVerification, ...]

    @property
    def healthy(self) -> bool:
        """Все ли файлы модели на месте и целы."""
        return bool(self.files) and all(item.healthy for item in self.files)

    @property
    def issues(self) -> tuple[str, ...]:
        """Плоские коды проблем для журнала и тестов."""
        return tuple(
            f"{item.path}:{issue}"
            for item in self.files
            for issue in item.issues
        )


@dataclass(frozen=True, slots=True)
class ModelDownloadProgress:
    """Снимок прогресса загрузки моделей в байтах."""

    total_bytes: int
    downloaded_bytes: int
    files_total: int
    files_done: int
    current_file: str = ""

    @property
    def percent(self) -> int:
        """Процент завершения от 0 до 100."""
        if self.total_bytes <= 0:
            return 100
        return max(0, min(100, int(self.downloaded_bytes * 100 / self.total_bytes)))


@dataclass(frozen=True, slots=True)
class ModelDownloadOutcome:
    """Итог обеспечения готовности моделей."""

    downloaded_files: tuple[str, ...] = ()
    already_ready: bool = False


class FileDownloader(Protocol):
    """Абстракция потоковой загрузки файла во временный путь."""

    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Callable[[int, int | None], None] | None = None,
        cancel_requested: Callable[[], bool] | None = None,
    ) -> None:
        """Скачивает url в destination; при отмене бросает ModelDownloadCancelled."""
        ...


def _download_error_detail(exc: BaseException) -> str:
    """Короткое безопасное описание сетевой ошибки без URL и query-параметров."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"http_status={exc.code}"
    reason = getattr(exc, "reason", exc)
    text = str(reason).splitlines()[0] if str(reason) else ""
    if "?" in text:
        text = text.split("?", 1)[0]
    return f"reason_type={type(reason).__name__} reason={text[:160]}"


def _direct_opener() -> urllib.request.OpenerDirector:
    """Opener без системного прокси для обхода недоступного прокси на Windows."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _certifi_direct_opener() -> urllib.request.OpenerDirector | None:
    """Opener с сертификатами certifi, если пакет доступен в окружении."""
    try:
        import ssl

        import certifi
    except ImportError:
        return None
    try:
        context = ssl.create_default_context(cafile=certifi.where())
    except (OSError, ssl.SSLError):
        return None
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
    )


def _open_download_response(
    request: urllib.request.Request,
    cancel_requested: Callable[[], bool] | None,
) -> Any:
    """Открывает HTTPS-ответ, пробуя прямое соединение и certifi при сбое."""
    attempts: list[tuple[str, Callable[[], Any]]] = [
        (
            "default",
            lambda: urllib.request.urlopen(  # noqa: S310 - схема https проверена выше
                request,
                timeout=DOWNLOAD_TIMEOUT_SECONDS,
            ),
        ),
        (
            "direct",
            lambda: _direct_opener().open(
                request,
                timeout=DOWNLOAD_TIMEOUT_SECONDS,
            ),
        ),
    ]
    certifi_opener = _certifi_direct_opener()
    if certifi_opener is not None:
        attempts.append(
            (
                "direct_certifi",
                lambda: certifi_opener.open(
                    request,
                    timeout=DOWNLOAD_TIMEOUT_SECONDS,
                ),
            )
        )

    errors: list[tuple[str, BaseException]] = []
    for name, open_response in attempts:
        if cancel_requested is not None and cancel_requested():
            raise ModelDownloadCancelled()
        try:
            return open_response()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            errors.append((name, exc))
            logger.warning(
                "Model file download attempt failed: code=network_error "
                "attempt=%s error_type=%s %s",
                name,
                type(exc).__name__,
                _download_error_detail(exc),
            )
    assert errors
    last_error = errors[-1][1]
    raise ModelDownloadError("network_error", DOWNLOAD_ERROR_MESSAGE) from last_error


class HttpsDownloader:
    """Загружает файл только по HTTPS потоково, с проверкой отмены."""

    def download(
        self,
        url: str,
        destination: Path,
        *,
        on_progress: Callable[[int, int | None], None] | None = None,
        cancel_requested: Callable[[], bool] | None = None,
    ) -> None:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ModelDownloadError("invalid_url", DOWNLOAD_ERROR_MESSAGE)
        if cancel_requested is not None and cancel_requested():
            raise ModelDownloadCancelled()
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "GenealogyHTR/0.1"},
        )
        try:
            response = _open_download_response(request, cancel_requested)
            with response, extended_length_path(destination).open("wb") as handle:
                raw_length = response.headers.get("Content-Length")
                content_length: int | None = None
                if isinstance(raw_length, str):
                    try:
                        content_length = int(raw_length)
                    except ValueError:
                        content_length = None
                written = 0
                while True:
                    if cancel_requested is not None and cancel_requested():
                        raise ModelDownloadCancelled()
                    chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    handle.write(chunk)
                    written += len(chunk)
                    if on_progress is not None:
                        on_progress(written, content_length)
                handle.flush()
                os.fsync(handle.fileno())
                if cancel_requested is not None and cancel_requested():
                    raise ModelDownloadCancelled()
        except (ModelDownloadError, ModelDownloadCancelled):
            raise
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            logger.warning(
                "Model file download failed: code=network_error error_type=%s %s",
                type(exc).__name__,
                _download_error_detail(exc),
            )
            raise ModelDownloadError("network_error", DOWNLOAD_ERROR_MESSAGE) from exc


def _validate_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelCatalogError()
    normalized = value.replace("\\", "/")
    if normalized.startswith("/") or "\\" in value:
        raise ModelCatalogError()
    parts = normalized.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ModelCatalogError()
    return normalized


def _parse_model(key: str, raw: Any) -> ModelSpec:
    if not isinstance(raw, dict):
        raise ModelCatalogError()
    title = raw.get("title", key)
    repo_id = raw.get("repo_id")
    revision = raw.get("revision")
    license_name = raw.get("license", "")
    raw_files = raw.get("files")
    if (
        not isinstance(title, str)
        or not isinstance(repo_id, str)
        or not repo_id.strip()
        or not isinstance(revision, str)
        or len(revision) != 40
        or any(character not in "0123456789abcdef" for character in revision)
        or not isinstance(license_name, str)
        or not isinstance(raw_files, list)
        or not raw_files
    ):
        raise ModelCatalogError()
    files: list[ModelFile] = []
    for raw_file in raw_files:
        if not isinstance(raw_file, dict):
            raise ModelCatalogError()
        path = _validate_relative_path(raw_file.get("path"))
        size = raw_file.get("size")
        sha256 = raw_file.get("sha256")
        if (
            not isinstance(size, int)
            or isinstance(size, bool)
            or size <= 0
            or not isinstance(sha256, str)
            or len(sha256) != 64
            or any(character not in "0123456789abcdef" for character in sha256)
        ):
            raise ModelCatalogError()
        files.append(ModelFile(path=path, size_bytes=size, sha256=sha256))
    return ModelSpec(
        key=key,
        title=title,
        repo_id=repo_id,
        revision=revision,
        license=license_name,
        files=tuple(files),
    )


def parse_model_catalog(data: Mapping[str, Any]) -> ModelCatalog:
    """Проверяет и преобразует данные models.toml в каталог моделей."""
    schema_version = data.get("schema_version")
    if schema_version != CATALOG_SCHEMA_VERSION:
        raise ModelCatalogError()
    raw_models = data.get("models")
    if not isinstance(raw_models, dict) or not raw_models:
        raise ModelCatalogError()
    models: dict[str, ModelSpec] = {}
    for key, raw_spec in raw_models.items():
        if not isinstance(key, str) or not key.strip():
            raise ModelCatalogError()
        models[key] = _parse_model(key, raw_spec)
    return ModelCatalog(schema_version=CATALOG_SCHEMA_VERSION, models=models)


def load_model_catalog(path: Path) -> ModelCatalog:
    """Читает закреплённый каталог моделей из TOML-файла."""
    try:
        raw = extended_length_path(path).read_bytes()
    except OSError as exc:
        raise ModelCatalogError() from exc
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ModelCatalogError() from exc
    return parse_model_catalog(data)


def locate_models_catalog() -> Path:
    """Находит models.toml в дереве исходников или рядом с упакованным приложением."""
    env_path = os.environ.get(CATALOG_ENV)
    candidates: list[Path] = []
    if env_path:
        return Path(env_path).expanduser()
    module_path = Path(__file__).resolve()
    if len(module_path.parents) >= 4:
        candidates.append(module_path.parents[3] / "models.toml")
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if isinstance(bundle_dir, str):
        candidates.append(Path(bundle_dir) / "models.toml")
    candidates.append(Path(sys.executable).resolve().parent / "models.toml")
    candidates.append(Path.cwd() / "models.toml")
    for candidate in candidates:
        if extended_length_path(candidate).is_file():
            return candidate
    raise ModelCatalogError()


def resolve_models_directory(default_directory: Path, settings: AppSettings) -> Path:
    """Выбирает каталог моделей из настроек или значение по умолчанию."""
    if settings.models_directory:
        return Path(settings.models_directory).expanduser()
    return Path(default_directory)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with extended_length_path(path).open("rb") as handle:
        while True:
            chunk = handle.read(DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class ModelStore:
    """Проверяет локальные модели и докачивает недостающие файлы."""

    def __init__(
        self,
        catalog: ModelCatalog,
        root: Path,
        *,
        downloader: FileDownloader | None = None,
    ) -> None:
        self._catalog = catalog
        self._root = Path(root)
        self._downloader: FileDownloader = (
            downloader if downloader is not None else HttpsDownloader()
        )

    @property
    def catalog(self) -> ModelCatalog:
        """Каталог закреплённых моделей."""
        return self._catalog

    @property
    def root(self) -> Path:
        """Текущий каталог хранения моделей."""
        return self._root

    def set_root(self, root: Path) -> None:
        """Меняет каталог моделей без пересоздания каталога."""
        self._root = Path(root)

    def file_path(self, model_key: str, relative_path: str) -> Path:
        """Возвращает путь к файлу модели с защитой от выхода из каталога."""
        self._catalog.spec(model_key)
        normalized = _validate_relative_path(relative_path)
        return self._root / model_key / Path(*normalized.split("/"))

    def model_directory(self, model_key: str) -> Path:
        """Возвращает локальный каталог файлов модели из каталога моделей."""
        self._catalog.spec(model_key)
        return self._root / model_key

    def verify_file(
        self,
        model_key: str,
        file_spec: ModelFile,
        *,
        check_hashes: bool = True,
    ) -> FileVerification:
        """Проверяет наличие, размер и SHA-256 одного файла."""
        path = extended_length_path(self.file_path(model_key, file_spec.path))
        if not path.is_file():
            return FileVerification(file_spec.path, False, ("missing",))
        try:
            size = path.stat().st_size
        except OSError:
            return FileVerification(file_spec.path, False, ("unreadable",))
        if size != file_spec.size_bytes:
            return FileVerification(file_spec.path, False, ("size_mismatch",))
        if check_hashes:
            try:
                digest = _file_sha256(path)
            except OSError:
                return FileVerification(file_spec.path, False, ("unreadable",))
            if digest != file_spec.sha256:
                return FileVerification(file_spec.path, False, ("hash_mismatch",))
        return FileVerification(file_spec.path, True)

    def verify_model(
        self,
        model_key: str,
        *,
        check_hashes: bool = True,
    ) -> ModelVerification:
        """Проверяет все файлы модели."""
        spec = self._catalog.spec(model_key)
        files = tuple(
            self.verify_file(model_key, item, check_hashes=check_hashes)
            for item in spec.files
        )
        return ModelVerification(model_key=model_key, files=files)

    def verify_all(self, *, check_hashes: bool = True) -> dict[str, ModelVerification]:
        """Проверяет все модели каталога."""
        return {
            key: self.verify_model(key, check_hashes=check_hashes)
            for key in self._catalog.model_keys
        }

    def is_ready(
        self,
        keys: Sequence[str] | None = None,
        *,
        check_hashes: bool = True,
    ) -> bool:
        """Готовы ли выбранные или все модели."""
        selected = self._selected_keys(keys)
        return all(
            self.verify_model(key, check_hashes=check_hashes).healthy
            for key in selected
        )

    def ensure_ready(
        self,
        keys: Sequence[str] | None = None,
        *,
        on_progress: Callable[[ModelDownloadProgress], None] | None = None,
        cancel_requested: Callable[[], bool] | None = None,
    ) -> ModelDownloadOutcome:
        """Проверяет модели и загружает отсутствующие или повреждённые файлы.

        Если все локальные файлы целы, сетевой загрузчик не вызывается.
        """
        selected = self._selected_keys(keys)
        pending: list[tuple[str, ModelFile]] = []
        for key in selected:
            spec = self._catalog.spec(key)
            for item in spec.files:
                verification = self.verify_file(key, item)
                if not verification.healthy:
                    pending.append((key, item))

        if not pending:
            total = sum(
                item.size_bytes
                for model_key in selected
                for item in self._catalog.spec(model_key).files
            )
            self._notify_progress(
                on_progress,
                ModelDownloadProgress(
                    total_bytes=total,
                    downloaded_bytes=total,
                    files_total=0,
                    files_done=0,
                ),
            )
            return ModelDownloadOutcome(already_ready=True)

        total_bytes = sum(item.size_bytes for _key, item in pending)
        files_total = len(pending)
        downloaded_bytes = 0
        downloaded_files: list[str] = []
        try:
            extended_length_path(self._root).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ModelDownloadError("write_error", WRITE_ERROR_MESSAGE) from exc

        for file_index, (model_key, file_spec) in enumerate(pending):
            if cancel_requested is not None and cancel_requested():
                raise ModelDownloadCancelled()
            target = self.file_path(model_key, file_spec.path)
            fs_target = extended_length_path(target)
            temp = target.with_name(f".{target.name}.part")
            fs_temp = extended_length_path(temp)
            try:
                fs_target.parent.mkdir(parents=True, exist_ok=True)
                if fs_temp.exists():
                    fs_temp.unlink()
            except OSError as exc:
                raise ModelDownloadError("write_error", WRITE_ERROR_MESSAGE) from exc
            url = self._catalog.file_url(model_key, file_spec.path)
            display_name = f"{model_key}/{file_spec.path}"
            base_downloaded = downloaded_bytes

            def report(
                written: int,
                _content_length: int | None,
                *,
                base: int = base_downloaded,
                current: str = display_name,
                file_size: int = file_spec.size_bytes,
                done_now: int = file_index,
            ) -> None:
                bounded = max(0, min(written, file_size))
                self._notify_progress(
                    on_progress,
                    ModelDownloadProgress(
                        total_bytes=total_bytes,
                        downloaded_bytes=base + bounded,
                        files_total=files_total,
                        files_done=done_now,
                        current_file=current,
                    ),
                )

            report(0, None)
            try:
                try:
                    self._downloader.download(
                        url,
                        temp,
                        on_progress=report,
                        cancel_requested=cancel_requested,
                    )
                except (ModelDownloadError, ModelDownloadCancelled):
                    raise
                except OSError as exc:
                    raise ModelDownloadError("write_error", WRITE_ERROR_MESSAGE) from exc
                except Exception as exc:  # noqa: BLE001 - ошибка загрузчика не должна утекать в UI
                    logger.warning(
                        "Model downloader failed: code=download_error error_type=%s",
                        type(exc).__name__,
                    )
                    raise ModelDownloadError("download_error", DOWNLOAD_ERROR_MESSAGE) from exc
                if cancel_requested is not None and cancel_requested():
                    raise ModelDownloadCancelled()
                if not fs_temp.is_file():
                    raise ModelDownloadError("download_error", DOWNLOAD_ERROR_MESSAGE)
                try:
                    size = fs_temp.stat().st_size
                    digest = _file_sha256(temp) if size == file_spec.size_bytes else ""
                except OSError as exc:
                    raise ModelDownloadError("write_error", WRITE_ERROR_MESSAGE) from exc
                if size != file_spec.size_bytes or digest != file_spec.sha256:
                    raise ModelDownloadError("integrity_error", INTEGRITY_ERROR_MESSAGE)
                try:
                    os.replace(fs_temp, fs_target)
                except OSError as exc:
                    raise ModelDownloadError("write_error", WRITE_ERROR_MESSAGE) from exc
            except Exception:
                try:
                    if fs_temp.exists():
                        fs_temp.unlink()
                except OSError:
                    logger.warning("Model temp cleanup failed: code=cleanup_error")
                raise

            downloaded_bytes += file_spec.size_bytes
            downloaded_files.append(display_name)
            self._notify_progress(
                on_progress,
                ModelDownloadProgress(
                    total_bytes=total_bytes,
                    downloaded_bytes=downloaded_bytes,
                    files_total=files_total,
                    files_done=file_index + 1,
                    current_file="",
                ),
            )

        return ModelDownloadOutcome(
            downloaded_files=tuple(downloaded_files),
            already_ready=False,
        )

    def _selected_keys(self, keys: Sequence[str] | None) -> tuple[str, ...]:
        if keys is None:
            return self._catalog.model_keys
        selected: list[str] = []
        for key in keys:
            self._catalog.spec(key)
            if key not in selected:
                selected.append(key)
        return tuple(selected)

    @staticmethod
    def _notify_progress(
        callback: Callable[[ModelDownloadProgress], None] | None,
        progress: ModelDownloadProgress,
    ) -> None:
        if callback is not None:
            callback(progress)
