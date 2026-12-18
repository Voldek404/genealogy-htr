"""Выбор устройства распознавания без зависимости от ML-библиотек."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

CPU_KIND = "cpu"
CUDA_KIND = "cuda"
CPU_LABEL = "CPU"
CUDA_LABEL = "NVIDIA GPU"


@dataclass(frozen=True, slots=True)
class RecognitionDevice:
    """Выбранное устройство распознавания и его подпись для интерфейса."""

    kind: str
    label: str


def select_recognition_device(
    cuda_available: Callable[[], bool] | None = None,
) -> RecognitionDevice:
    """Возвращает NVIDIA GPU при доступной CUDA, иначе обязательный базовый CPU."""
    if cuda_available is not None:
        try:
            available = bool(cuda_available())
        except Exception:  # noqa: BLE001 - сбой проверки CUDA не является ошибкой
            available = False
        if available:
            return RecognitionDevice(kind=CUDA_KIND, label=CUDA_LABEL)
    return RecognitionDevice(kind=CPU_KIND, label=CPU_LABEL)
