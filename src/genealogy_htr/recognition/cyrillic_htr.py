"""Адаптер распознавания строк на модели ``Kansallisarkisto/cyrillic-large-handwritten``.

Модель — ``VisionEncoderDecoderModel`` (TrOCR-подобная архитектура) с
дореформенным кириллическим почерком. Загрузка выполняется только из
локального каталога (``local_files_only=True``) и всегда с
``trust_remote_code=False``. ``torch`` и ``transformers`` импортируются лениво.

В карточке модели указан локальный класс ``TrOCRProcessorCustom`` и
``processor_config.json`` без отдельного ``preprocessor_config.json``, поэтому
обработчик изображений собирается из вложенного блока ``image_processor``.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from genealogy_htr.platform_paths import extended_length_path

if TYPE_CHECKING:
    from PIL import Image

logger = logging.getLogger(__name__)

PROCESSOR_CONFIG_NAME = "processor_config.json"
DEFAULT_IMAGE_PROCESSOR_CLASS = "BitImageProcessor"


class CyrillicHtrError(RuntimeError):
    """Контролируемая ошибка загрузки или применения модели распознавания."""


@dataclass(frozen=True, slots=True)
class _LoadedComponents:
    torch: Any
    processor: Any
    model: Any
    device: str


def normalize_device_kind(device_kind: str | None) -> str:
    """Приводит выбор устройства к ``cpu`` или ``cuda``."""
    return "cuda" if device_kind == "cuda" else "cpu"


def default_ml_modules_provider() -> tuple[Any, Any]:
    """Лениво импортирует ``torch`` и ``transformers``."""
    try:
        import torch
        import transformers
    except Exception as exc:  # noqa: BLE001 - отсутствие ML-стека даёт контролируемую ошибку
        raise CyrillicHtrError(
            "Не удалось импортировать PyTorch и Transformers для распознавания."
        ) from exc
    return torch, transformers


def build_trocr_processor_custom(base_processor: type) -> type:
    """Создаёт локальный класс из карточки модели без загрузки удалённого кода.

    В ``transformers==4.46.3`` ``TrOCRProcessor.__call__`` обращается к
    ``_in_target_context_manager``, который инициализирует базовый
    ``TrOCRProcessor.__init__``. Поэтому локальный подкласс вызывает
    ``super().__init__`` вместо копирования неполного ``__init__`` из карточки.
    """

    class TrOCRProcessorCustom(base_processor):  # type: ignore[misc, valid-type]
        def __init__(self, image_processor: Any, tokenizer: Any) -> None:
            super().__init__(image_processor, tokenizer)
            self.chat_template = None

    return TrOCRProcessorCustom


def read_processor_config(model_dir: Path) -> dict[str, Any]:
    """Читает локальный ``processor_config.json`` закреплённой модели."""
    path = Path(model_dir) / PROCESSOR_CONFIG_NAME
    try:
        raw = extended_length_path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise CyrillicHtrError("Не найден локальный конфигурационный файл модели.") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CyrillicHtrError("Файл настроек обработчика модели повреждён.") from exc
    if not isinstance(data, dict):
        raise CyrillicHtrError("Файл настроек обработчика модели имеет неверный формат.")
    return data


def _load_image_processor(
    transformers: Any,
    model_dir: Path,
    processor_config: dict[str, Any],
) -> Any:
    nested = processor_config.get("image_processor")
    if isinstance(nested, dict) and nested:
        config = dict(nested)
        class_name = str(config.get("image_processor_type", DEFAULT_IMAGE_PROCESSOR_CLASS))
        processor_class = getattr(transformers, class_name, None)
        if processor_class is None:
            processor_class = getattr(
                transformers, DEFAULT_IMAGE_PROCESSOR_CLASS, None
            )
        if processor_class is None or not hasattr(processor_class, "from_dict"):
            raise CyrillicHtrError(
                "Не удалось создать обработчик изображений строк из локального конфига."
            )
        return processor_class.from_dict(config)

    auto_image_processor = getattr(transformers, "AutoImageProcessor", None)
    if auto_image_processor is None:
        raise CyrillicHtrError(
            "Не найден обработчик изображений строк для закреплённой модели."
        )
    try:
        return auto_image_processor.from_pretrained(
            str(extended_length_path(model_dir)),
            local_files_only=True,
            trust_remote_code=False,
        )
    except Exception as exc:  # noqa: BLE001 - ошибка загрузки остаётся контролируемой
        raise CyrillicHtrError(
            "Не удалось загрузить обработчик изображений строк из локального каталога."
        ) from exc


def _to_rgb(image: Any) -> Any:
    mode = getattr(image, "mode", None)
    convert = getattr(image, "convert", None)
    if isinstance(mode, str) and mode != "RGB" and callable(convert):
        return convert("RGB")
    return image


class CyrillicHtrRecognizer:
    """``TextRecognizer`` на локальной модели ``cyrillic-large-handwritten``.

    Компоненты модели загружаются один раз при первом распознавании. Строки
    обрабатываются по одной, чтобы не переполнять память на CPU.
    """

    def __init__(
        self,
        model_dir: Path,
        *,
        device: str = "cpu",
        modules_provider: Callable[[], tuple[Any, Any]] | None = None,
    ) -> None:
        self._model_dir = Path(model_dir)
        self._device_kind = normalize_device_kind(device)
        self._modules_provider = modules_provider or default_ml_modules_provider
        self._components: _LoadedComponents | None = None

    @property
    def model_dir(self) -> Path:
        """Локальный каталог файлов закреплённой модели."""
        return self._model_dir

    @property
    def device_kind(self) -> str:
        """Выбранное устройство: ``cpu`` или ``cuda``."""
        return self._device_kind

    @property
    def is_loaded(self) -> bool:
        """Загружены ли модель и обработчик в текущем экземпляре."""
        return self._components is not None

    def _resolve_device(self, torch: Any) -> str:
        if self._device_kind != "cuda":
            return "cpu"
        try:
            cuda = getattr(torch, "cuda", None)
            available = getattr(cuda, "is_available", None)
            if callable(available) and bool(available()):
                return "cuda"
        except Exception:  # noqa: BLE001 - отсутствие CUDA не ошибка, откат на CPU
            return "cpu"
        return "cpu"

    def _load_components(self) -> _LoadedComponents:
        if self._components is not None:
            return self._components
        if not extended_length_path(self._model_dir).is_dir():
            raise CyrillicHtrError("Каталог локальной модели распознавания не найден.")
        torch, transformers = self._modules_provider()
        processor_config = read_processor_config(self._model_dir)
        image_processor = _load_image_processor(
            transformers, self._model_dir, processor_config
        )
        local_model_path = str(extended_length_path(self._model_dir))

        try:
            tokenizer = transformers.AutoTokenizer.from_pretrained(
                local_model_path,
                local_files_only=True,
                trust_remote_code=False,
            )
        except Exception as exc:  # noqa: BLE001 - ошибка загрузки токенизатора
            raise CyrillicHtrError(
                "Не удалось загрузить токенизатор модели распознавания."
            ) from exc

        base_processor = getattr(transformers, "TrOCRProcessor", None)
        if not isinstance(base_processor, type):
            raise CyrillicHtrError("Используемая версия Transformers не содержит TrOCRProcessor.")
        processor_class = build_trocr_processor_custom(base_processor)
        processor = processor_class(image_processor, tokenizer)

        try:
            model = transformers.VisionEncoderDecoderModel.from_pretrained(
                local_model_path,
                local_files_only=True,
                trust_remote_code=False,
            )
        except Exception as exc:  # noqa: BLE001 - ошибка загрузки весов модели
            raise CyrillicHtrError(
                "Не удалось загрузить модель распознавания из локального каталога."
            ) from exc

        device = self._resolve_device(torch)
        try:
            model.to(device)
            model.eval()
        except Exception as exc:  # noqa: BLE001 - ошибка размещения на устройстве
            raise CyrillicHtrError("Не удалось подготовить модель распознавания.") from exc

        self._components = _LoadedComponents(
            torch=torch,
            processor=processor,
            model=model,
            device=device,
        )
        return self._components

    def recognize(self, line_images: list[Image.Image]) -> list[str]:
        """Распознаёт каждую строку отдельно и возвращает список текстов."""
        if not line_images:
            return []
        components = self._load_components()
        torch = components.torch
        processor = components.processor
        model = components.model
        results: list[str] = []
        try:
            no_grad = torch.no_grad()
        except Exception as exc:  # noqa: BLE001
            raise CyrillicHtrError("Не удалось выполнить распознавание строк.") from exc
        with no_grad:
            for image in line_images:
                prepared = _to_rgb(image)
                inputs = processor(prepared, return_tensors="pt")
                pixel_values = (
                    inputs["pixel_values"]
                    if isinstance(inputs, dict)
                    else getattr(inputs, "pixel_values", inputs)
                )
                if hasattr(pixel_values, "to"):
                    pixel_values = pixel_values.to(components.device)
                generated_ids = model.generate(pixel_values)
                texts = processor.batch_decode(generated_ids, skip_special_tokens=True)
                if texts:
                    first = texts[0]
                    results.append(first if isinstance(first, str) else str(first))
                else:
                    results.append("")
        return results
