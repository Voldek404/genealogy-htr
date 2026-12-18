"""Контракты и адаптеры сегментации и распознавания текста."""

from genealogy_htr.recognition.preprocessing import (
    ImagePreprocessingError,
    ImagePreprocessor,
)
from genealogy_htr.recognition.recognizer import TextRecognizer
from genealogy_htr.recognition.segmenter import LineRegion, PageSegmenter

__all__ = [
    "ImagePreprocessor",
    "ImagePreprocessingError",
    "LineRegion",
    "PageSegmenter",
    "TextRecognizer",
]
