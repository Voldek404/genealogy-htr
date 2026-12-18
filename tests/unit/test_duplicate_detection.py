"""Тесты обнаружения повторно добавляемых исходных файлов."""

from __future__ import annotations

from pathlib import Path

from genealogy_htr.application.duplicate_detection import (
    normalize_source_path,
    select_paths_for_import,
)
from genealogy_htr.domain import Document


def _document(source: Path) -> Document:
    return Document(name=source.name, source_path=source)


def test_normalize_source_path_returns_absolute_normalized_path(tmp_path: Path) -> None:
    target = tmp_path / "scans" / "книга 1.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x")

    normalized = normalize_source_path(target.parent / ".." / "scans" / "книга 1.pdf")

    assert normalized == target.resolve()
    assert normalized.is_absolute()


def test_existing_document_duplicate_is_detected_by_normalized_path(tmp_path: Path) -> None:
    target = tmp_path / "scans" / "page.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x")
    existing = [_document(target.resolve())]
    selected = target.parent / "." / "page.png"
    calls: list[Path] = []

    selection = select_paths_for_import(
        [selected],
        existing,
        lambda path: (calls.append(path) or False),
    )

    assert calls == [selected]
    assert selection.accepted == []
    assert selection.declined_duplicates == [selected]
    assert selection.confirmed_duplicates == []


def test_confirmed_duplicate_is_accepted(tmp_path: Path) -> None:
    target = tmp_path / "page.png"
    target.write_bytes(b"x")
    existing = [_document(target.resolve())]

    selection = select_paths_for_import([target], existing, lambda path: True)

    assert selection.accepted == [target]
    assert selection.confirmed_duplicates == [target]
    assert selection.declined_duplicates == []


def test_same_name_in_different_directories_is_not_duplicate(tmp_path: Path) -> None:
    first = tmp_path / "a" / "page.png"
    second = tmp_path / "b" / "page.png"
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    first.write_bytes(b"x")
    second.write_bytes(b"x")
    calls: list[Path] = []

    selection = select_paths_for_import(
        [second],
        [_document(first.resolve())],
        lambda path: (calls.append(path) or False),
    )

    assert calls == []
    assert selection.accepted == [second]
    assert selection.declined_duplicates == []


def test_duplicate_within_same_selection_requires_confirmation(tmp_path: Path) -> None:
    target = tmp_path / "page.png"
    target.write_bytes(b"x")
    calls: list[Path] = []

    selection = select_paths_for_import(
        [target, target],
        [],
        lambda path: (calls.append(path) or False),
    )

    assert calls == [target]
    assert selection.accepted == [target]
    assert selection.declined_duplicates == [target]


def test_decisions_for_duplicates_are_independent(tmp_path: Path) -> None:
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    third = tmp_path / "third.png"
    for path in (first, second, third):
        path.write_bytes(b"x")
    existing = [_document(first.resolve()), _document(second.resolve())]

    selection = select_paths_for_import(
        [first, third, second],
        existing,
        lambda path: path == first,
    )

    assert selection.accepted == [first, third]
    assert selection.confirmed_duplicates == [first]
    assert selection.declined_duplicates == [second]


def test_selection_preserves_input_order(tmp_path: Path) -> None:
    paths = [tmp_path / f"{name}.png" for name in ("b", "a", "c")]

    selection = select_paths_for_import(paths, [], lambda path: False)

    assert selection.accepted == paths
