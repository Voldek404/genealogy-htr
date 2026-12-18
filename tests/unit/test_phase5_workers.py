"""Модульные тесты этапа 5: устройство, worker, отмена, память и логи."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QApplication, QWidget

from genealogy_htr.application.device import (
    CPU_KIND,
    CPU_LABEL,
    CUDA_KIND,
    CUDA_LABEL,
    RecognitionDevice,
    select_recognition_device,
)
from genealogy_htr.application.recognize_pages import (
    MEMORY_ERROR,
    RecognitionConfig,
    RecognitionModels,
    RecognitionProgress,
    RecognitionService,
)
from genealogy_htr.domain import Page, PageStatus
from genealogy_htr.infrastructure.device_probe import lazy_torch_cuda_available
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.recognition.segmenter import LineRegion
from genealogy_htr.ui.workers import RecognitionWorker
from tests.fakes import (
    FakeImagePreprocessor,
    FakePageSegmenter,
    FakeTextRecognizer,
)


def _service(
    segmenter: Any,
    recognizer: Any,
    *,
    config: RecognitionConfig | None = None,
) -> RecognitionService:
    def factory() -> RecognitionModels:
        return RecognitionModels(segmenter=segmenter, recognizer=recognizer)

    return RecognitionService(
        model_factory=factory,
        preprocessor=FakeImagePreprocessor(),
        config=config,
    )


def test_device_selection_prefers_cuda_and_falls_back_to_cpu() -> None:
    gpu = select_recognition_device(lambda: True)
    assert gpu == RecognitionDevice(kind=CUDA_KIND, label=CUDA_LABEL)
    assert gpu.label == "NVIDIA GPU"

    cpu = select_recognition_device(lambda: False)
    assert cpu == RecognitionDevice(kind=CPU_KIND, label=CPU_LABEL)
    assert cpu.label == "CPU"


def test_device_selection_treats_detector_failure_as_cpu() -> None:
    def broken() -> bool:
        raise RuntimeError("cuda probe failed")

    assert select_recognition_device(broken).label == "CPU"
    assert select_recognition_device(None).label == "CPU"


def test_lazy_torch_cuda_probe_without_torch_and_with_fake_torch(
    monkeypatch: Any,
) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    assert lazy_torch_cuda_available() is False

    unavailable = types.ModuleType("torch")
    unavailable.cuda = types.SimpleNamespace(is_available=lambda: False)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", unavailable)
    assert lazy_torch_cuda_available() is False

    available = types.ModuleType("torch")
    available.cuda = types.SimpleNamespace(is_available=lambda: True)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", available)
    assert lazy_torch_cuda_available() is True

    broken = types.ModuleType("torch")
    broken.cuda = types.SimpleNamespace(  # type: ignore[attr-defined]
        is_available=lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    monkeypatch.setitem(sys.modules, "torch", broken)
    assert lazy_torch_cuda_available() is False


def test_progress_reports_pages_lines_and_operation_label() -> None:
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(3)
    ]
    page = Page(number=7, image_path=Path("/tmp/page.png"))
    service = _service(
        FakePageSegmenter(regions),
        FakeTextRecognizer(),
        config=RecognitionConfig(line_batch_size=2),
    )
    events: list[RecognitionProgress] = []

    result = service.recognize_pages([page], on_progress=events.append)

    assert result.succeeded == 1
    assert events[0].stage == "loading_models"
    assert events[-1].stage == "finished"
    assert events[-1].completed_pages == 1
    recognizing = [event for event in events if event.stage == "recognizing"]
    assert any(event.lines_total == 3 for event in recognizing)
    assert any(event.lines_done == 3 for event in recognizing)
    assert all(event.current_page_number == 7 for event in recognizing)
    label = next(event.operation_label for event in recognizing if event.lines_done == 2)
    assert label.startswith("Страница 7: Распознавание")
    assert "(2 / 3)" in label


def test_memory_error_marks_page_error_with_safe_message() -> None:
    class MemorySegmenter:
        def find_lines(self, image: Any) -> list[LineRegion]:
            del image
            raise MemoryError("secret_memory_details")

    page = Page(number=1, image_path=Path("/tmp/page.png"))
    service = _service(MemorySegmenter(), FakeTextRecognizer())

    result = service.recognize_pages([page])

    assert result.failed == 1
    assert page.status is PageStatus.ERROR
    assert result.results[0].error_code == MEMORY_ERROR
    assert result.results[0].error_message is not None
    assert "памяти" in result.results[0].error_message
    assert "secret_memory_details" not in result.results[0].error_message


def test_worker_has_no_widget_references_and_emits_only_signals(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    secret = "СЕКРЕТНЫЙ_ТЕКСТ_ДОКУМЕНТА"
    log_path = configure_logging(tmp_path / "logs")
    try:

        class BrokenService:
            def recognize_pages(self, pages: list[Page], **kwargs: Any) -> Any:
                del pages, kwargs
                raise RuntimeError(secret)

        worker = RecognitionWorker(BrokenService(), [Page(number=1)])  # type: ignore[arg-type]
        assert not any(isinstance(value, QWidget) for value in vars(worker).values())

        failed: list[tuple[str, str]] = []
        finished: list[Any] = []
        worker.failed.connect(lambda title, message: failed.append((title, message)))
        worker.finished.connect(finished.append)
        worker.run()

        assert finished == [None]
        assert len(failed) == 1
        assert secret not in failed[0][1]
        log_text = log_path.read_text(encoding="utf-8")
        assert log_path.parent == tmp_path / "logs"
        assert "code=worker_error" in log_text
        assert "error_type=RuntimeError" in log_text
        assert secret not in log_text
    finally:
        reset_logging()


def test_worker_forwards_progress_and_status_for_cancelled_page(
    qapp: QApplication,
) -> None:
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(4)
    ]
    page = Page(number=1, image_path=Path("/tmp/page.png"))
    service = _service(
        FakePageSegmenter(regions),
        FakeTextRecognizer(),
        config=RecognitionConfig(line_batch_size=1),
    )

    worker = RecognitionWorker(service, [page])
    statuses: list[PageStatus] = []
    progress: list[RecognitionProgress] = []
    finished: list[Any] = []
    worker.status_changed.connect(lambda item: statuses.append(item.status))
    worker.progress_changed.connect(progress.append)
    worker.finished.connect(finished.append)

    calls = {"count": 0}

    def cancel_before_next_batch() -> bool:
        calls["count"] += 1
        return calls["count"] >= 3

    def wrapped(pages: list[Page], **kwargs: Any) -> Any:
        kwargs.pop("cancel_requested", None)
        return RecognitionService.recognize_pages(
            service,
            pages,
            cancel_requested=cancel_before_next_batch,
            **kwargs,
        )

    service.recognize_pages = wrapped  # type: ignore[method-assign]
    worker.run()

    run_result = finished[0]
    assert run_result.cancelled is True
    assert page.status is PageStatus.CANCELLED
    assert page.lines[0].text == "Строка 1"
    assert page.machine_text.startswith("Строка 1")
    assert PageStatus.CANCELLED in statuses
    assert any(event.stage == "cancelled" for event in progress)
