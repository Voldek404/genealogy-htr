"""Тесты оркестрации распознавания страниц на подставных адаптерах."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from genealogy_htr.application.recognize_pages import (
    LINE_CROP_ERROR,
    LINE_RECOGNITION_ERROR,
    MODELS_UNAVAILABLE_ERROR,
    RecognitionConfig,
    RecognitionModels,
    RecognitionService,
    assemble_page_text,
    sort_lines_in_reading_order,
)
from genealogy_htr.domain import Page, PageStatus, TextLine
from genealogy_htr.infrastructure.logging_config import configure_logging, reset_logging
from genealogy_htr.infrastructure.project_repository import JsonProjectRepository
from genealogy_htr.recognition.segmenter import LineRegion
from tests.fakes import (
    FakeImagePreprocessor,
    FakePageSegmenter,
    FakeTextRecognizer,
)


def _service(
    segmenter: Any,
    recognizer: Any,
    preprocessor: FakeImagePreprocessor | None = None,
    *,
    config: RecognitionConfig | None = None,
    factory_calls: list[int] | None = None,
) -> RecognitionService:
    calls = factory_calls if factory_calls is not None else []
    pre = preprocessor if preprocessor is not None else FakeImagePreprocessor()

    def factory() -> RecognitionModels:
        calls.append(1)
        return RecognitionModels(segmenter=segmenter, recognizer=recognizer)

    return RecognitionService(
        model_factory=factory,
        preprocessor=pre,
        config=config,
    )


def test_sort_lines_in_reading_order_groups_close_vertical_lines() -> None:
    regions = [
        LineRegion(x=100, y=10, width=50, height=20),
        LineRegion(x=10, y=12, width=50, height=20),
        LineRegion(x=30, y=50, width=50, height=20),
        LineRegion(x=5, y=52, width=50, height=20),
        LineRegion(x=0, y=100, width=50, height=20),
    ]

    ordered = sort_lines_in_reading_order(regions)
    assert [(region.x, region.y) for region in ordered] == [
        (10, 12),
        (100, 10),
        (5, 52),
        (30, 50),
        (0, 100),
    ]

    strict = sort_lines_in_reading_order(regions, vertical_tolerance=0.0)
    assert [(region.x, region.y) for region in strict] == [
        (100, 10),
        (10, 12),
        (30, 50),
        (5, 52),
        (0, 100),
    ]


def test_config_validates_padding_batch_size_and_tolerance() -> None:
    assert RecognitionConfig().line_padding_px == 8
    assert RecognitionConfig(line_padding_px=12).line_padding_px == 12
    for kwargs in (
        {"line_padding_px": -1},
        {"line_batch_size": 0},
        {"reading_order_tolerance": -0.1},
    ):
        try:
            RecognitionConfig(**kwargs)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError(f"Некорректная конфигурация должна отклоняться: {kwargs}")


def test_assemble_page_text_joins_lines_in_order() -> None:
    lines = [
        TextLine(x=0, y=0, width=10, height=10, text="Первая"),
        TextLine(x=0, y=20, width=10, height=10, text="Вторая"),
    ]
    assert assemble_page_text(lines) == "Первая\nВторая"
    assert assemble_page_text([]) == ""


def test_recognition_updates_statuses_text_and_line_coordinates() -> None:
    regions = [
        LineRegion(x=10, y=10, width=100, height=20),
        LineRegion(x=10, y=40, width=100, height=20),
    ]
    page = Page(number=1, image_path=Path("/tmp/page1.png"))
    statuses: list[PageStatus] = []
    service = _service(FakePageSegmenter(regions), FakeTextRecognizer())

    result = service.recognize_pages(
        [page],
        on_status_changed=lambda item: statuses.append(item.status),
    )

    assert result.succeeded == 1
    assert result.failed == 0
    assert statuses == [
        PageStatus.SEGMENTING,
        PageStatus.RECOGNIZING,
        PageStatus.DONE,
    ]
    assert page.status is PageStatus.DONE
    assert page.machine_text == "Строка 1\nСтрока 2"
    assert [(line.x, line.y, line.width, line.height) for line in page.lines] == [
        (10, 10, 100, 20),
        (10, 40, 100, 20),
    ]
    assert [line.text for line in page.lines] == ["Строка 1", "Строка 2"]
    assert all(line.error is None for line in page.lines)


def test_empty_segmentation_marks_page_done_with_empty_text() -> None:
    page = Page(number=1, image_path=Path("/tmp/empty.png"))
    service = _service(FakePageSegmenter([]), FakeTextRecognizer())

    result = service.recognize_pages([page])

    assert result.succeeded == 1
    assert page.status is PageStatus.DONE
    assert page.lines == []
    assert page.machine_text == ""


def test_default_padding_is_8_and_configurable() -> None:
    regions = [LineRegion(x=5, y=5, width=20, height=10)]
    preprocessor = FakeImagePreprocessor()
    page = Page(number=1, image_path=Path("/tmp/page.png"))

    service = _service(
        FakePageSegmenter(regions),
        FakeTextRecognizer(),
        preprocessor,
    )
    service.recognize_pages([page])
    assert [call[2] for call in preprocessor.crop_calls] == [8]

    custom_preprocessor = FakeImagePreprocessor()
    page2 = Page(number=2, image_path=Path("/tmp/page2.png"))
    service2 = _service(
        FakePageSegmenter(regions),
        FakeTextRecognizer(),
        custom_preprocessor,
        config=RecognitionConfig(line_padding_px=12),
    )
    service2.recognize_pages([page2])
    assert [call[2] for call in custom_preprocessor.crop_calls] == [12]


def test_rotation_is_applied_once_through_preprocessor() -> None:
    path = Path("/tmp/rotated.png")
    sentinel = object()
    preprocessor = FakeImagePreprocessor(images={path: sentinel})
    segmenter = FakePageSegmenter([LineRegion(x=0, y=0, width=20, height=10)])
    page = Page(number=1, image_path=path, rotation=90)
    service = _service(segmenter, FakeTextRecognizer(), preprocessor)

    service.recognize_pages([page])

    assert preprocessor.prepare_calls == [(path, 90)]
    assert segmenter.calls == [sentinel]
    assert len(preprocessor.crop_calls) == 1
    assert preprocessor.crop_calls[0][0] is sentinel


def test_page_error_does_not_stop_remaining_pages() -> None:
    path1 = Path("/tmp/page1.png")
    path2 = Path("/tmp/page2.png")
    path3 = Path("/tmp/page3.png")
    paths = {path1, path2, path3}
    preprocessor = FakeImagePreprocessor(images={path: path for path in paths})
    segmenter = FakePageSegmenter(
        [LineRegion(x=0, y=0, width=20, height=10)],
        fail_for=lambda image: image == path2,
    )
    pages = [
        Page(number=1, image_path=path1),
        Page(number=2, image_path=path2),
        Page(number=3, image_path=path3),
    ]
    service = _service(segmenter, FakeTextRecognizer(), preprocessor)

    result = service.recognize_pages(pages)

    assert [page.status for page in pages] == [
        PageStatus.DONE,
        PageStatus.ERROR,
        PageStatus.DONE,
    ]
    assert result.succeeded == 2
    assert result.failed == 1
    assert pages[0].machine_text == "Строка 1"
    assert pages[2].machine_text == "Строка 2"


def test_line_error_keeps_successful_lines_and_serializes_error(tmp_path: Path) -> None:
    regions = [
        LineRegion(x=10, y=10, width=50, height=20),
        LineRegion(x=10, y=40, width=50, height=20),
    ]
    recognizer = FakeTextRecognizer(fail_line_indices={2})
    page = Page(number=1, image_path=Path("/tmp/page.png"))
    service = _service(FakePageSegmenter(regions), recognizer)

    result = service.recognize_pages([page])

    assert result.succeeded == 1
    assert page.status is PageStatus.DONE
    assert page.lines[0].text == "Строка 1"
    assert page.lines[0].error is None
    assert page.lines[1].text == ""
    assert page.lines[1].error == LINE_RECOGNITION_ERROR
    assert page.machine_text == "Строка 1\n"
    assert recognizer.batch_sizes[0] == 2

    project = _project_with_page(page)
    repository = JsonProjectRepository()
    target = tmp_path / "project.ghtr"
    repository.save(project, target)
    restored = repository.load(target)
    restored_line = restored.documents[0].pages[0].lines[1]
    assert restored_line.error == LINE_RECOGNITION_ERROR
    assert restored_line.text == ""


def test_crop_error_marks_only_problem_line() -> None:
    regions = [
        LineRegion(x=10, y=10, width=50, height=20),
        LineRegion(x=10, y=40, width=50, height=20),
    ]
    preprocessor = FakeImagePreprocessor()
    preprocessor.fail_crop_for.add((10, 40))
    page = Page(number=1, image_path=Path("/tmp/page.png"))
    service = _service(FakePageSegmenter(regions), FakeTextRecognizer(), preprocessor)

    service.recognize_pages([page])

    assert page.status is PageStatus.DONE
    assert page.lines[0].text == "Строка 1"
    assert page.lines[1].text == ""
    assert page.lines[1].error == LINE_CROP_ERROR


def test_all_lines_failed_marks_page_error() -> None:
    regions = [
        LineRegion(x=10, y=10, width=50, height=20),
        LineRegion(x=10, y=40, width=50, height=20),
    ]
    page = Page(number=1, image_path=Path("/tmp/page.png"))
    service = _service(
        FakePageSegmenter(regions),
        FakeTextRecognizer(fail_line_indices={1, 2}),
    )

    result = service.recognize_pages([page])

    assert result.failed == 1
    assert page.status is PageStatus.ERROR
    assert page.machine_text == ""
    assert all(line.error == LINE_RECOGNITION_ERROR for line in page.lines)


def test_models_are_created_once_and_pages_are_processed_sequentially() -> None:
    path1 = Path("/tmp/page1.png")
    path2 = Path("/tmp/page2.png")
    path3 = Path("/tmp/page3.png")
    preprocessor = FakeImagePreprocessor(
        images={path1: object(), path2: object(), path3: object()}
    )
    segmenter = FakePageSegmenter([LineRegion(x=0, y=0, width=20, height=10)])
    factory_calls: list[int] = []
    service = _service(
        segmenter,
        FakeTextRecognizer(),
        preprocessor,
        factory_calls=factory_calls,
    )
    pages = [
        Page(number=1, image_path=path1),
        Page(number=2, image_path=path2),
    ]
    events: list[tuple[int, PageStatus]] = []

    service.recognize_pages(
        pages,
        on_status_changed=lambda page: events.append((page.number, page.status)),
    )
    service.recognize_pages([Page(number=3, image_path=path3)])

    assert factory_calls == [1]
    assert service.models_loaded is True
    assert events == [
        (1, PageStatus.SEGMENTING),
        (1, PageStatus.RECOGNIZING),
        (1, PageStatus.DONE),
        (2, PageStatus.SEGMENTING),
        (2, PageStatus.RECOGNIZING),
        (2, PageStatus.DONE),
    ]


def test_recognition_batches_lines_by_configured_size() -> None:
    regions = [
        LineRegion(x=0, y=index * 20, width=50, height=10) for index in range(5)
    ]
    recognizer = FakeTextRecognizer()
    page = Page(number=1, image_path=Path("/tmp/page.png"))
    service = _service(
        FakePageSegmenter(regions),
        recognizer,
        config=RecognitionConfig(line_batch_size=2),
    )

    service.recognize_pages([page])

    assert recognizer.batch_sizes == [2, 2, 1]
    assert [line.text for line in page.lines] == [
        "Строка 1",
        "Строка 2",
        "Строка 3",
        "Строка 4",
        "Строка 5",
    ]
    assert page.machine_text == "Строка 1\nСтрока 2\nСтрока 3\nСтрока 4\nСтрока 5"


def test_missing_image_and_models_failures_are_controlled() -> None:
    page = Page(number=1, image_path=None)
    service = _service(FakePageSegmenter([]), FakeTextRecognizer())
    result = service.recognize_pages([page])
    assert result.failed == 1
    assert page.status is PageStatus.ERROR

    def failing_factory() -> RecognitionModels:
        raise RuntimeError("secret_model_error")

    broken_service = RecognitionService(
        model_factory=failing_factory,
        preprocessor=FakeImagePreprocessor(),
    )
    pages = [
        Page(number=1, image_path=Path("/tmp/a.png")),
        Page(number=2, image_path=Path("/tmp/b.png")),
    ]
    run = broken_service.recognize_pages(pages)
    assert run.failed == 2
    assert run.results[0].error_code == MODELS_UNAVAILABLE_ERROR
    assert all(page.status is PageStatus.ERROR for page in pages)


def test_recognition_log_has_error_context_but_no_recognized_text(tmp_path: Path) -> None:
    secret = "СЕКРЕТНЫЙ_РАСПОЗНАННЫЙ_ТЕКСТ"
    log_path = configure_logging(tmp_path / "logs")
    try:

        class FailingRecognizer:
            def recognize(self, line_images: list[Any]) -> list[str]:
                del line_images
                raise RuntimeError(secret)

        regions = [LineRegion(x=0, y=0, width=20, height=10)]
        page_path = tmp_path / "secret-page.png"
        page = Page(number=1, image_path=page_path)
        service = _service(FakePageSegmenter(regions), FailingRecognizer())
        service.recognize_pages([page])

        log_text = log_path.read_text(encoding="utf-8")
        assert secret not in log_text
        assert str(page_path) in log_text
        assert "page=1" in log_text
        assert "code=recognition_error" in log_text
        assert "error_type=RuntimeError" in log_text
        assert "stage=recognizing" in log_text
        assert "duration_ms=" in log_text
    finally:
        reset_logging()


def _project_with_page(page: Page) -> Any:
    from genealogy_htr.domain import Document, DocumentProject

    document = Document(name="scan.png", pages=[page])
    return DocumentProject(name="Проект", documents=[document])
