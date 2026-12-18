"""Совместимый с Windows минимальный слой ``coremltools`` для Kraken.

Kraken 7.1.1 импортирует ``coremltools`` при загрузке legacy ``.mlmodel``
моделей (BLLA), хотя на Windows ``coremltools`` недоступен. Этот модуль
регистрирует минимальные модули и классы ``coremltools``, которых Kraken
касается при чтении ``.mlmodel``: ``MLModel``, ``datatypes``,
``NeuralNetworkBuilder`` и protobuf-схемы ``Model_pb2`` / ``NeuralNetwork_pb2``.

Регистрация выполняется только если настоящий ``coremltools`` не установлен,
и идемпотентна. Тяжёлые зависимости здесь не импортируются; protobuf-схемы
загружаются лениво при вызове :func:`install_coreml_compat`.
"""

from __future__ import annotations

import os
import sys
import types
from collections.abc import Iterator, MutableMapping
from pathlib import Path
from typing import Any

from genealogy_htr.platform_paths import extended_length_path

SHIM_MARKER = "__genealogy_htr_coreml_shim__"

_COREML_PROTO_MODULES = (
    "DataStructures_pb2",
    "FeatureTypes_pb2",
    "Parameters_pb2",
    "NeuralNetwork_pb2",
    "CustomModel_pb2",
    "Model_pb2",
)


class CoremlCompatError(RuntimeError):
    """Не удалось подготовить совместимый слой coremltools."""


def _proto_modules() -> dict[str, types.ModuleType]:
    """Лениво загружает вендорные protobuf-модули CoreML."""
    try:
        from genealogy_htr.recognition import _coreml_proto
        from genealogy_htr.recognition._coreml_proto import (
            CustomModel_pb2,
            DataStructures_pb2,
            FeatureTypes_pb2,
            Model_pb2,
            NeuralNetwork_pb2,
            Parameters_pb2,
        )
    except ImportError as exc:  # обычно отсутствует runtime protobuf
        raise CoremlCompatError(
            "Для чтения моделей Kraken на Windows нужен пакет protobuf."
        ) from exc
    del _coreml_proto
    return {
        "DataStructures_pb2": DataStructures_pb2,
        "FeatureTypes_pb2": FeatureTypes_pb2,
        "Parameters_pb2": Parameters_pb2,
        "NeuralNetwork_pb2": NeuralNetwork_pb2,
        "CustomModel_pb2": CustomModel_pb2,
        "Model_pb2": Model_pb2,
    }


def _make_metadata_proxy(mapping: Any) -> MutableMapping[str, str]:
    """Обёртка над protobuf map ``userDefined`` с интерфейсом словаря."""

    class _UserDefinedMetadata(MutableMapping[str, str]):
        def __getitem__(self, key: str) -> str:
            return str(mapping[key])

        def __setitem__(self, key: str, value: str) -> None:
            mapping[key] = str(value)

        def __delitem__(self, key: str) -> None:
            del mapping[key]

        def __iter__(self) -> Iterator[str]:
            return iter(mapping.keys())

        def __len__(self) -> int:
            return len(mapping)

        def __contains__(self, key: object) -> bool:
            return isinstance(key, str) and key in mapping

        def get(self, key: str, default: Any = None) -> Any:
            if key in mapping:
                return str(mapping[key])
            return default

    return _UserDefinedMetadata()


def _build_models_modules(protos: dict[str, types.ModuleType]) -> dict[str, types.ModuleType]:
    """Создаёт модули ``coremltools.models`` и ``coremltools.models.neural_network``."""
    Model_pb2 = protos["Model_pb2"]

    class Array:
        """Минимальный аналог ``coremltools.models.datatypes.Array``."""

        def __init__(self, *shape: int) -> None:
            self.shape = tuple(int(value) for value in shape)

        def __repr__(self) -> str:
            return f"Array{self.shape}"

    class MLModel:
        """Читает и сохраняет CoreML ``Model`` protobuf без coremltools."""

        def __init__(self, model: Any) -> None:
            self._spec = self._load_spec(model)

        @staticmethod
        def _load_spec(model: Any) -> Any:
            if isinstance(model, (str, os.PathLike)):
                path = Path(model)
                try:
                    data = extended_length_path(path).read_bytes()
                except OSError as exc:
                    raise TypeError(f"Could not read CoreML model {path}: {exc}") from exc
                if not data:
                    from google.protobuf.message import DecodeError

                    raise DecodeError(f"Empty CoreML model file {path}")
                spec = Model_pb2.Model()
                spec.ParseFromString(data)
                return spec
            if isinstance(model, Model_pb2.Model):
                return model
            if hasattr(model, "spec") and isinstance(model.spec, Model_pb2.Model):
                return model.spec
            raise TypeError(f"Unsupported CoreML model source: {type(model).__name__}")

        @property
        def user_defined_metadata(self) -> MutableMapping[str, str]:
            return _make_metadata_proxy(self._spec.description.metadata.userDefined)

        @property
        def short_description(self) -> str:
            return str(self._spec.description.metadata.shortDescription)

        @short_description.setter
        def short_description(self, value: str) -> None:
            self._spec.description.metadata.shortDescription = str(value)

        def get_spec(self) -> Any:
            return self._spec

        def save(self, path: Any) -> None:
            target = extended_length_path(Path(path))
            target.write_bytes(self._spec.SerializeToString())

    class NeuralNetworkBuilder:
        """Минимальная заглушка builder'а: хранит ``spec`` для совместимости импорта.

        Приложение только читает готовые ``.mlmodel``; сериализация новых
        моделей Kraken в MVP не выполняется.
        """

        def __init__(self, inputs: Any, outputs: Any, *args: Any, **kwargs: Any) -> None:
            del args, kwargs
            spec = Model_pb2.Model()
            spec.specificationVersion = 1
            for name, shape in inputs or ():
                feature = spec.description.input.add()
                feature.name = str(name)
                if hasattr(shape, "shape"):
                    feature.type.multiArrayType.shape.extend(shape.shape)
            for name, shape in outputs or ():
                feature = spec.description.output.add()
                feature.name = str(name)
                if hasattr(shape, "shape"):
                    feature.type.multiArrayType.shape.extend(shape.shape)
            self._spec = spec

        @property
        def spec(self) -> Any:
            return self._spec

    datatypes_module = types.ModuleType("coremltools.models.datatypes")
    datatypes_module.Array = Array  # type: ignore[attr-defined]
    datatypes_module.__all__ = ["Array"]  # type: ignore[attr-defined]

    neural_network_module = types.ModuleType("coremltools.models.neural_network")
    neural_network_module.NeuralNetworkBuilder = NeuralNetworkBuilder  # type: ignore[attr-defined]
    neural_network_module.__all__ = ["NeuralNetworkBuilder"]  # type: ignore[attr-defined]

    models_module = types.ModuleType("coremltools.models")
    models_module.MLModel = MLModel  # type: ignore[attr-defined]
    models_module.datatypes = datatypes_module  # type: ignore[attr-defined]
    models_module.neural_network = neural_network_module  # type: ignore[attr-defined]

    return {
        "coremltools.models": models_module,
        "coremltools.models.datatypes": datatypes_module,
        "coremltools.models.neural_network": neural_network_module,
    }


def _register(module_name: str, module: types.ModuleType) -> None:
    sys.modules[module_name] = module


def install_coreml_compat(*, protos: dict[str, types.ModuleType] | None = None) -> bool:
    """Регистрирует минимальный ``coremltools`` до импорта Kraken.

    Возвращает ``True``, если установлен совместимый слой, и ``False``, если
    уже доступен настоящий ``coremltools``. Повторный вызов идемпотентен.
    """
    existing = sys.modules.get("coremltools")
    if existing is not None:
        return bool(getattr(existing, SHIM_MARKER, False))

    # Не подменяем установленный настоящий coremltools (например, на macOS).
    try:
        import importlib.util

        real_spec = importlib.util.find_spec("coremltools")
    except (ImportError, ValueError):
        real_spec = None
    if real_spec is not None:
        return False

    proto_modules = protos if protos is not None else _proto_modules()

    coremltools = types.ModuleType("coremltools")
    setattr(coremltools, SHIM_MARKER, True)
    coremltools.__all__ = ["models", "proto"]  # type: ignore[attr-defined]
    proto_package = types.ModuleType("coremltools.proto")
    proto_package.__path__ = []  # type: ignore[attr-defined]

    _register("coremltools", coremltools)
    _register("coremltools.proto", proto_package)
    coremltools.proto = proto_package  # type: ignore[attr-defined]

    for name, module in _build_models_modules(proto_modules).items():
        _register(name, module)
    coremltools.models = sys.modules["coremltools.models"]  # type: ignore[attr-defined]

    for module_name in _COREML_PROTO_MODULES:
        module = proto_modules[module_name]
        public_name = f"coremltools.proto.{module_name}"
        _register(public_name, module)
        setattr(proto_package, module_name, module)

    return True
