"""Тесты Windows-совместимой обработки длинных путей."""

from __future__ import annotations

from pathlib import Path

from genealogy_htr.platform_paths import (
    WINDOWS_LONG_PATH_THRESHOLD,
    extended_length_path,
    strip_extended_length_prefix,
)


def test_non_windows_platform_keeps_path_unchanged() -> None:
    raw = "C:\\" + "очень_длинный_сегмент_" * 40 + "scan.png"

    assert extended_length_path(raw, platform="darwin") == Path(raw)
    assert extended_length_path(raw, platform="linux") == Path(raw)


def test_short_windows_path_keeps_original_relative_or_drive_form() -> None:
    drive_path = "C:\\Users\\Иван\\Метрическая книга 1912.png"
    relative_path = "сканы\\страница 1.png"

    assert str(extended_length_path(drive_path, platform="win32")) == drive_path
    assert str(extended_length_path(relative_path, platform="win32")) == relative_path


def test_long_windows_drive_path_gets_extended_prefix() -> None:
    raw = "C:\\" + "\\".join(["очень_длинный_сегмент_пути"] * 16) + "\\scan.png"
    assert len(raw) > WINDOWS_LONG_PATH_THRESHOLD

    result = extended_length_path(raw, platform="win32")

    assert str(result) == "\\\\?\\" + raw


def test_long_windows_unc_path_gets_unc_prefix() -> None:
    raw = "\\\\server\\share\\" + "\\".join(["длинный_архив"] * 30) + "\\scan.png"
    assert len(raw) > WINDOWS_LONG_PATH_THRESHOLD

    result = extended_length_path(raw, platform="win32")

    assert str(result) == "\\\\?\\UNC\\server\\share\\" + raw[len("\\\\server\\share\\") :]


def test_already_extended_windows_path_is_not_prefixed_twice() -> None:
    prefixed = "\\\\?\\C:\\" + "segment\\" * 60 + "scan.png"

    assert str(extended_length_path(prefixed, platform="win32")) == prefixed


def test_strip_extended_length_prefix_handles_drive_and_unc_paths() -> None:
    assert str(strip_extended_length_prefix("\\\\?\\C:\\dir\\file.txt")) == "C:\\dir\\file.txt"
    assert (
        str(strip_extended_length_prefix("\\\\?\\UNC\\server\\share\\file.txt"))
        == "\\\\server\\share\\file.txt"
    )
    assert str(strip_extended_length_prefix("C:\\dir\\file.txt")) == "C:\\dir\\file.txt"
