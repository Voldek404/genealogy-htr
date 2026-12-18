"""Тесты Windows-совместимого слоя coremltools без установленного coremltools."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from google.protobuf.message import DecodeError

from genealogy_htr.recognition.coreml_compat import (
    SHIM_MARKER,
    install_coreml_compat,
)


def _write_minimal_model(path: Path) -> None:
    from coremltools.proto import Model_pb2

    spec = Model_pb2.Model()
    spec.specificationVersion = 2
    spec.description.metadata.shortDescription = "minimal test model"
    spec.description.metadata.userDefined["kraken_meta"] = json.dumps(
        {"model_type": "segmentation", "vgsl": "[1,48,0,1 Cr{C_0}3,3,8]"}
    )
    spec.description.metadata.userDefined["vgsl"] = "[1,48,0,1 Cr{C_0}3,3,8]"
    layer = spec.neuralNetwork.layers.add()
    layer.name = "Gn_1"
    layer.input.append("input")
    layer.output.append("output")
    layer.custom.className = "groupnorm"
    layer.custom.parameters["in_channels"].intValue = 2
    layer.custom.weights.add().floatValue.extend([1.5, 2.5])
    layer.custom.weights.add().floatValue.extend([0.25, 0.75])
    path.write_bytes(spec.SerializeToString())


def test_install_registers_minimal_coremltools_and_is_idempotent() -> None:
    assert install_coreml_compat() is True
    assert install_coreml_compat() is True

    import coremltools
    from coremltools.models import MLModel, datatypes
    from coremltools.models.neural_network import NeuralNetworkBuilder
    from coremltools.proto import Model_pb2, NeuralNetwork_pb2

    assert getattr(coremltools, SHIM_MARKER, False) is True
    assert callable(MLModel)
    assert callable(NeuralNetworkBuilder)
    assert hasattr(datatypes, "Array")
    assert hasattr(Model_pb2, "Model")
    assert hasattr(NeuralNetwork_pb2, "CustomLayerParams")


def test_mlmodel_reads_metadata_spec_and_layers(tmp_path: Path) -> None:
    install_coreml_compat()
    from coremltools.models import MLModel

    model_path = tmp_path / "blla.mlmodel"
    _write_minimal_model(model_path)

    model = MLModel(model_path)

    metadata = model.user_defined_metadata
    assert "kraken_meta" in metadata
    assert metadata["vgsl"] == "[1,48,0,1 Cr{C_0}3,3,8]"
    assert json.loads(metadata.get("kraken_meta", "{}"))["model_type"] == "segmentation"
    assert model.short_description == "minimal test model"

    spec = model.get_spec()
    assert spec.specificationVersion == 2
    layers = spec.neuralNetwork.layers
    assert len(layers) == 1
    layer = layers[0]
    assert layer.name == "Gn_1"
    assert layer.WhichOneof("layer") == "custom"
    assert layer.custom.className == "groupnorm"
    assert layer.custom.parameters["in_channels"].intValue == 2
    assert list(layer.custom.weights[0].floatValue) == [1.5, 2.5]
    assert list(layer.custom.weights[1].floatValue) == [0.25, 0.75]


def test_mlmodel_metadata_proxy_mutation_and_save_roundtrip(tmp_path: Path) -> None:
    install_coreml_compat()
    from coremltools.models import MLModel

    model_path = tmp_path / "model.mlmodel"
    _write_minimal_model(model_path)
    model = MLModel(str(model_path))

    model.user_defined_metadata["codec"] = "[]"
    assert model.get_spec().description.metadata.userDefined["codec"] == "[]"
    del model.user_defined_metadata["vgsl"]
    assert "vgsl" not in model.user_defined_metadata
    assert model.user_defined_metadata.get("missing", "fallback") == "fallback"
    assert set(model.user_defined_metadata.keys()) == {"kraken_meta", "codec"}
    assert len(model.user_defined_metadata) == 2

    saved_path = tmp_path / "saved.mlmodel"
    model.save(saved_path)
    reloaded = MLModel(saved_path)
    assert reloaded.user_defined_metadata["codec"] == "[]"
    assert reloaded.short_description == "minimal test model"


def test_mlmodel_rejects_missing_empty_and_corrupt_files(tmp_path: Path) -> None:
    install_coreml_compat()
    from coremltools.models import MLModel

    with pytest.raises(TypeError):
        MLModel(tmp_path / "missing.mlmodel")

    empty_path = tmp_path / "empty.mlmodel"
    empty_path.write_bytes(b"")
    with pytest.raises(DecodeError):
        MLModel(empty_path)

    corrupt_path = tmp_path / "corrupt.mlmodel"
    corrupt_path.write_bytes(b"\xff\xff\xff\xff")
    with pytest.raises(DecodeError):
        MLModel(corrupt_path)


def test_datatypes_and_builder_produce_model_spec() -> None:
    install_coreml_compat()
    from coremltools.models import datatypes
    from coremltools.models.neural_network import NeuralNetworkBuilder
    from coremltools.proto import Model_pb2

    array = datatypes.Array(1, 3, 32, 32)
    assert array.shape == (1, 3, 32, 32)
    builder = NeuralNetworkBuilder(
        [("input", datatypes.Array(1, 3, 32, 32))],
        [("output", datatypes.Array(1, 4))],
    )
    assert isinstance(builder.spec, Model_pb2.Model)
    assert builder.spec.description.input[0].name == "input"
    assert list(builder.spec.description.input[0].type.multiArrayType.shape) == [1, 3, 32, 32]
    assert builder.spec.description.output[0].name == "output"


def test_mlmodel_accepts_spec_object_directly() -> None:
    install_coreml_compat()
    from coremltools.models import MLModel
    from coremltools.proto import Model_pb2

    spec = Model_pb2.Model()
    spec.description.metadata.userDefined["vgsl"] = "spec"
    model = MLModel(spec)
    assert model.user_defined_metadata["vgsl"] == "spec"
    assert model.get_spec() is spec
