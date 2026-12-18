"""Оркестрация распознавания страниц без привязки к ML-библиотекам."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from genealogy_htr.domain import Page, PageStatus, TextLine
from genealogy_htr.recognition.preprocessing import (
    ImagePreprocessingError,
    ImagePreprocessor,
)
from genealogy_htr.recognition.recognizer import TextRecognizer
from genealogy_htr.recognition.segmenter import LineRegion, PageSegmenter

logger = logging.getLogger(__name__)

DEFAULT_LINE_PADDING_PX = 8
DEFAULT_LINE_BATCH_SIZE = 8
DEFAULT_READING_ORDER_TOLERANCE = 0.5

LINE_CROP_ERROR = "crop_error"
LINE_RECOGNITION_ERROR = "recognition_error"
PAGE_RECOGNITION_ERROR = "page_error"
MODELS_UNAVAILABLE_ERROR = "models_unavailable"

PAGE_INTERNAL_ERROR_MESSAGE = "Не удалось обработать страницу."
MODELS_UNAVAILABLE_MESSAGE = "Не удалось загрузить модели распознавания."
ALL_LINES_FAILED_MESSAGE = "Не удалось распознать ни одной строки страницы."


@dataclass(frozen=True, slots=True)
class RecognitionConfig:
    """Параметры сегментации строк, обрезки и пакетного распознавания."""

    line_padding_px: int = DEFAULT_LINE_PADDING_PX
    line_batch_size: int = DEFAULT_LINE_BATCH_SIZE
    reading_order_tolerance: float = DEFAULT_READING_ORDER_TOLERANCE

    def __post_init__(self) -> None:
        if self.line_padding_px < 0:
            raise ValueError("Отступ обрезки строки не может быть отрицательным.")
        if self.line_batch_size < 1:
            raise ValueError("Размер пакета строк должен быть положительным.")
        if self.reading_order_tolerance < 0:
            raise ValueError("Порог сортировки строк не может быть отрицательным.")


@dataclass(frozen=True, slots=True)
class RecognitionModels:
    """Сегментатор и распознаватель, созданные один раз на сеанс."""

    segmenter: PageSegmenter
    recognizer: TextRecognizer


@dataclass(frozen=True, slots=True)
class PageRecognitionResult:
    """Итог распознавания одной страницы."""

    page: Page
    success: bool
    cancelled: bool = False
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class RecognitionRunResult:
    """Итог обработки набора страниц."""

    results: tuple[PageRecognitionResult, ...] = ()
    cancelled: bool = False

    @property
    def succeeded(self) -> int:
        """Количество успешно обработанных страниц."""
        return sum(1 for result in self.results if result.success)

    @property
    def failed(self) -> int:
        """Количество страниц с ошибкой."""
        return sum(
            1
            for result in self.results
            if not result.success and not result.cancelled
        )

    @property
    def cancelled_count(self) -> int:
        """Количество отменённых страниц."""
        return sum(1 for result in self.results if result.cancelled)


def assemble_page_text(lines: Sequence[TextLine]) -> str:
    """Собирает машинный текст страницы из строк в порядке чтения."""
    return "\n".join(line.text for line in lines)


def sort_lines_in_reading_order(
    regions: Sequence[LineRegion],
    *,
    vertical_tolerance: float = DEFAULT_READING_ORDER_TOLERANCE,
) -> list[LineRegion]:
    """Сортирует строки сверху вниз, близкие по вертикали - слева направо.

    Вертикальная близость определяется долей высоты строки: строки попадают в
    один ряд, если разница их вертикальных центров не превышает
    ``vertical_tolerance * min(height_a, height_b)``.
    """
    ordered = sorted(regions, key=lambda region: (region.center_y, region.x, region.y))
    rows: list[list[LineRegion]] = []
    anchors: list[LineRegion] = []
    for region in ordered:
        placed = False
        for index, anchor in enumerate(anchors):
            height = min(max(1, anchor.height), max(1, region.height))
            if abs(region.center_y - anchor.center_y) <= vertical_tolerance * height:
                rows[index].append(region)
                placed = True
                break
        if not placed:
            anchors.append(region)
            rows.append([region])

    result: list[LineRegion] = []
    for row in rows:
        result.extend(sorted(row, key=lambda region: (region.x, region.y)))
    return result


class RecognitionService:
    """Выполняет сегментацию и распознавание страниц через внедрённые контракты."""

    def __init__(
        self,
        *,
        model_factory: Callable[[], RecognitionModels],
        preprocessor: ImagePreprocessor,
        config: RecognitionConfig | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._model_factory = model_factory
        self._preprocessor = preprocessor
        self._config = config if config is not None else RecognitionConfig()
        self._clock = clock
        self._models: RecognitionModels | None = None

    @property
    def config(self) -> RecognitionConfig:
        """Текущая конфигурация распознавания."""
        return self._config

    @property
    def models_loaded(self) -> bool:
        """Созданы ли сегментатор и распознаватель в текущем сеансе."""
        return self._models is not None

    def _get_models(self) -> RecognitionModels:
        if self._models is None:
            self._models = self._model_factory()
        return self._models

    def recognize_pages(
        self,
        pages: Sequence[Page],
        *,
        on_status_changed: Callable[[Page], None] | None = None,
        cancel_requested: Callable[[], bool] | None = None,
    ) -> RecognitionRunResult:
        """Последовательно обрабатывает страницы, не прерываясь на ошибках."""
        page_list = list(pages)
        if not page_list:
            return RecognitionRunResult()

        try:
            models = self._get_models()
        except Exception as exc:  # noqa: BLE001 - сбой загрузки моделей не роняет окно
            logger.error(
                "Recognition models unavailable: code=%s error_type=%s",
                MODELS_UNAVAILABLE_ERROR,
                type(exc).__name__,
            )
            results: list[PageRecognitionResult] = []
            for page in page_list:
                page.status = PageStatus.ERROR
                self._notify(on_status_changed, page)
                results.append(
                    PageRecognitionResult(
                        page=page,
                        success=False,
                        error_code=MODELS_UNAVAILABLE_ERROR,
                        error_message=MODELS_UNAVAILABLE_MESSAGE,
                    )
                )
            return RecognitionRunResult(results=tuple(results))

        results = []
        cancelled = False
        for index, page in enumerate(page_list):
            if cancelled or (cancel_requested is not None and cancel_requested()):
                cancelled = True
                for remaining in page_list[index:]:
                    remaining.status = PageStatus.CANCELLED
                    self._notify(on_status_changed, remaining)
                    results.append(
                        PageRecognitionResult(
                            page=remaining,
                            success=False,
                            cancelled=True,
                        )
                    )
                break

            page_result = self._recognize_page(
                page,
                models,
                on_status_changed,
                cancel_requested,
            )
            results.append(page_result)
            if page_result.cancelled:
                cancelled = True
                for remaining in page_list[index + 1 :]:
                    remaining.status = PageStatus.CANCELLED
                    self._notify(on_status_changed, remaining)
                    results.append(
                        PageRecognitionResult(
                            page=remaining,
                            success=False,
                            cancelled=True,
                        )
                    )
                break

        return RecognitionRunResult(results=tuple(results), cancelled=cancelled)

    def _recognize_page(
        self,
        page: Page,
        models: RecognitionModels,
        on_status_changed: Callable[[Page], None] | None,
        cancel_requested: Callable[[], bool] | None,
    ) -> PageRecognitionResult:
        started = self._clock()
        stage = "segmenting"
        try:
            page.status = PageStatus.SEGMENTING
            self._notify(on_status_changed, page)

            if page.image_path is None:
                raise ImagePreprocessingError(
                    "image_unavailable",
                    "Изображение страницы недоступно.",
                )
            image: Any = self._preprocessor.prepare_page(page.image_path, page.rotation)
            regions = list(models.segmenter.find_lines(image))
            ordered = sort_lines_in_reading_order(
                regions,
                vertical_tolerance=self._config.reading_order_tolerance,
            )
            lines = [
                TextLine(x=region.x, y=region.y, width=region.width, height=region.height)
                for region in ordered
            ]
            page.lines = lines
            page.machine_text = ""

            if not lines:
                page.status = PageStatus.DONE
                self._notify(on_status_changed, page)
                logger.info(
                    "Page recognized: path=%s page=%d status=%s lines=0 duration_ms=%d",
                    page.image_path,
                    page.number,
                    page.status.value,
                    self._elapsed_ms(started),
                )
                return PageRecognitionResult(page=page, success=True)

            page.status = PageStatus.RECOGNIZING
            self._notify(on_status_changed, page)
            stage = "recognizing"

            batch_size = self._config.line_batch_size
            for batch_start in range(0, len(lines), batch_size):
                if cancel_requested is not None and cancel_requested():
                    page.machine_text = assemble_page_text(page.lines)
                    page.status = PageStatus.CANCELLED
                    self._notify(on_status_changed, page)
                    logger.info(
                        "Page recognition cancelled: path=%s page=%d duration_ms=%d",
                        page.image_path,
                        page.number,
                        self._elapsed_ms(started),
                    )
                    return PageRecognitionResult(
                        page=page,
                        success=False,
                        cancelled=True,
                    )

                batch_end = min(batch_start + batch_size, len(lines))
                batch_indices = list(range(batch_start, batch_end))
                cropped: dict[int, Any] = {}
                ready_indices: list[int] = []
                for line_index in batch_indices:
                    region = ordered[line_index]
                    line = page.lines[line_index]
                    crop_started = self._clock()
                    try:
                        cropped[line_index] = self._preprocessor.crop_line(
                            image,
                            region,
                            self._config.line_padding_px,
                        )
                    except Exception as exc:  # noqa: BLE001 - ошибка одной строки
                        line.text = ""
                        line.error = LINE_CROP_ERROR
                        logger.warning(
                            "Line crop failed: path=%s page=%d line=%d code=%s "
                            "error_type=%s stage=crop duration_ms=%d",
                            page.image_path,
                            page.number,
                            line_index + 1,
                            LINE_CROP_ERROR,
                            type(exc).__name__,
                            self._elapsed_ms(crop_started),
                        )
                        continue
                    ready_indices.append(line_index)

                if not ready_indices:
                    continue

                batch_images = [cropped[line_index] for line_index in ready_indices]
                batch_started = self._clock()
                try:
                    texts = self._validate_recognizer_output(
                        models.recognizer.recognize(batch_images),
                        len(batch_images),
                    )
                except Exception as exc:  # noqa: BLE001 - сбой пакета изолируем построчно
                    logger.warning(
                        "Line batch recognition failed: path=%s page=%d lines=%d code=%s "
                        "error_type=%s stage=recognizing duration_ms=%d",
                        page.image_path,
                        page.number,
                        len(batch_images),
                        LINE_RECOGNITION_ERROR,
                        type(exc).__name__,
                        self._elapsed_ms(batch_started),
                    )
                    self._recognize_lines_individually(
                        page,
                        models.recognizer,
                        ready_indices,
                        cropped,
                    )
                else:
                    for line_index, text in zip(ready_indices, texts, strict=True):
                        line = page.lines[line_index]
                        line.text = text
                        line.error = None

            if any(line.error is None for line in page.lines):
                page.machine_text = assemble_page_text(page.lines)
                page.status = PageStatus.DONE
                self._notify(on_status_changed, page)
                failed_lines = sum(1 for line in page.lines if line.error is not None)
                logger.info(
                    "Page recognized: path=%s page=%d status=%s lines=%d "
                    "failed_lines=%d duration_ms=%d",
                    page.image_path,
                    page.number,
                    page.status.value,
                    len(page.lines),
                    failed_lines,
                    self._elapsed_ms(started),
                )
                return PageRecognitionResult(page=page, success=True)

            page.machine_text = ""
            page.status = PageStatus.ERROR
            self._notify(on_status_changed, page)
            logger.warning(
                "Page recognition failed: path=%s page=%d code=%s error_type=%s "
                "stage=recognizing duration_ms=%d",
                page.image_path,
                page.number,
                LINE_RECOGNITION_ERROR,
                "LinesFailed",
                self._elapsed_ms(started),
            )
            return PageRecognitionResult(
                page=page,
                success=False,
                error_code=LINE_RECOGNITION_ERROR,
                error_message=ALL_LINES_FAILED_MESSAGE,
            )
        except Exception as exc:  # noqa: BLE001 - ошибка страницы не останавливает пакет
            if isinstance(exc, ImagePreprocessingError):
                code = exc.code
                message = exc.message
            else:
                code = PAGE_RECOGNITION_ERROR
                message = PAGE_INTERNAL_ERROR_MESSAGE
            page.status = PageStatus.ERROR
            self._notify(on_status_changed, page)
            logger.warning(
                "Page recognition failed: path=%s page=%d code=%s error_type=%s "
                "stage=%s duration_ms=%d",
                page.image_path,
                page.number,
                code,
                type(exc).__name__,
                stage,
                self._elapsed_ms(started),
            )
            return PageRecognitionResult(
                page=page,
                success=False,
                error_code=code,
                error_message=message,
            )

    def _recognize_lines_individually(
        self,
        page: Page,
        recognizer: TextRecognizer,
        line_indices: list[int],
        cropped: dict[int, Any],
    ) -> None:
        for line_index in line_indices:
            line = page.lines[line_index]
            started = self._clock()
            try:
                single = recognizer.recognize([cropped[line_index]])
                text = self._validate_recognizer_output(single, 1)[0]
            except Exception as exc:  # noqa: BLE001 - ошибка одной строки
                line.text = ""
                line.error = LINE_RECOGNITION_ERROR
                logger.warning(
                    "Line recognition failed: path=%s page=%d line=%d code=%s "
                    "error_type=%s stage=recognizing duration_ms=%d",
                    page.image_path,
                    page.number,
                    line_index + 1,
                    LINE_RECOGNITION_ERROR,
                    type(exc).__name__,
                    self._elapsed_ms(started),
                )
                continue
            line.text = text
            line.error = None

    @staticmethod
    def _validate_recognizer_output(raw: Any, expected: int) -> list[str]:
        if not isinstance(raw, list) or len(raw) != expected:
            raise ValueError("invalid_recognizer_output")
        texts: list[str] = []
        for item in raw:
            if not isinstance(item, str):
                raise ValueError("invalid_recognizer_output")
            texts.append(item)
        return texts

    @staticmethod
    def _notify(callback: Callable[[Page], None] | None, page: Page) -> None:
        if callback is not None:
            callback(page)

    def _elapsed_ms(self, started: float) -> int:
        return max(0, int(round((self._clock() - started) * 1000)))
