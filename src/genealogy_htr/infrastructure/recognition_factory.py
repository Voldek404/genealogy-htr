"""Сборка рабочего сервиса распознавания из закреплённых локальных моделей."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from genealogy_htr.application.device import select_recognition_device
from genealogy_htr.application.recognize_pages import (
    RecognitionConfig,
    RecognitionModels,
    RecognitionService,
)
from genealogy_htr.infrastructure.device_probe import lazy_torch_cuda_available
from genealogy_htr.infrastructure.image_preprocessing import PillowImagePreprocessor
from genealogy_htr.infrastructure.model_store import ModelStore, ModelStoreError
from genealogy_htr.recognition.cyrillic_htr import CyrillicHtrRecognizer
from genealogy_htr.recognition.kraken_segmenter import KrakenBllaSegmenter
from genealogy_htr.recognition.preprocessing import ImagePreprocessor

SEGMENTER_MODEL_KEY = "segmenter"
RECOGNIZER_MODEL_KEY = "recognizer"
SEGMENTER_MODEL_FILE = "blla.mlmodel"


class ModelsNotReadyError(RuntimeError):
    """Локальные файлы закреплённых моделей отсутствуют или неполны."""

    def __init__(self, message: str = "Локальные модели распознавания не готовы.") -> None:
        super().__init__(message)


def default_device_kind() -> str:
    """Определяет устройство распознавания (CPU или CUDA) при загрузке модели."""
    return select_recognition_device(lazy_torch_cuda_available).kind


def build_default_recognition_service(
    store: ModelStore,
    *,
    config: RecognitionConfig | None = None,
    device_kind_provider: Callable[[], str] | None = None,
    preprocessor: ImagePreprocessor | None = None,
    segmenter_factory: Callable[..., Any] = KrakenBllaSegmenter,
    recognizer_factory: Callable[..., Any] = CyrillicHtrRecognizer,
) -> RecognitionService:
    """Создаёт ``RecognitionService`` с реальными адаптерами Kraken и Transformers.

    Модели и адаптеры создаются один раз за сеанс внутри ``model_factory``;
    файлы моделей проверяются на месте перед созданием адаптеров, поэтому при
    отсутствии моделей все страницы получают контролируемую ошибку без
    сетевых запросов.
    """
    device_provider = device_kind_provider or default_device_kind
    image_preprocessor: ImagePreprocessor = (
        preprocessor if preprocessor is not None else PillowImagePreprocessor()
    )

    def model_factory() -> RecognitionModels:
        try:
            ready = store.is_ready(
                keys=(SEGMENTER_MODEL_KEY, RECOGNIZER_MODEL_KEY),
                check_hashes=False,
            )
        except ModelStoreError as exc:
            raise ModelsNotReadyError() from exc
        if not ready:
            raise ModelsNotReadyError()
        device_kind = device_provider()
        segmenter_path: Path = store.file_path(
            SEGMENTER_MODEL_KEY,
            SEGMENTER_MODEL_FILE,
        )
        recognizer_dir: Path = store.model_directory(RECOGNIZER_MODEL_KEY)
        return RecognitionModels(
            segmenter=segmenter_factory(segmenter_path, device=device_kind),
            recognizer=recognizer_factory(recognizer_dir, device=device_kind),
        )

    return RecognitionService(
        model_factory=model_factory,
        preprocessor=image_preprocessor,
        config=config,
    )
