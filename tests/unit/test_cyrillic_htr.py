"""Тесты адаптера распознавания cyrillic-large-handwritten с подставными модулями."""

from __future__ import annotations

import ast
import json
import types
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from genealogy_htr.recognition import cyrillic_htr
from genealogy_htr.recognition.cyrillic_htr import (
    CyrillicHtrError,
    CyrillicHtrRecognizer,
    build_trocr_processor_custom,
)

REAL_PROCESSOR_CONFIG = {
    "image_processor": {
        "crop_size": {"height": 224, "width": 224},
        "do_center_crop": False,
        "do_convert_rgb": True,
        "do_normalize": True,
        "do_rescale": True,
        "do_resize": True,
        "image_mean": [0.485, 0.456, 0.406],
        "image_processor_type": "BitImageProcessor",
        "image_std": [0.229, 0.224, 0.225],
        "resample": 3,
        "rescale_factor": 0.00392156862745098,
        "size": {"height": 182, "width": 1022},
    },
    "processor_class": "TrOCRProcessorCustom",
}


class FakeTensor:
    def __init__(self, value: Any) -> None:
        self.value = value
        self.device = "cpu"
        self.to_calls: list[str] = []

    def to(self, device: str) -> FakeTensor:
        self.to_calls.append(device)
        self.device = device
        return self


@dataclass
class FakeMLModules:
    torch: Any
    transformers: Any
    log: dict[str, list[Any]]


def build_fake_modules(
    *,
    texts: list[str] | None = None,
    cuda_available: bool = False,
) -> FakeMLModules:
    log: dict[str, list[Any]] = {
        "no_grad_calls": [],
        "processor_calls": [],
        "tokenizer_load_calls": [],
        "decode_calls": [],
        "model_load_calls": [],
        "model_to_calls": [],
        "model_eval_calls": [],
        "generate_calls": [],
        "image_processor_from_dict": [],
        "auto_image_processor_calls": [],
    }
    pending_texts = list(texts or ["Текст строки"])

    class FakeTokenizer:
        def batch_decode(self, generated: Any, skip_special_tokens: bool = True) -> list[str]:
            log["decode_calls"].append((generated, skip_special_tokens))
            if pending_texts:
                return [pending_texts.pop(0)]
            return ["Готовая строка"]

    class FakeTrOCRProcessor:
        def __init__(self, image_processor: Any = None, tokenizer: Any = None) -> None:
            self.image_processor = image_processor
            self.tokenizer = tokenizer
            self.current_processor = image_processor
            self._in_target_context_manager = False

        def __call__(self, images: Any, return_tensors: str | None = None) -> Any:
            log["processor_calls"].append((images, return_tensors))
            return types.SimpleNamespace(pixel_values=FakeTensor(images))

        def batch_decode(self, generated: Any, skip_special_tokens: bool = True) -> list[str]:
            return self.tokenizer.batch_decode(
                generated,
                skip_special_tokens=skip_special_tokens,
            )

    class FakeBitImageProcessor:
        @classmethod
        def from_dict(cls, data: dict[str, Any]) -> FakeBitImageProcessor:
            log["image_processor_from_dict"].append(dict(data))
            return cls()

    class FakeAutoImageProcessor:
        @classmethod
        def from_pretrained(cls, path: str, **kwargs: Any) -> FakeAutoImageProcessor:
            log["auto_image_processor_calls"].append((path, kwargs))
            return cls()

    class FakeAutoTokenizer:
        @classmethod
        def from_pretrained(cls, path: str, **kwargs: Any) -> FakeTokenizer:
            log["tokenizer_load_calls"].append((path, kwargs))
            return FakeTokenizer()

    class FakeVisionEncoderDecoderModel:
        @classmethod
        def from_pretrained(cls, path: str, **kwargs: Any) -> FakeVisionEncoderDecoderModel:
            log["model_load_calls"].append((path, kwargs))
            return cls()

        def to(self, device: str) -> FakeVisionEncoderDecoderModel:
            log["model_to_calls"].append(device)
            return self

        def eval(self) -> FakeVisionEncoderDecoderModel:
            log["model_eval_calls"].append(True)
            return self

        def generate(self, pixel_values: FakeTensor) -> Any:
            log["generate_calls"].append(pixel_values)
            return types.SimpleNamespace(value=len(log["generate_calls"]))

    @contextmanager
    def no_grad() -> Any:
        log["no_grad_calls"].append(True)
        yield

    torch = types.SimpleNamespace(
        cuda=types.SimpleNamespace(is_available=lambda: cuda_available),
        no_grad=no_grad,
    )
    transformers = types.SimpleNamespace(
        TrOCRProcessor=FakeTrOCRProcessor,
        BitImageProcessor=FakeBitImageProcessor,
        AutoImageProcessor=FakeAutoImageProcessor,
        AutoTokenizer=FakeAutoTokenizer,
        VisionEncoderDecoderModel=FakeVisionEncoderDecoderModel,
    )
    return FakeMLModules(torch=torch, transformers=transformers, log=log)


def _write_processor_config(model_dir: Path, config: dict[str, Any]) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "processor_config.json").write_text(
        json.dumps(config),
        encoding="utf-8",
    )


def test_processor_custom_class_matches_model_card() -> None:
    class BaseProcessor:
        def __init__(self, image_processor: Any, tokenizer: Any) -> None:
            self.image_processor = image_processor
            self.tokenizer = tokenizer
            self.current_processor = image_processor
            self._in_target_context_manager = False

    custom = build_trocr_processor_custom(BaseProcessor)
    image_processor = object()
    tokenizer = object()
    processor = custom(image_processor, tokenizer)

    assert custom.__name__ == "TrOCRProcessorCustom"
    assert processor.image_processor is image_processor
    assert processor.tokenizer is tokenizer
    assert processor.current_processor is image_processor
    assert processor._in_target_context_manager is False  # noqa: SLF001
    assert processor.chat_template is None


def test_local_loading_uses_processor_config_and_no_remote_code(tmp_path: Path) -> None:
    _write_processor_config(tmp_path, REAL_PROCESSOR_CONFIG)
    modules = build_fake_modules(texts=["Первая строка", "Вторая строка"])
    recognizer = CyrillicHtrRecognizer(
        tmp_path,
        device="cpu",
        modules_provider=lambda: (modules.torch, modules.transformers),
    )

    assert recognizer.is_loaded is False
    assert modules.log["model_load_calls"] == []

    rgb_image = Image.new("RGB", (40, 12), "white")
    gray_image = Image.new("L", (40, 12), "gray")
    texts = recognizer.recognize([rgb_image, gray_image])

    assert texts == ["Первая строка", "Вторая строка"]
    assert recognizer.is_loaded is True
    assert len(modules.log["image_processor_from_dict"]) == 1
    image_config = modules.log["image_processor_from_dict"][0]
    assert image_config["size"] == {"height": 182, "width": 1022}
    assert image_config["image_processor_type"] == "BitImageProcessor"

    model_dir = str(tmp_path)
    assert modules.log["tokenizer_load_calls"] == [
        (model_dir, {"local_files_only": True, "trust_remote_code": False})
    ]
    assert modules.log["model_load_calls"] == [
        (model_dir, {"local_files_only": True, "trust_remote_code": False})
    ]
    assert modules.log["auto_image_processor_calls"] == []
    assert modules.log["model_to_calls"] == ["cpu"]
    assert modules.log["model_eval_calls"] == [True]
    assert modules.log["no_grad_calls"] == [True]

    processor_calls = modules.log["processor_calls"]
    assert len(processor_calls) == 2
    first_image, first_tensors = processor_calls[0]
    second_image, second_tensors = processor_calls[1]
    assert first_image is rgb_image
    assert second_image.mode == "RGB"
    assert first_tensors == "pt"
    assert second_tensors == "pt"

    generate_calls = modules.log["generate_calls"]
    assert len(generate_calls) == 2
    assert generate_calls[0].device == "cpu"
    assert generate_calls[1].device == "cpu"
    assert len(modules.log["decode_calls"]) == 2
    # Внутренний класс обработчика совпадает с карточкой модели.
    components = recognizer._components  # noqa: SLF001 - проверка тестового контракта
    assert components is not None
    assert type(components.processor).__name__ == "TrOCRProcessorCustom"


def test_components_load_once_across_recognize_calls(tmp_path: Path) -> None:
    _write_processor_config(tmp_path, REAL_PROCESSOR_CONFIG)
    modules = build_fake_modules(texts=["Раз", "Два"])
    recognizer = CyrillicHtrRecognizer(
        tmp_path,
        modules_provider=lambda: (modules.torch, modules.transformers),
    )
    image = Image.new("RGB", (20, 10), "white")

    assert recognizer.recognize([image]) == ["Раз"]
    assert recognizer.recognize([image]) == ["Два"]

    assert len(modules.log["tokenizer_load_calls"]) == 1
    assert len(modules.log["model_load_calls"]) == 1
    assert len(modules.log["model_to_calls"]) == 1
    assert len(modules.log["processor_calls"]) == 2
    assert recognizer.recognize([]) == []


def test_fallback_to_auto_image_processor_without_nested_config(tmp_path: Path) -> None:
    _write_processor_config(tmp_path, {"processor_class": "TrOCRProcessorCustom"})
    modules = build_fake_modules(texts=["Текст"])
    recognizer = CyrillicHtrRecognizer(
        tmp_path,
        modules_provider=lambda: (modules.torch, modules.transformers),
    )

    assert recognizer.recognize([Image.new("RGB", (20, 10))]) == ["Текст"]

    assert modules.log["image_processor_from_dict"] == []
    assert modules.log["auto_image_processor_calls"] == [
        (str(tmp_path), {"local_files_only": True, "trust_remote_code": False})
    ]


def test_cuda_device_is_used_when_available_and_falls_back_to_cpu(tmp_path: Path) -> None:
    _write_processor_config(tmp_path, REAL_PROCESSOR_CONFIG)
    image = Image.new("RGB", (20, 10))

    cuda_modules = build_fake_modules(texts=["GPU"], cuda_available=True)
    cuda_recognizer = CyrillicHtrRecognizer(
        tmp_path,
        device="cuda",
        modules_provider=lambda: (cuda_modules.torch, cuda_modules.transformers),
    )
    assert cuda_recognizer.recognize([image]) == ["GPU"]
    assert cuda_modules.log["model_to_calls"] == ["cuda"]
    pixel_values = cuda_modules.log["generate_calls"][0]
    assert pixel_values.device == "cuda"
    assert pixel_values.to_calls == ["cuda"]

    cpu_modules = build_fake_modules(texts=["CPU"], cuda_available=False)
    cpu_recognizer = CyrillicHtrRecognizer(
        tmp_path,
        device="cuda",
        modules_provider=lambda: (cpu_modules.torch, cpu_modules.transformers),
    )
    assert cpu_recognizer.recognize([image]) == ["CPU"]
    assert cpu_modules.log["model_to_calls"] == ["cpu"]
    assert cpu_modules.log["generate_calls"][0].device == "cpu"


def test_missing_directory_or_processor_config_gives_controlled_error(tmp_path: Path) -> None:
    modules = build_fake_modules()
    missing_dir = CyrillicHtrRecognizer(
        tmp_path / "missing",
        modules_provider=lambda: (modules.torch, modules.transformers),
    )
    with pytest.raises(CyrillicHtrError):
        missing_dir.recognize([Image.new("RGB", (10, 10))])

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    missing_config = CyrillicHtrRecognizer(
        empty_dir,
        modules_provider=lambda: (modules.torch, modules.transformers),
    )
    with pytest.raises(CyrillicHtrError):
        missing_config.recognize([Image.new("RGB", (10, 10))])

    assert modules.log["model_load_calls"] == []
    assert modules.log["tokenizer_load_calls"] == []


def test_corrupt_processor_config_gives_controlled_error(tmp_path: Path) -> None:
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "processor_config.json").write_text("{broken", encoding="utf-8")
    modules = build_fake_modules()
    recognizer = CyrillicHtrRecognizer(
        tmp_path,
        modules_provider=lambda: (modules.torch, modules.transformers),
    )
    with pytest.raises(CyrillicHtrError):
        recognizer.recognize([Image.new("RGB", (10, 10))])


def test_cyrillic_adapter_and_coreml_shim_have_no_eager_ml_imports() -> None:
    for module in (cyrillic_htr, __import__(
        "genealogy_htr.recognition.coreml_compat", fromlist=["x"]
    )):
        source = Path(module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        roots: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                roots.add(node.module.split(".")[0])
        assert roots.isdisjoint({"torch", "transformers", "kraken", "coremltools"})
