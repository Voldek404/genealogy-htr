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
MEMORY_ERROR = "memory_error"

PAGE_INTERNAL_ERROR_MESSAGE = "Не удалось обработать страницу."
MODELS_UNAVAILABLE_MESSAGE = "Не удалось загрузить модели распознавания."
ALL_LINES_FAILED_MESSAGE = "Не удалось распознать ни одной строки страницы."
MEMORY_ERROR_MESSAGE = "Недостаточно оперативной памяти для обработки страницы."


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
class RecognitionProgress:
    """Снимок хода пакетного распознавания для интерфейса и тестов."""

    total_pages: int
    completed_pages: int = 0
    current_page_number: int | None = None
    stage: str = "starting"
    lines_total: int = 0
    lines_done: int = 0

    @property
    def operation_label(self) -> str:
        """Короткая русская подпись текущей операции."""
        stage_labels = {
            "starting": "Подготовка",
            "loading_models": "Загрузка моделей",
            "segmenting": "Выделение строк",
            "recognizing": "Распознавание",
            "page_done": "Готово",
            "page_error": "Ошибка",
            "cancelled": "Отменено",
            "finished": "Готово",
            "models_unavailable": "Ошибка загрузки моделей",
        }
        label = stage_labels.get(self.stage, self.stage)
        if self.current_page_number is None:
            return label
        if self.stage in {"segmenting", "recognizing"}:
            label = f"Страница {self.current_page_number}: {label}"
            if self.lines_total > 0:
                label += f" ({self.lines_done} / {self.lines_total})"
            return label
        return f"Страница {self.current_page_number}: {label}"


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
        on_progress: Callable[[RecognitionProgress], None] | None = None,
    ) -> RecognitionRunResult:
        """Последовательно обрабатывает страницы, не прерываясь на ошибках."""
        page_list = list(pages)
        if not page_list:
            self._notify_progress(
                on_progress,
                RecognitionProgress(total_pages=0, stage="finished"),
            )
            return RecognitionRunResult()

        total_pages = len(page_list)
        completed_pages = 0
        self._notify_progress(
            on_progress,
            RecognitionProgress(total_pages=total_pages, stage="loading_models"),
        )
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
                completed_pages += 1
                self._notify_progress(
                    on_progress,
                    RecognitionProgress(
                        total_pages=total_pages,
                        completed_pages=completed_pages,
                        current_page_number=page.number,
                        stage="models_unavailable",
                    ),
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
                    completed_pages += 1
                    self._notify_progress(
                        on_progress,
                        RecognitionProgress(
                            total_pages=total_pages,
                            completed_pages=completed_pages,
                            current_page_number=remaining.number,
                            stage="cancelled",
                        ),
                    )
                break

            def page_progress(
                stage_name: str,
                lines_total: int,
                lines_done: int,
                *,
                page_number: int = page.number,
                completed_now: int = completed_pages,
            ) -> None:
                self._notify_progress(
                    on_progress,
                    RecognitionProgress(
                        total_pages=total_pages,
                        completed_pages=completed_now,
                        current_page_number=page_number,
                        stage=stage_name,
                        lines_total=lines_total,
                        lines_done=lines_done,
                    ),
                )

            page_result = self._recognize_page(
                page,
                models,
                on_status_changed,
                cancel_requested,
                page_progress,
            )
            results.append(page_result)
            completed_pages += 1
            self._notify_progress(
                on_progress,
                RecognitionProgress(
                    total_pages=total_pages,
                    completed_pages=completed_pages,
                    current_page_number=page.number,
                    stage=(
                        "cancelled"
                        if page_result.cancelled
                        else "page_done"
                        if page_result.success
                        else "page_error"
                    ),
                ),
            )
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
                    completed_pages += 1
                    self._notify_progress(
                        on_progress,
                        RecognitionProgress(
                            total_pages=total_pages,
                            completed_pages=completed_pages,
                            current_page_number=remaining.number,
                            stage="cancelled",
                        ),
                    )
                break

        self._notify_progress(
            on_progress,
            RecognitionProgress(
                total_pages=total_pages,
                completed_pages=completed_pages,
                stage="cancelled" if cancelled else "finished",
            ),
        )
        return RecognitionRunResult(results=tuple(results), cancelled=cancelled)

    def _recognize_page(
        self,
        page: Page,
        models: RecognitionModels,
        on_status_changed: Callable[[Page], None] | None,
        cancel_requested: Callable[[], bool] | None,
        progress_callback: Callable[[str, int, int], None] | None,
    ) -> PageRecognitionResult:
        started = self._clock()
        stage = "segmenting"
        resume = page.status is PageStatus.CANCELLED and bool(page.lines)
        try:
            page.status = PageStatus.SEGMENTING
            self._notify(on_status_changed, page)
            self._notify_page_progress(progress_callback, "segmenting", 0, 0)

            if page.image_path is None:
                raise ImagePreprocessingError(
                    "image_unavailable",
                    "Изображение страницы недоступно.",
                )
            image: Any = self._preprocessor.prepare_page(page.image_path, page.rotation)
            if resume:
                ordered = [
                    LineRegion(
                        x=line.x,
                        y=line.y,
                        width=line.width,
                        height=line.height,
                    )
                    for line in page.lines
                ]
                lines = page.lines
            else:
                regions = list(models.segmenter.find_lines(image))
                ordered = sort_lines_in_reading_order(
                    regions,
                    vertical_tolerance=self._config.reading_order_tolerance,
                )
                lines = [
                    TextLine(
                        x=region.x,
                        y=region.y,
                        width=region.width,
                        height=region.height,
                    )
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

            pending_indices = [
                line_index
                for line_index, line in enumerate(lines)
                if not (line.error is None and line.text != "")
            ]
            lines_total = len(lines)
            lines_done = lines_total - len(pending_indices)
            if not pending_indices:
                return self._finish_page_recognition(
                    page,
                    started,
                    on_status_changed,
                    progress_callback,
                    lines_total,
                    lines_done,
                )

            page.status = PageStatus.RECOGNIZING
            self._notify(on_status_changed, page)
            self._notify_page_progress(
                progress_callback,
                "recognizing",
                lines_total,
                lines_done,
            )
            stage = "recognizing"

            batch_size = self._config.line_batch_size
            for batch_start in range(0, len(pending_indices), batch_size):
                if cancel_requested is not None and cancel_requested():
                    return self._cancel_page(
                        page,
                        started,
                        on_status_changed,
                        progress_callback,
                        lines_total,
                        lines_done,
                    )

                batch_indices = pending_indices[batch_start : batch_start + batch_size]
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
                        lines_done += 1
                        continue
                    ready_indices.append(line_index)

                cancelled_in_batch = False
                if ready_indices:
                    batch_images = [cropped[line_index] for line_index in ready_indices]
                    batch_started = self._clock()
                    try:
                        texts = self._validate_recognizer_output(
                            models.recognizer.recognize(batch_images),
                            len(batch_images),
                        )
                    except Exception as exc:  # noqa: BLE001 - сбой пакета изолируем построчно
                        logger.warning(
                            "Line batch recognition failed: path=%s page=%d lines=%d "
                            "code=%s error_type=%s stage=recognizing duration_ms=%d",
                            page.image_path,
                            page.number,
                            len(batch_images),
                            LINE_RECOGNITION_ERROR,
                            type(exc).__name__,
                            self._elapsed_ms(batch_started),
                        )
                        cancelled_in_batch = self._recognize_lines_individually(
                            page,
                            models.recognizer,
                            ready_indices,
                            cropped,
                            cancel_requested,
                        )
                    else:
                        for line_index, text in zip(ready_indices, texts, strict=True):
                            line = page.lines[line_index]
                            line.text = text
                            line.error = None
                    lines_done += len(ready_indices)

                if lines_done > lines_total:
                    lines_done = lines_total
                self._notify_page_progress(
                    progress_callback,
                    "recognizing",
                    lines_total,
                    lines_done,
                )
                if cancelled_in_batch:
                    return self._cancel_page(
                        page,
                        started,
                        on_status_changed,
                        progress_callback,
                        lines_total,
                        lines_done,
                    )

            return self._finish_page_recognition(
                page,
                started,
                on_status_changed,
                progress_callback,
                lines_total,
                lines_done,
            )
        except Exception as exc:  # noqa: BLE001 - ошибка страницы не останавливает пакет
            if isinstance(exc, ImagePreprocessingError):
                code = exc.code
                message = exc.message
            elif isinstance(exc, MemoryError):
                code = MEMORY_ERROR
                message = MEMORY_ERROR_MESSAGE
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

    def _finish_page_recognition(
        self,
        page: Page,
        started: float,
        on_status_changed: Callable[[Page], None] | None,
        progress_callback: Callable[[str, int, int], None] | None,
        lines_total: int,
        lines_done: int,
    ) -> PageRecognitionResult:
        if any(line.error is None for line in page.lines):
            page.machine_text = assemble_page_text(page.lines)
            page.status = PageStatus.DONE
            self._notify(on_status_changed, page)
            self._notify_page_progress(
                progress_callback,
                "page_done",
                lines_total,
                lines_done,
            )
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
        self._notify_page_progress(
            progress_callback,
            "page_error",
            lines_total,
            lines_done,
        )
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

    def _cancel_page(
        self,
        page: Page,
        started: float,
        on_status_changed: Callable[[Page], None] | None,
        progress_callback: Callable[[str, int, int], None] | None,
        lines_total: int,
        lines_done: int,
    ) -> PageRecognitionResult:
        page.machine_text = assemble_page_text(page.lines)
        page.status = PageStatus.CANCELLED
        self._notify(on_status_changed, page)
        self._notify_page_progress(
            progress_callback,
            "cancelled",
            lines_total,
            lines_done,
        )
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

    def _recognize_lines_individually(
        self,
        page: Page,
        recognizer: TextRecognizer,
        line_indices: list[int],
        cropped: dict[int, Any],
        cancel_requested: Callable[[], bool] | None = None,
    ) -> bool:
        """Распознаёт строки по одной; True означает отмену до следующей строки."""
        for line_index in line_indices:
            if cancel_requested is not None and cancel_requested():
                return True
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
        return False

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

    @staticmethod
    def _notify_progress(
        callback: Callable[[RecognitionProgress], None] | None,
        progress: RecognitionProgress,
    ) -> None:
        if callback is None:
            return
        try:
            callback(progress)
        except Exception as exc:  # noqa: BLE001 - сбой индикации не отменяет обработку
            logger.warning(
                "Recognition progress callback failed: code=progress_callback "
                "error_type=%s",
                type(exc).__name__,
            )

    @staticmethod
    def _notify_page_progress(
        callback: Callable[[str, int, int], None] | None,
        stage: str,
        lines_total: int,
        lines_done: int,
    ) -> None:
        if callback is not None:
            callback(stage, lines_total, lines_done)

    def _elapsed_ms(self, started: float) -> int:
        return max(0, int(round((self._clock() - started) * 1000)))
