"""Тесты контроллера автосохранения с внедряемыми часами."""

from __future__ import annotations

from genealogy_htr.application.save_project import (
    DEFAULT_AUTOSAVE_DEBOUNCE_MS,
    DEFAULT_AUTOSAVE_MAX_DELAY_MS,
    AutosaveController,
)


def test_default_autosave_limits_fit_two_seconds() -> None:
    assert DEFAULT_AUTOSAVE_DEBOUNCE_MS <= DEFAULT_AUTOSAVE_MAX_DELAY_MS <= 2000


def test_autosave_debounce_is_bounded_by_max_delay() -> None:
    now = [0.0]
    saves: list[int] = []
    controller = AutosaveController(
        lambda: saves.append(1),
        debounce_ms=500,
        max_delay_ms=2000,
        clock=lambda: now[0],
    )

    assert controller.mark_dirty() == 500
    assert controller.dirty is True
    now[0] = 0.4
    assert controller.mark_dirty() == 500
    now[0] = 1.8
    assert controller.mark_dirty() == 200
    now[0] = 2.1
    assert controller.mark_dirty() == 0
    assert controller.next_delay_ms == 0

    assert controller.flush() is True
    assert saves == [1]
    assert controller.dirty is False
    assert controller.flush() is False
    assert saves == [1]

    now[0] = 5.0
    assert controller.mark_dirty() == 500
    assert controller.flush() is True
    assert saves == [1, 1]


def test_autosave_negative_delays_are_rejected() -> None:
    try:
        AutosaveController(lambda: None, debounce_ms=-1)
    except ValueError:
        pass
    else:
        raise AssertionError("Отрицательная задержка должна отклоняться")
