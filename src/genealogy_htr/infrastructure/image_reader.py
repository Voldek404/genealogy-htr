"""Чтение обычных изображений и многостраничных TIFF через Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, UnidentifiedImageError

from genealogy_htr.application.import_result import ImportErrorCode, ReaderError
from genealogy_htr.platform_paths import extended_length_path


def _normalize_frame(frame: Image.Image) -> Image.Image:
    """Копирует кадр в режим, пригодный для сохранения в PNG."""
    if frame.mode in {"RGB", "RGBA", "L", "LA"}:
        return frame.copy()
    if frame.mode == "P" and "transparency" in frame.info:
        return frame.convert("RGBA")
    return frame.convert("RGB")


class ImageReader:
    """Извлекает страницы из JPG, JPEG, PNG, TIFF и TIF."""

    def read_pages(self, source_path: Path, output_dir: Path, file_token: str) -> list[Path]:
        try:
            with Image.open(extended_length_path(source_path)) as image:
                frame_count = int(getattr(image, "n_frames", 1))
                if frame_count < 1:
                    raise ReaderError(
                        ImportErrorCode.NO_PAGES,
                        "файл не содержит доступных страниц.",
                    )
                frames: list[Image.Image] = []
                for index in range(frame_count):
                    image.seek(index)
                    image.load()
                    frames.append(_normalize_frame(image))
        except ReaderError:
            raise
        except (UnidentifiedImageError, OSError, ValueError, EOFError, SyntaxError) as exc:
            raise ReaderError(
                ImportErrorCode.INVALID_IMAGE,
                "изображение повреждено или не поддерживается.",
            ) from exc

        if not frames:
            raise ReaderError(ImportErrorCode.NO_PAGES, "файл не содержит доступных страниц.")

        page_paths: list[Path] = []
        for page_index, frame in enumerate(frames, start=1):
            target = output_dir / f"{file_token}_page_{page_index:04d}.png"
            try:
                extended_length_path(output_dir).mkdir(parents=True, exist_ok=True)
                frame.save(extended_length_path(target), format="PNG")
            except OSError as exc:
                raise ReaderError(
                    ImportErrorCode.READ_ERROR,
                    "не удалось сохранить рабочее изображение страницы.",
                ) from exc
            page_paths.append(target)
        return page_paths
