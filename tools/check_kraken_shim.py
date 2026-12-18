"""Проверка Windows-совместимого загрузчика Kraken BLLA без coremltools.

Используется в Windows CI: скачивает закреплённый небольшой файл blla.mlmodel
по HTTPS, убеждается, что coremltools не установлен, и загружает модель через
Kraken с совместимым слоем recognition/coreml_compat.py.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

from genealogy_htr.infrastructure.model_store import (
    ModelStore,
    load_model_catalog,
    locate_models_catalog,
)
from genealogy_htr.recognition.coreml_compat import install_coreml_compat
from genealogy_htr.recognition.kraken_segmenter import load_kraken_segmentation_model


def main() -> int:
    if importlib.util.find_spec("coremltools") is not None:
        print("FAIL: coremltools must not be installed on Windows")
        return 1
    try:
        if not install_coreml_compat():
            print("FAIL: CoreML compatibility layer was not installed")
            return 1
        catalog = load_model_catalog(locate_models_catalog())
        with tempfile.TemporaryDirectory(prefix="genealogy-htr-kraken-check-") as temporary:
            store = ModelStore(catalog, Path(temporary))
            store.ensure_ready(keys=("segmenter",))
            model_path = store.file_path("segmenter", "blla.mlmodel")
            model = load_kraken_segmentation_model(model_path)
        if model is None:
            print("FAIL: Kraken returned no segmentation model")
            return 1
        print("OK: blla.mlmodel loaded through CoreML compatibility layer")
        return 0
    except Exception as exc:  # noqa: BLE001 - диагностика сборочной проверки
        print(f"FAIL: Kraken shim check failed: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
