"""Тесты прикладного состояния проекта."""

from __future__ import annotations

from genealogy_htr.application.project_session import ProjectSession
from genealogy_htr.domain import Document, Page, PageStatus


def test_session_selects_first_page_only_when_nothing_selected() -> None:
    session = ProjectSession()
    first_document = Document(name="первый.pdf", pages=[Page(number=1), Page(number=2)])
    second_document = Document(name="второй.pdf", pages=[Page(number=1)])

    selected = session.select_first_page(first_document)
    assert selected is first_document.pages[0]
    assert session.selected_page is first_document.pages[0]

    session.select_first_page(second_document)
    assert session.selected_page is first_document.pages[0]


def test_session_update_page_text_marks_page_as_user_corrected() -> None:
    page = Page(number=1, machine_text="Старый текст")
    session = ProjectSession()

    changed = session.update_page_text(page, "Новый текст")

    assert changed is True
    assert page.corrected_text == "Новый текст"
    assert page.display_text == "Новый текст"
    assert page.status is PageStatus.USER_CORRECTED


def test_session_rotation_normalizes_and_resets() -> None:
    page = Page(number=1)
    session = ProjectSession()

    assert session.rotate_page(page, 90) == 90
    assert page.rotation == 90
    assert session.rotate_page(page, 90) == 180
    assert session.rotate_page(page, -90) == 90
    assert session.rotate_page(page, -180) == 270
    assert session.set_page_rotation(page, 450) == 90
    assert session.reset_page_rotation(page) == 0
    assert page.rotation == 0


def test_page_display_text_prefers_corrected_even_if_empty() -> None:
    page = Page(number=1, machine_text="Машинный", corrected_text="")
    assert page.display_text == ""
    page.corrected_text = None
    assert page.display_text == "Машинный"


def test_session_reports_pages_and_emptiness() -> None:
    session = ProjectSession()
    assert session.has_pages() is False
    assert session.pages == []

    document = Document(name="doc.pdf", pages=[Page(number=1), Page(number=2)])
    session.add_document(document)

    assert session.has_pages() is True
    assert session.pages == document.pages
