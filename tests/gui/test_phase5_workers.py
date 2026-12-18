"""GUI-тесты этапа 5: фоновые задачи, отмена, отзывчивость и ошибки."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from genealogy_htr.application.recognize_pages import (
    RecognitionConfig,
    RecognitionModels,
    RecognitionService,
)
from genealogy_htr.domain import Page, PageStatus
from genealogy_htr.infrastructure.image_preprocessing import PillowImagePreprocessor
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.recognition.segmenter import LineRegion
from genealogy_htr.ui.main_window import MainWindow
from tests.fakes import FakeImagePreprocessor, FakePageSegmenter, FakeTextRecognizer
from tests.helpers import create_image


def _wait_until(predicate: Callable[[], bool], timeout_ms: int = 5000) -> None:
    elapsed = 0
    while not predicate() and elapsed < timeout_ms:
        QTest.qWait(10)
        elapsed += 10
    assert predicate(), "Условие не выполнилось вовремя"


def _service(
    segmenter: Any,
    recognizer: Any,
    *,
    config: RecognitionConfig | None = None,
    preprocessor: Any = None,
) -> RecognitionService:
    def factory() -> RecognitionModels:
        return RecognitionModels(segmenter=segmenter, recognizer=recognizer)

    return RecognitionService(
        model_factory=factory,
        preprocessor=preprocessor if preprocessor is not None else FakeImagePreprocessor(),
        config=config,
    )


def _window(
    data_dir: Path,
    *,
    files: Sequence[Path],
    service: Any,
    errors: list[tuple[str, str]] | None = None,
    device_provider: Callable[[], str] | None = None,
    window_cls: type[MainWindow] = MainWindow,
) -> MainWindow:
    reported = errors if errors is not None else []
    kwargs: dict[str, Any] = {
        "data_directory": data_dir,
        "file_dialog": lambda: [str(path) for path in files],
        "error_reporter": lambda title, message: reported.append((title, message)),
        "recognition_service": service,
        "confirm_normalization_warning": lambda: True,
        "autosave_debounce_ms": 50,
    }
    if device_provider is not None:
        kwargs["device_provider"] = device_provider
    return window_cls(**kwargs)


class SlowLineRecognizer:
    """Медленно распознаёт строки по одной и считает все обращения."""

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self._lock = threading.Lock()
        self._counter = 0
        self.total_lines = 0
        self.batch_sizes: list[int] = []

    def recognize(self, line_images: list[Any]) -> list[str]:
        self.batch_sizes.append(len(line_images))
        if self.delay:
            time.sleep(self.delay)
        texts: list[str] = []
        with self._lock:
            for _image in line_images:
                self._counter += 1
                self.total_lines += 1
                texts.append(f"Текст {self._counter}")
        return texts


class ThreadRecordingSegmenter(FakePageSegmenter):
    def __init__(self) -> None:
        super().__init__([LineRegion(x=0, y=0, width=50, height=20)])
        self.threads: list[QThread] = []

    def find_lines(self, image: Any) -> list[LineRegion]:
        self.threads.append(QThread.currentThread())
        return super().find_lines(image)


class ThreadRecordingWindow(MainWindow):
    def __init__(self, **kwargs: Any) -> None:
        self.slot_threads: list[QThread] = []
        super().__init__(**kwargs)

    def _on_recognition_status_changed(self, page: Page) -> None:
        self.slot_threads.append(QThread.currentThread())
        super()._on_recognition_status_changed(page)

    def _on_recognition_progress(self, progress: Any) -> None:
        self.slot_threads.append(QThread.currentThread())
        super()._on_recognition_progress(progress)


def test_worker_runs_off_gui_thread_and_updates_ui_only_in_main_thread(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png", size=(200, 120))
    segmenter = ThreadRecordingSegmenter()
    service = _service(segmenter, FakeTextRecognizer())
    window = _window(
        tmp_path / "data",
        files=[source],
        service=service,
        window_cls=ThreadRecordingWindow,
    )
    try:
        window.add_files_button.click()
        window.recognize_button.click()
        _wait_until(lambda: not window.is_busy)

        assert window.project.documents[0].pages[0].status is PageStatus.DONE
        assert segmenter.threads
        assert all(thread is not qapp.thread() for thread in segmenter.threads)
        slot_threads = window.slot_threads  # type: ignore[attr-defined]
        assert slot_threads
        assert all(thread is qapp.thread() for thread in slot_threads)
    finally:
        window.close()


def test_busy_blocks_conflicting_actions_and_ui_stays_responsive(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png", size=(200, 120))
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(4)
    ]
    recognizer = SlowLineRecognizer(delay=0.08)
    service = _service(
        FakePageSegmenter(regions),
        recognizer,
        config=RecognitionConfig(line_batch_size=1),
    )
    errors: list[tuple[str, str]] = []
    window = _window(tmp_path / "data", files=[source], service=service, errors=errors)
    try:
        window.add_files_button.click()
        fired_while_busy: list[bool] = []
        timer = QTimer(window)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: fired_while_busy.append(window.is_busy))
        timer.start(15)

        window.recognize_button.click()

        assert window.is_busy is True
        assert window.add_files_button.isEnabled() is False
        assert window.recognize_button.isEnabled() is False
        assert window.save_txt_button.isEnabled() is False
        assert window.cancel_button.isEnabled() is True

        _wait_until(lambda: not window.is_busy)

        assert fired_while_busy == [True]
        assert errors == []
        assert window.add_files_button.isEnabled() is True
        assert window.recognize_button.isEnabled() is True
        assert window.save_txt_button.isEnabled() is True
        assert window.cancel_button.isEnabled() is False
        page = window.project.documents[0].pages[0]
        assert page.status is PageStatus.DONE
        assert window.transcription_editor.text == page.machine_text
        assert "готово 1" in window.message_label.text()
    finally:
        window.close()


def test_cancel_keeps_ready_text_and_rerun_does_not_duplicate_lines(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    first_source = create_image(tmp_path / "first.png", size=(200, 120))
    second_source = create_image(tmp_path / "second.png", size=(200, 120))
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(4)
    ]
    recognizer = SlowLineRecognizer(delay=0.08)
    service = _service(
        FakePageSegmenter(regions),
        recognizer,
        config=RecognitionConfig(line_batch_size=1),
    )
    window = _window(
        tmp_path / "data",
        files=[first_source, second_source],
        service=service,
    )
    try:
        window.add_files_button.click()
        first_page = window.project.documents[0].pages[0]
        second_page = window.project.documents[1].pages[0]

        window.recognize_button.click()
        _wait_until(
            lambda: bool(first_page.lines)
            and bool(first_page.lines[0].text),
            timeout_ms=3000,
        )
        window.cancel_button.click()
        _wait_until(lambda: not window.is_busy)

        assert first_page.status is PageStatus.CANCELLED
        assert second_page.status is PageStatus.CANCELLED
        assert first_page.lines[0].text
        assert first_page.machine_text.startswith(first_page.lines[0].text)
        assert window.cancel_button.isEnabled() is False
        assert "отменено" in window.message_label.text().lower()
        recognized_before_rerun = recognizer.total_lines
        assert recognized_before_rerun < 8

        recognizer.delay = 0.0
        window.recognize_button.click()
        _wait_until(lambda: not window.is_busy)

        assert first_page.status is PageStatus.DONE
        assert second_page.status is PageStatus.DONE
        assert len(first_page.lines) == 4
        assert len(second_page.lines) == 4
        assert all(line.text for line in first_page.lines)
        assert all(line.text for line in second_page.lines)
        assert recognizer.total_lines == 8
        assert recognized_before_rerun < 8
        assert len(set(line.text for line in first_page.lines)) == 4
    finally:
        window.close()


def test_manual_editing_is_blocked_while_recognition_runs(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png", size=(200, 120))
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(4)
    ]
    recognizer = SlowLineRecognizer(delay=0.08)
    service = _service(
        FakePageSegmenter(regions),
        recognizer,
        config=RecognitionConfig(line_batch_size=1),
    )
    window = _window(tmp_path / "data", files=[source], service=service)
    try:
        window.add_files_button.click()
        assert window.transcription_editor.isEnabled() is True

        window.recognize_button.click()
        assert window.is_busy is True
        assert window.transcription_editor.isEnabled() is False

        _wait_until(lambda: not window.is_busy)

        assert window.transcription_editor.isEnabled() is True
        page = window.project.documents[0].pages[0]
        assert page.status is PageStatus.DONE
        assert page.corrected_text is None
        assert window.transcription_editor.text == page.machine_text
    finally:
        window.close()


def test_worker_failure_restores_actions_and_logs_without_secret_text(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    secret = "СЕКРЕТНЫЙ_ТЕКСТ_ИЗ_ДОКУМЕНТА"
    source = create_image(tmp_path / "scan.png", size=(200, 120))
    log_path = configure_logging(tmp_path / "logs")
    try:

        class BrokenService:
            def recognize_pages(
                self,
                pages: Sequence[Page],
                **kwargs: Any,
            ) -> Any:
                del pages, kwargs
                raise RuntimeError(secret)

        errors: list[tuple[str, str]] = []
        window = _window(
            tmp_path / "data",
            files=[source],
            service=BrokenService(),
            errors=errors,
        )
        try:
            window.add_files_button.click()
            window.recognize_button.click()
            _wait_until(lambda: not window.is_busy)

            assert len(errors) == 1
            assert secret not in errors[0][1]
            assert window.add_files_button.isEnabled() is True
            assert window.recognize_button.isEnabled() is True
            assert window.cancel_button.isEnabled() is False
            log_text = log_path.read_text(encoding="utf-8")
            assert log_path.parent == tmp_path / "logs"
            assert "code=worker_error" in log_text
            assert "error_type=RuntimeError" in log_text
            assert secret not in log_text
        finally:
            window.close()
    finally:
        reset_logging()


def test_device_label_reflects_injected_cpu_or_gpu_provider(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window_cpu = _window(
        tmp_path / "cpu-data",
        files=[],
        service=None,
        device_provider=lambda: "CPU",
    )
    window_gpu = _window(
        tmp_path / "gpu-data",
        files=[],
        service=None,
        device_provider=lambda: "NVIDIA GPU",
    )
    window_failed = _window(
        tmp_path / "failed-data",
        files=[],
        service=None,
        device_provider=lambda: (_ for _ in ()).throw(RuntimeError("probe")),
    )
    try:
        assert "CPU" in window_cpu.device_label.text()
        assert "NVIDIA GPU" in window_gpu.device_label.text()
        assert "CPU" in window_failed.device_label.text()
    finally:
        window_cpu.close()
        window_gpu.close()
        window_failed.close()


def test_closing_window_during_recognition_stops_worker_and_flushes_project(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    source = create_image(tmp_path / "scan.png", size=(200, 120))
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(4)
    ]
    recognizer = SlowLineRecognizer(delay=0.08)
    service = _service(
        FakePageSegmenter(regions),
        recognizer,
        config=RecognitionConfig(line_batch_size=1),
    )
    window = _window(tmp_path / "data", files=[source], service=service)
    window.add_files_button.click()
    page = window.project.documents[0].pages[0]

    window.recognize_button.click()
    _wait_until(lambda: bool(page.lines) and bool(page.lines[0].text), timeout_ms=3000)
    started = time.monotonic()
    window.close()
    elapsed = time.monotonic() - started

    assert elapsed < 4.0
    assert window.is_busy is False
    assert window._worker is None  # type: ignore[attr-defined]
    assert window._worker_thread is None  # type: ignore[attr-defined]
    assert page.status is PageStatus.CANCELLED
    assert page.lines[0].text
    assert page.machine_text.startswith(page.lines[0].text)
    saved = (tmp_path / "data" / "projects" / "current.ghtr").read_text(encoding="utf-8")
    assert page.lines[0].text in saved


def test_page_error_in_worker_does_not_block_other_page_and_restores_actions(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    good_source = create_image(tmp_path / "good.png", size=(200, 120))
    bad_source = create_image(tmp_path / "bad.png", size=(150, 100))
    segmenter = FakePageSegmenter(
        [LineRegion(x=0, y=0, width=50, height=20)],
        fail_for=lambda image: getattr(image, "size", None) == (150, 100),
    )
    recognizer = SlowLineRecognizer(delay=0.02)
    service = _service(segmenter, recognizer, preprocessor=PillowImagePreprocessor())
    window = _window(
        tmp_path / "data",
        files=[good_source, bad_source],
        service=service,
    )
    try:
        window.add_files_button.click()
        window.recognize_button.click()
        assert window.is_busy is True
        _wait_until(lambda: not window.is_busy)

        good_page = window.project.documents[0].pages[0]
        bad_page = window.project.documents[1].pages[0]
        assert good_page.status is PageStatus.DONE
        assert good_page.machine_text
        assert bad_page.status is PageStatus.ERROR
        assert window.recognize_button.isEnabled() is True
        assert window.add_files_button.isEnabled() is True
        assert window.cancel_button.isEnabled() is False
        assert "ошибок 1" in window.message_label.text()
    finally:
        window.close()
