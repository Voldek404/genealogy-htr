"""Ленивая проверка доступности совместимой NVIDIA CUDA через PyTorch."""

from __future__ import annotations

import importlib
from typing import Any


def lazy_torch_cuda_available() -> bool:
    """Проверяет CUDA, импортируя torch только в момент вызова.

    Отсутствие torch или CUDA не является ошибкой: приложение остаётся на CPU.
    """
    try:
        module: Any = importlib.import_module("torch")
    except Exception:  # noqa: BLE001 - отсутствие или поломка torch не ломает запуск
        return False
    try:
        cuda = getattr(module, "cuda", None)
        check = getattr(cuda, "is_available", None)
        if not callable(check):
            return False
        return bool(check())
    except Exception:  # noqa: BLE001 - ошибка проверки CUDA означает откат на CPU
        return False
