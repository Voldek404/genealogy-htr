"""Тесты создания доменных объектов."""

from __future__ import annotations

from pathlib import Path

from genealogy_htr.domain import Document, DocumentProject, Page, PageStatus, TextLine


def test_text_line_holds_geometry_and_text() -> None:
    line = TextLine(x=10, y=20, width=100, height=30, text="Иванъ")

    assert line.x == 10
    assert line.y == 20
    assert line.width == 100
    assert line.height == 30
    assert line.text == "Иванъ"


def test_text_line_has_empty_text_by_default() -> None:
    line = TextLine(x=0, y=0, width=10, height=10)

    assert line.text == ""


def test_page_collects_lines_in_order() -> None:
    page = Page(number=1)
    first = TextLine(x=0, y=0, width=10, height=10)
    second = TextLine(x=0, y=20, width=10, height=10)

    page.add_line(first)
    page.add_line(second)

    assert page.number == 1
    assert page.lines == [first, second]


def test_page_defaults_to_pending_status_without_image() -> None:
    page = Page(number=1)

    assert page.status is PageStatus.PENDING
    assert page.status == "Ожидает"
    assert page.image_path is None


def test_page_holds_working_image_path() -> None:
    working_image = Path("/tmp/work/page_0001.png")
    page = Page(number=1, image_path=working_image)

    assert page.image_path == working_image


def test_document_collects_pages_in_order() -> None:
    document = Document(name="метрическая книга")
    first_page = Page(number=1)
    second_page = Page(number=2)

    document.add_page(first_page)
    document.add_page(second_page)

    assert document.name == "метрическая книга"
    assert document.pages == [first_page, second_page]
    assert document.source_path is None


def test_document_stores_source_path() -> None:
    source = Path("/tmp/метрическая книга.pdf")
    document = Document(name="метрическая книга.pdf", source_path=source)

    assert document.source_path == source


def test_project_collects_documents_in_order() -> None:
    project = DocumentProject(name="Проект")
    first_document = Document(name="первый.pdf")
    second_document = Document(name="второй.jpg")

    project.add_document(first_document)
    project.add_document(second_document)

    assert project.name == "Проект"
    assert project.documents == [first_document, second_document]


def test_new_models_start_with_empty_children() -> None:
    project = DocumentProject(name="Пустой")
    document = Document(name="Пустой документ")
    page = Page(number=1)

    assert project.documents == []
    assert document.pages == []
    assert page.lines == []
