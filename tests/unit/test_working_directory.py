"""Тесты временного рабочего каталога сеанса."""

from __future__ import annotations

from genealogy_htr.infrastructure.working_directory import SessionWorkingDirectory


def test_created_working_directory_exists_during_session() -> None:
    workspace = SessionWorkingDirectory.create()
    try:
        assert workspace.path.exists()
        assert workspace.path.is_dir()
        (workspace.path / "page.png").write_bytes(b"data")
    finally:
        workspace.cleanup()

    assert not workspace.path.exists()


def test_cleanup_is_idempotent() -> None:
    workspace = SessionWorkingDirectory.create()

    workspace.cleanup()
    workspace.cleanup()

    assert not workspace.path.exists()


def test_context_manager_removes_working_directory() -> None:
    with SessionWorkingDirectory.create() as workspace:
        path = workspace.path
        assert path.exists()
        (path / "nested").mkdir()
        (path / "nested" / "page.png").write_bytes(b"data")

    assert not path.exists()
