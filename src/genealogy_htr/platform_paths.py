"""Кроссплатформенные помощники для путей файловой системы.

Windows ограничивает длину пути значением MAX_PATH (260 символов), если
процесс не использует расширенный префикс ``\\\\?\\``. Логические пути,
которые сохраняются в проекте и показываются пользователю, остаются
обычными; расширенный префикс добавляется только на границе файловых
операций для абсолютных путей Windows длиннее безопасного порога.
"""

from __future__ import annotations

import ntpath
import os
import sys
from pathlib import Path

WINDOWS_LONG_PATH_THRESHOLD = 248
WINDOWS_EXTENDED_PREFIX = "\\\\?\\"
WINDOWS_UNC_EXTENDED_PREFIX = "\\\\?\\UNC\\"


def extended_length_path(
    path: str | os.PathLike[str],
    *,
    platform: str = sys.platform,
) -> Path:
    """Возвращает путь, пригодный для файловой операции на текущей платформе.

    На не-Windows платформах и для коротких путей возвращается исходный путь.
    На Windows для абсолютного пути длиннее порога добавляется префикс
    ``\\\\?\\`` (или ``\\\\?\\UNC\\`` для сетевого пути), чтобы операции не
    упирались в ограничение MAX_PATH.
    """
    raw = os.fspath(path)
    if platform != "win32" or raw.startswith(WINDOWS_EXTENDED_PREFIX):
        return Path(raw)
    absolute = ntpath.abspath(raw)
    if len(absolute) < WINDOWS_LONG_PATH_THRESHOLD:
        return Path(raw)
    if absolute.startswith("\\\\"):
        return Path(WINDOWS_UNC_EXTENDED_PREFIX + absolute[2:])
    return Path(WINDOWS_EXTENDED_PREFIX + absolute)


def strip_extended_length_prefix(path: str | os.PathLike[str]) -> Path:
    """Убирает служебный Windows-префикс ``\\\\?\\`` из пути."""
    raw = os.fspath(path)
    if raw.startswith(WINDOWS_UNC_EXTENDED_PREFIX):
        raw = "\\\\" + raw[len(WINDOWS_UNC_EXTENDED_PREFIX) :]
    elif raw.startswith(WINDOWS_EXTENDED_PREFIX):
        raw = raw[len(WINDOWS_EXTENDED_PREFIX) :]
    return Path(raw)
