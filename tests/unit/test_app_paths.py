"""Тесты постоянных каталогов приложения."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from genealogy_htr.infrastructure.app_paths import (
    DATA_DIR_ENV,
    AppDataPaths,
    resolve_data_root,
)


def test_override_has_highest_priority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / "env-data"
    override_path = tmp_path / "override-data"
    monkeypatch.setenv(DATA_DIR_ENV, str(env_path))

    assert resolve_data_root(override_path) == override_path.resolve()
    assert resolve_data_root() == env_path.resolve()


def test_environment_variable_overrides_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_path = tmp_path / "custom data"
    monkeypatch.setenv(DATA_DIR_ENV, str(env_path))

    assert resolve_data_root() == env_path.resolve()


def test_posix_fallback_location(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")

    assert resolve_data_root() == Path.home() / ".local" / "share" / "GenealogyHTR"


def test_windows_uses_localappdata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    paths = AppDataPaths.resolve()

    assert paths.root == tmp_path / "GenealogyHTR"
    assert paths.projects_dir == tmp_path / "GenealogyHTR" / "projects"
    assert paths.current_project_path == (
        tmp_path / "GenealogyHTR" / "projects" / "current.ghtr"
    )
    assert paths.models_dir == tmp_path / "GenealogyHTR" / "models"
    assert paths.logs_dir == tmp_path / "GenealogyHTR" / "logs"
    assert paths.settings_path == tmp_path / "GenealogyHTR" / "settings.json"


def test_ensure_directories_creates_expected_tree(tmp_path: Path) -> None:
    paths = AppDataPaths.resolve(tmp_path / "data")

    paths.ensure_directories()

    assert paths.projects_dir.is_dir()
    assert paths.working_images_dir.is_dir()
    assert paths.models_dir.is_dir()
    assert paths.logs_dir.is_dir()
