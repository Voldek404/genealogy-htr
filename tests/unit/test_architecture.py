"""Архитектурные проверки зависимостей слоёв."""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "genealogy_htr"


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            roots.add(node.module.split(".")[0])
    return roots


def test_domain_layer_has_no_ui_imaging_or_ml_dependencies() -> None:
    forbidden = {"PySide6", "PIL", "pymupdf", "fitz", "torch", "transformers", "kraken"}
    domain_files = sorted((SRC_ROOT / "domain").glob("*.py"))

    assert domain_files
    for path in domain_files:
        assert _imported_roots(path).isdisjoint(forbidden), path


def test_application_layer_has_no_ui_or_imaging_dependencies() -> None:
    forbidden = {"PySide6", "PIL", "pymupdf", "fitz"}
    application_files = sorted((SRC_ROOT / "application").glob("*.py"))

    assert application_files
    for path in application_files:
        assert _imported_roots(path).isdisjoint(forbidden), path


def test_duplicate_detection_has_no_qt_dependency() -> None:
    path = SRC_ROOT / "application" / "duplicate_detection.py"

    assert "PySide6" not in _imported_roots(path)


def test_main_window_does_not_decode_or_render_documents() -> None:
    path = SRC_ROOT / "ui" / "main_window.py"
    roots = _imported_roots(path)

    assert roots.isdisjoint({"PIL", "pymupdf", "fitz"})
    source = path.read_text(encoding="utf-8")
    for marker in ("Image.open", "get_pixmap", "pymupdf.open", "tobytes("):
        assert marker not in source
