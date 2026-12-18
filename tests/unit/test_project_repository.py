"""Тесты формата .ghtr, атомарной записи и контролируемых ошибок."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from genealogy_htr.application.save_project import (
    ProjectStorageError,
    load_project,
    save_project,
)
from genealogy_htr.domain import (
    Document,
    DocumentProject,
    Page,
    PageStatus,
    TextLine,
)
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.infrastructure.project_repository import JsonProjectRepository


def _sample_project() -> DocumentProject:
    first_document = Document(
        name="метрическая книга.pdf",
        source_path=Path("/архив/метрическая книга.pdf"),
        pages=[
            Page(
                number=1,
                image_path=Path("/data/projects/working/a_page_0001.png"),
                source_path=Path("/архив/метрическая книга.pdf"),
                status=PageStatus.USER_CORRECTED,
                rotation=90,
                machine_text="Машинный текст",
                corrected_text="Исправленный текст",
                lines=[
                    TextLine(
                        x=10,
                        y=20,
                        width=300,
                        height=40,
                        text="Машинный текст",
                    ),
                    TextLine(
                        x=10,
                        y=80,
                        width=300,
                        height=40,
                        text="",
                        error="Не удалось распознать строку.",
                    ),
                ],
            ),
            Page(
                number=2,
                image_path=Path("/data/projects/working/a_page_0002.png"),
                status=PageStatus.ERROR,
                rotation=270,
            ),
        ],
    )
    second_document = Document(
        name="скан 1.jpg",
        source_path=Path("/архив/скан 1.jpg"),
        pages=[
            Page(
                number=1,
                image_path=Path("/data/projects/working/b_page_0001.png"),
                status=PageStatus.DONE,
                machine_text="Готовый текст",
            )
        ],
    )
    project = DocumentProject(
        name="Проект",
        documents=[first_document, second_document],
        model_versions={"segmenter": "rev-1", "recognizer": "rev-2"},
        settings={"warned_replacement_chars": True},
    )
    return project


def test_project_round_trip_preserves_all_fields(tmp_path: Path) -> None:
    repository = JsonProjectRepository()
    path = tmp_path / "project.ghtr"
    project = _sample_project()

    repository.save(project, path)
    loaded = repository.load(path)

    assert loaded.schema_version == project.schema_version == 1
    assert loaded.app_version == project.app_version
    assert loaded.name == project.name
    assert loaded.model_versions == {"segmenter": "rev-1", "recognizer": "rev-2"}
    assert loaded.settings == {"warned_replacement_chars": True}
    assert [document.name for document in loaded.documents] == [
        "метрическая книга.pdf",
        "скан 1.jpg",
    ]
    first = loaded.documents[0]
    assert first.source_path == Path("/архив/метрическая книга.pdf")
    assert [page.number for page in first.pages] == [1, 2]
    page = first.pages[0]
    assert page.status is PageStatus.USER_CORRECTED
    assert page.rotation == 90
    assert page.machine_text == "Машинный текст"
    assert page.corrected_text == "Исправленный текст"
    assert page.image_path == Path("/data/projects/working/a_page_0001.png")
    assert page.source_path == Path("/архив/метрическая книга.pdf")
    assert len(page.lines) == 2
    assert page.lines[0].x == 10
    assert page.lines[0].y == 20
    assert page.lines[0].width == 300
    assert page.lines[0].height == 40
    assert page.lines[0].text == "Машинный текст"
    assert page.lines[0].error is None
    assert page.lines[1].text == ""
    assert page.lines[1].error == "Не удалось распознать строку."
    assert first.pages[1].rotation == 270
    assert loaded.documents[1].pages[0].machine_text == "Готовый текст"


def test_saved_project_is_plain_versioned_json_without_secrets(tmp_path: Path) -> None:
    repository = JsonProjectRepository()
    path = tmp_path / "project.ghtr"
    project = _sample_project()

    repository.save(project, path)
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)

    assert data["schema_version"] == 1
    assert isinstance(data["app_version"], str)
    assert data["documents"][0]["pages"][0]["status"] == "Исправлено пользователем"
    assert "password" not in raw.lower()
    assert "token" not in raw.lower()
    assert "\n" in raw


def test_atomic_save_keeps_old_file_when_replace_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = JsonProjectRepository()
    path = tmp_path / "project.ghtr"
    old_project = DocumentProject(name="Старый", documents=[Document(name="old.pdf")])
    repository.save(old_project, path)
    old_bytes = path.read_bytes()
    new_project = DocumentProject(name="Новый", documents=[Document(name="new.pdf")])

    def broken_replace(src: object, dst: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(
        "genealogy_htr.infrastructure.project_repository.os.replace",
        broken_replace,
    )

    with pytest.raises(ProjectStorageError) as exc_info:
        repository.save(new_project, path)

    assert exc_info.value.code == "write_error"
    assert path.read_bytes() == old_bytes
    leftovers = [item.name for item in tmp_path.iterdir() if item.name != path.name]
    assert leftovers == []


def test_successful_save_leaves_no_temporary_files(tmp_path: Path) -> None:
    repository = JsonProjectRepository()
    path = tmp_path / "nested" / "project.ghtr"

    repository.save(DocumentProject(name="Проект"), path)

    assert path.exists()
    assert [item.name for item in path.parent.iterdir()] == [path.name]


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        json.dumps({"schema_version": 999, "name": "P", "documents": []}),
        json.dumps({"schema_version": 1, "name": "P", "documents": "bad"}),
        json.dumps(
            {
                "schema_version": 1,
                "name": "P",
                "documents": [
                    {
                        "name": "d.pdf",
                        "pages": [{"number": 1, "status": "Неизвестно"}],
                    }
                ],
            }
        ),
        json.dumps(
            {
                "schema_version": 1,
                "name": "P",
                "documents": [
                    {
                        "name": "d.pdf",
                        "pages": [{"number": 1, "status": "Ожидает", "rotation": 45}],
                    }
                ],
            }
        ),
    ],
)
def test_corrupted_project_raises_controlled_error(tmp_path: Path, content: str) -> None:
    path = tmp_path / "broken.ghtr"
    path.write_text(content, encoding="utf-8")
    repository = JsonProjectRepository()

    with pytest.raises(ProjectStorageError) as exc_info:
        repository.load(path)

    assert exc_info.value.code in {"invalid_project", "unsupported_project_version"}
    assert exc_info.value.message
    assert "Traceback" not in exc_info.value.message


def test_load_project_returns_controlled_result_and_logs_without_content(
    tmp_path: Path,
) -> None:
    log_path = configure_logging(tmp_path / "logs")
    try:
        repository = JsonProjectRepository()
        secret_text = "СЕКРЕТНЫЙ_ТЕКСТ_СТРАНИЦЫ_123"
        project = DocumentProject(
            name="Проект",
            documents=[
                Document(
                    name="secret.pdf",
                    pages=[Page(number=1, machine_text=secret_text)],
                )
            ],
        )
        path = tmp_path / "project.ghtr"
        save_result = save_project(project, repository, path)
        assert save_result.success is True

        broken = tmp_path / "broken.ghtr"
        broken.write_text("{broken " + secret_text, encoding="utf-8")
        load_result = load_project(repository, broken)
        assert load_result.project is None
        assert load_result.error_code == "invalid_project"
        assert load_result.error_message
        assert secret_text not in load_result.error_message

        log_text = log_path.read_text(encoding="utf-8")
        assert secret_text not in log_text
        assert str(broken) in log_text
        assert "code=invalid_project" in log_text
    finally:
        reset_logging()


def test_missing_project_reports_missing_without_error(tmp_path: Path) -> None:
    result = load_project(JsonProjectRepository(), tmp_path / "absent.ghtr")

    assert result.missing is True
    assert result.project is None
    assert result.error_message is None
