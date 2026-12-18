"""Тесты постоянных настроек приложения."""

from __future__ import annotations

import json
from pathlib import Path

from genealogy_htr.infrastructure.app_settings import (
    AppSettings,
    InMemorySettingsStore,
    JsonSettingsStore,
)


def test_json_settings_roundtrip_and_defaults(tmp_path: Path) -> None:
    path = tmp_path / "data" / "settings.json"
    store = JsonSettingsStore(path)

    assert store.load() == AppSettings(normalization_warning_shown=False)

    store.save(AppSettings(normalization_warning_shown=True))
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "normalization_warning_shown": True
    }
    assert store.load().normalization_warning_shown is True


def test_corrupted_json_settings_fall_back_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{broken", encoding="utf-8")
    store = JsonSettingsStore(path)

    assert store.load() == AppSettings(normalization_warning_shown=False)


def test_in_memory_settings_store_roundtrip() -> None:
    store = InMemorySettingsStore()
    assert store.load().normalization_warning_shown is False
    store.save(AppSettings(normalization_warning_shown=True))
    assert store.load().normalization_warning_shown is True
