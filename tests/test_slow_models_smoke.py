"""Медленный smoke-тест реальных закреплённых моделей.

Запускается только явно: ``pytest -m slow tests/test_slow_models_smoke.py``.
Требует установленный ML-стек, скачанные модели и разрешённый тестовый скан.
Без окружения или моделей тест пропускается и не входит в обычный ``pytest``.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from genealogy_htr.domain import Page, PageStatus
from genealogy_htr.infrastructure.model_store import (
    ModelStore,
    load_model_catalog,
    locate_models_catalog,
)
from genealogy_htr.infrastructure.recognition_factory import (
    build_default_recognition_service,
)

SCAN_ENV = "GENEALOGY_HTR_SLOW_TEST_IMAGE"
MODELS_DIR_ENV = "GENEALOGY_HTR_SLOW_MODELS_DIR"


def _ml_dependencies_available() -> bool:
    required = ("torch", "transformers", "kraken", "safetensors", "tokenizers")
    return all(importlib.util.find_spec(name) is not None for name in required)


@pytest.mark.slow
def test_real_models_find_lines_and_recognize_nonempty_text() -> None:
    if not _ml_dependencies_available():
        pytest.skip("ML-стек (torch/transformers/kraken) не установлен")

    image_value = os.environ.get(SCAN_ENV)
    if not image_value:
        pytest.skip(f"Не задан путь к разрешённому тестовому скану в {SCAN_ENV}")
    image_path = Path(image_value).expanduser()
    if not image_path.is_file():
        pytest.skip(f"Тестовый скан не найден: {image_path}")

    models_value = os.environ.get(MODELS_DIR_ENV)
    models_dir = Path(models_value).expanduser() if models_value else None
    if models_dir is None:
        pytest.skip(f"Не задан каталог закреплённых моделей в {MODELS_DIR_ENV}")

    catalog = load_model_catalog(locate_models_catalog())
    store = ModelStore(catalog, models_dir)
    if not store.is_ready(check_hashes=False):
        pytest.skip("Закреплённые модели отсутствуют или неполны")

    service = build_default_recognition_service(store)
    page = Page(number=1, image_path=image_path)

    result = service.recognize_pages([page])

    assert result.succeeded == 1, "Страница должна быть обработана без ошибки"
    assert page.status is PageStatus.DONE
    assert page.lines, "Модель сегментации должна найти хотя бы одну строку"
    assert page.machine_text.strip(), "Распознавание должно вернуть непустой текст"
