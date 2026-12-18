"""Атомарная запись UTF-8 текстовых файлов."""

from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path

from genealogy_htr.platform_paths import extended_length_path


class AtomicTextWriter:
    """Пишет текст во временный файл рядом с целевым и заменяет его атомарно."""

    def write_text(self, path: Path, text: str) -> None:
        """Сохраняет UTF-8 текст, не оставляя временных файлов после успеха."""
        target = extended_length_path(Path(path))
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{Path(path).name}.",
            suffix=".tmp",
            dir=target.parent,
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, target)
        except BaseException:
            with contextlib.suppress(OSError):
                extended_length_path(temporary_path).unlink(missing_ok=True)
            raise
