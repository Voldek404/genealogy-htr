"""Тесты Pillow-препроцессинга: поворот, обрезка с отступом, неизменность исходника."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from genealogy_htr.application.recognize_pages import (
    RecognitionModels,
    RecognitionService,
)
from genealogy_htr.domain import Page, PageStatus
from genealogy_htr.infrastructure.image_preprocessing import PillowImagePreprocessor
from genealogy_htr.recognition.preprocessing import ImagePreprocessingError
from genealogy_htr.recognition.segmenter import LineRegion
from tests.fakes import FakePageSegmenter, FakeTextRecognizer
from tests.helpers import file_sha256


def _four_color_image(path: Path) -> Path:
    image = Image.new("RGB", (4, 2))
    pixels = [
        [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)],
        [(255, 255, 255), (0, 0, 0), (128, 128, 128), (0, 255, 255)],
    ]
    for y in range(2):
        for x in range(4):
            image.putpixel((x, y), pixels[y][x])
    image.save(path, format="PNG")
    return path


def test_rotation_clockwise_is_applied_once_and_source_stays_unchanged(
    tmp_path: Path,
) -> None:
    source = _four_color_image(tmp_path / "scan.png")
    digest = file_sha256(source)
    preprocessor = PillowImagePreprocessor()

    original = preprocessor.prepare_page(source, 0)
    rotated = preprocessor.prepare_page(source, 90)

    assert original.size == (4, 2)
    assert rotated.size == (2, 4)
    assert rotated.getpixel((0, 0)) == (255, 255, 255)
    assert rotated.getpixel((1, 0)) == (255, 0, 0)
    assert rotated.getpixel((1, 3)) == (255, 255, 0)
    assert file_sha256(source) == digest

    rotated_180 = preprocessor.prepare_page(source, 180)
    assert rotated_180.size == (4, 2)
    assert rotated_180.getpixel((0, 0)) == (0, 255, 255)

    rotated_270 = preprocessor.prepare_page(source, 270)
    assert rotated_270.size == (2, 4)
    assert rotated_270.getpixel((0, 0)) == (255, 255, 0)


def test_invalid_rotation_and_missing_image_raise_safe_errors(tmp_path: Path) -> None:
    preprocessor = PillowImagePreprocessor()
    source = _four_color_image(tmp_path / "scan.png")

    with pytest.raises(ImagePreprocessingError) as rotation_error:
        preprocessor.prepare_page(source, 45)
    assert rotation_error.value.code == "invalid_rotation"

    with pytest.raises(ImagePreprocessingError) as missing_error:
        preprocessor.prepare_page(tmp_path / "missing.png", 0)
    assert missing_error.value.code == "image_unavailable"


def test_crop_line_uses_padding_and_clamps_to_image_bounds(tmp_path: Path) -> None:
    source = Image.new("RGB", (100, 80), (10, 20, 30))
    preprocessor = PillowImagePreprocessor()
    region = LineRegion(x=20, y=20, width=30, height=10)

    assert preprocessor.crop_line(source, region, 8).size == (46, 26)
    assert preprocessor.crop_line(source, region, 0).size == (30, 10)

    edge = LineRegion(x=0, y=0, width=10, height=10)
    assert preprocessor.crop_line(source, edge, 8).size == (18, 18)

    outside = LineRegion(x=200, y=0, width=10, height=10)
    with pytest.raises(ImagePreprocessingError) as crop_error:
        preprocessor.crop_line(source, outside, 8)
    assert crop_error.value.code == "empty_crop"


def test_service_applies_page_rotation_exactly_once_with_real_preprocessor(
    tmp_path: Path,
) -> None:
    source = tmp_path / "scan.png"
    Image.new("RGB", (80, 40), (200, 200, 200)).save(source)
    digest = file_sha256(source)
    preprocessor = PillowImagePreprocessor()
    segmenter = FakePageSegmenter()
    page = Page(number=1, image_path=source, rotation=90)
    service = RecognitionService(
        model_factory=lambda: RecognitionModels(
            segmenter=segmenter,
            recognizer=FakeTextRecognizer(),
        ),
        preprocessor=preprocessor,
    )

    service.recognize_pages([page])

    assert len(segmenter.calls) == 1
    assert segmenter.calls[0].size == (40, 80)
    assert page.status is PageStatus.DONE
    assert file_sha256(source) == digest
