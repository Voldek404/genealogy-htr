"""Тесты адаптера сегментации Kraken BLLA с подставными моделями."""

from __future__ import annotations

import ast
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from genealogy_htr.recognition import kraken_segmenter
from genealogy_htr.recognition.kraken_segmenter import (
    KrakenBllaSegmenter,
    KrakenSegmentationError,
    line_regions_from_segmentation,
    load_kraken_segmentation_model,
    normalize_device_kind,
)
from genealogy_htr.recognition.segmenter import LineRegion


@dataclass
class FakeLine:
    baseline: list[tuple[float, float]] | None = None
    boundary: list[tuple[float, float]] | None = None
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class FakeSegmentation:
    lines: list[Any] = field(default_factory=list)


class FakeKrakenModel:
    def __init__(self, segmentation: FakeSegmentation) -> None:
        self.segmentation = segmentation
        self.predict_calls: list[tuple[Any, Any]] = []

    def predict(self, image: Any, config: Any) -> FakeSegmentation:
        self.predict_calls.append((image, config))
        return self.segmentation


def test_line_regions_conversion_uses_boundary_and_clamps_to_image() -> None:
    segmentation = FakeSegmentation(
        lines=[
            FakeLine(boundary=[(10, 20), (110, 20), (110, 60), (10, 60)]),
            FakeLine(baseline=[(5, 70), (40, 75)]),
            FakeLine(bbox=(0, 0, 20, 20)),
            FakeLine(boundary=[(-10, -10), (-1, -1)]),
            FakeLine(),
        ]
    )

    regions = line_regions_from_segmentation(segmentation, image_size=(100, 100))

    assert len(regions) == 3
    assert regions[0] == LineRegion(
        x=10,
        y=20,
        width=90,
        height=40,
        polygon=((10.0, 20.0), (110.0, 20.0), (110.0, 60.0), (10.0, 60.0)),
    )
    assert regions[1] == LineRegion(
        x=5,
        y=70,
        width=35,
        height=5,
        polygon=((5.0, 70.0), (40.0, 75.0)),
    )
    assert regions[2] == LineRegion(
        x=0,
        y=0,
        width=20,
        height=20,
        polygon=((0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)),
    )
    # Строка полностью вне изображения (после обрезки) и пустая отбрасываются.


def test_line_regions_without_clamping_uses_floor_and_ceil() -> None:
    segmentation = FakeSegmentation(
        lines=[FakeLine(boundary=[(10.2, 3.7), (20.1, 10.4)])]
    )
    regions = line_regions_from_segmentation(segmentation)
    assert regions == [
        LineRegion(
            x=10,
            y=3,
            width=11,
            height=8,
            polygon=((10.2, 3.7), (20.1, 10.4)),
        )
    ]


def test_adapter_loads_model_and_config_once_and_passes_image(tmp_path: Path) -> None:
    model_path = tmp_path / "blla.mlmodel"
    model_path.write_bytes(b"model")
    segmentation = FakeSegmentation(lines=[FakeLine(boundary=[(0, 0), (50, 20)])])
    fake_model = FakeKrakenModel(segmentation)
    loader_calls: list[Path] = []
    config_calls: list[str] = []

    def loader(path: Path) -> Any:
        loader_calls.append(path)
        return fake_model

    def config_factory(device_kind: str) -> Any:
        config_calls.append(device_kind)
        return {"accelerator": device_kind}

    adapter = KrakenBllaSegmenter(
        model_path,
        device="cpu",
        model_loader=loader,
        config_factory=config_factory,
    )
    first_image = Image.new("RGB", (80, 40), "white")
    second_image = Image.new("RGB", (80, 40), "white")

    assert adapter.is_loaded is False
    first = adapter.find_lines(first_image)
    second = adapter.find_lines(second_image)

    assert adapter.is_loaded is True
    assert loader_calls == [model_path]
    assert config_calls == ["cpu"]
    assert len(fake_model.predict_calls) == 2
    assert fake_model.predict_calls[0][0] is first_image
    assert fake_model.predict_calls[1][0] is second_image
    assert first == [LineRegion(x=0, y=0, width=50, height=20, polygon=((0.0, 0.0), (50.0, 20.0)))]
    assert second == first


def test_adapter_passes_cuda_choice_and_normalizes_device(tmp_path: Path) -> None:
    model_path = tmp_path / "blla.mlmodel"
    model_path.write_bytes(b"model")
    recorded: list[str] = []
    adapter = KrakenBllaSegmenter(
        model_path,
        device="cuda",
        model_loader=lambda path: FakeKrakenModel(FakeSegmentation()),
        config_factory=lambda kind: recorded.append(kind) or object(),
    )
    adapter.find_lines(Image.new("L", (10, 10)))

    assert recorded == ["cuda"]
    assert adapter.device_kind == "cuda"
    assert normalize_device_kind("cpu") == "cpu"
    assert normalize_device_kind("cuda") == "cuda"
    assert normalize_device_kind(None) == "cpu"
    assert normalize_device_kind("mps") == "cpu"


def test_adapter_missing_model_file_raises_without_loading(tmp_path: Path) -> None:
    calls: list[Path] = []
    adapter = KrakenBllaSegmenter(
        tmp_path / "missing.mlmodel",
        model_loader=lambda path: calls.append(path) or object(),
        config_factory=lambda kind: object(),
    )
    with pytest.raises(FileNotFoundError):
        adapter.find_lines(Image.new("RGB", (10, 10)))

    assert calls == []
    assert adapter.is_loaded is False


def test_load_kraken_segmentation_model_installs_shim_before_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "blla.mlmodel"
    model_path.write_bytes(b"model")
    events: list[str] = []

    def fake_install() -> bool:
        events.append("install")
        return True

    class FakeTaskModel:
        @classmethod
        def load_model(cls, path: Any) -> Any:
            events.append(f"load:{Path(path).name}")
            return {"loaded": True}

    tasks_module = types.ModuleType("kraken.tasks")
    tasks_module.SegmentationTaskModel = FakeTaskModel  # type: ignore[attr-defined]
    kraken_module = types.ModuleType("kraken")
    kraken_module.__path__ = []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "kraken", kraken_module)
    monkeypatch.setitem(sys.modules, "kraken.tasks", tasks_module)
    monkeypatch.setattr(kraken_segmenter, "install_coreml_compat", fake_install)

    result = load_kraken_segmentation_model(model_path)

    assert result == {"loaded": True}
    assert events == ["install", "load:blla.mlmodel"]


def test_load_kraken_segmentation_model_wraps_import_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kraken_segmenter, "install_coreml_compat", lambda: True)
    monkeypatch.delitem(sys.modules, "kraken", raising=False)
    monkeypatch.delitem(sys.modules, "kraken.tasks", raising=False)
    monkeypatch.setitem(sys.modules, "kraken", None)
    monkeypatch.setitem(sys.modules, "kraken.tasks", None)

    with pytest.raises(KrakenSegmentationError):
        load_kraken_segmentation_model(Path("blla.mlmodel"))


def test_kraken_adapter_has_no_eager_ml_imports() -> None:
    source = Path(kraken_segmenter.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    roots: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            roots.add(node.module.split(".")[0])
    assert roots.isdisjoint({"torch", "transformers", "kraken", "coremltools"})
