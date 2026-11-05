"""Тесты точки запуска приложения."""

from __future__ import annotations

import importlib


def test_main_module_is_importable() -> None:
    module = importlib.import_module("genealogy_htr.__main__")

    assert callable(module.main)
