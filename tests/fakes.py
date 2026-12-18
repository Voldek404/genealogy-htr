"""Подставные адаптеры распознавания для тестов без ML-моделей и сети."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from genealogy_htr.recognition.preprocessing import ImagePreprocessingError
from genealogy_htr.recognition.segmenter import LineRegion


@dataclass(frozen=True, slots=True)
class FakePreparedImage:
    """Непрозрачный результат подготовки страницы подставным препроцессором."""

    path: Path
    rotation: int


@dataclass(frozen=True, slots=True)
class FakeLineCrop:
    """Результат обрезки строки подставным препроцессором."""

    image: Any
    region: LineRegion
    padding: int


class FakeImagePreprocessor:
    """Записывает вызовы подготовки и обрезки, не работая с изображениями."""

    def __init__(self, images: dict[Path, Any] | None = None) -> None:
        self.prepare_calls: list[tuple[Path, int]] = []
        self.crop_calls: list[tuple[Any, LineRegion, int]] = []
        self._images = {Path(key): value for key, value in (images or {}).items()}
        self.fail_prepare_for: set[Path] = set()
        self.fail_crop_for: set[tuple[int, int]] = set()

    def prepare_page(self, image_path: Path, rotation: int) -> Any:
        path = Path(image_path)
        self.prepare_calls.append((path, rotation))
        if path in self.fail_prepare_for:
            raise ImagePreprocessingError(
                "image_unavailable",
                "Не удалось открыть изображение страницы.",
            )
        if path in self._images:
            return self._images[path]
        return FakePreparedImage(path=path, rotation=rotation)

    def crop_line(self, image: Any, region: LineRegion, padding: int) -> Any:
        self.crop_calls.append((image, region, padding))
        if (region.x, region.y) in self.fail_crop_for:
            raise ImagePreprocessingError(
                "empty_crop",
                "Не удалось выделить область строки.",
            )
        return FakeLineCrop(image=image, region=region, padding=padding)


class FakePageSegmenter:
    """Возвращает заданные строки или равномерные области по размеру кадра."""

    def __init__(
        self,
        regions: Sequence[LineRegion] | None = None,
        *,
        regions_factory: Callable[[Any], Sequence[LineRegion]] | None = None,
        fail_for: Callable[[Any], bool] | None = None,
    ) -> None:
        self._regions = list(regions) if regions is not None else None
        self._regions_factory = regions_factory
        self._fail_for = fail_for
        self.calls: list[Any] = []

    def find_lines(self, image: Any) -> list[LineRegion]:
        self.calls.append(image)
        if self._fail_for is not None and self._fail_for(image):
            raise RuntimeError("segmenter_failed: secret")
        if self._regions_factory is not None:
            return list(self._regions_factory(image))
        if self._regions is not None:
            return list(self._regions)

        size = getattr(image, "size", None)
        if (
            isinstance(size, tuple)
            and len(size) == 2
            and int(size[0]) > 0
            and int(size[1]) > 0
        ):
            width, height = int(size[0]), int(size[1])
            line_height = max(1, height // 4)
            first_top = max(0, min(2, height - 1))
            second_top = max(0, min(height // 2, height - 1))
            return [
                LineRegion(
                    x=0,
                    y=first_top,
                    width=width,
                    height=max(1, min(line_height, height - first_top)),
                ),
                LineRegion(
                    x=0,
                    y=second_top,
                    width=width,
                    height=max(1, min(line_height, height - second_top)),
                ),
            ]
        return [
            LineRegion(x=10, y=10, width=100, height=30),
            LineRegion(x=10, y=60, width=100, height=30),
        ]


class FakeTextRecognizer:
    """Возвращает кириллический текст и умеет падать на выбранных строках."""

    def __init__(
        self,
        *,
        text_factory: Callable[[int, Any], str] | None = None,
        fail_line_indices: set[int] | None = None,
    ) -> None:
        self._text_factory = text_factory
        self._fail_line_indices = set(fail_line_indices or set())
        self._line_indices: dict[int, int] = {}
        self._line_counter = 0
        self.calls: list[list[Any]] = []
        self.batch_sizes: list[int] = []

    def _index_for(self, image: Any) -> int:
        key = id(image)
        if key not in self._line_indices:
            self._line_counter += 1
            self._line_indices[key] = self._line_counter
        return self._line_indices[key]

    def recognize(self, line_images: list[Any]) -> list[str]:
        self.calls.append(list(line_images))
        self.batch_sizes.append(len(line_images))
        indices = [self._index_for(image) for image in line_images]
        if any(index in self._fail_line_indices for index in indices):
            raise RuntimeError("recognition_failed: secret")
        texts: list[str] = []
        for index, image in zip(indices, line_images, strict=True):
            if self._text_factory is not None:
                texts.append(self._text_factory(index, image))
            else:
                texts.append(f"Строка {index}")
        return texts
