# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir-спецификация Genealogy HTR для Windows 11 x64 и macOS.

Сборка:
    pyinstaller --noconfirm --clean packaging/pyinstaller.spec

На Windows получается onedir-каталог dist/GenealogyHTR с GenealogyHTR.exe.
На macOS дополнительно собирается бандл dist/GenealogyHTR.app.
Модели в бандл не включаются: models.toml описывает закреплённые источники,
а веса загружаются при первом запуске в пользовательский каталог.
ML-модули подключаются только если они установлены в среде сборки.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

project_root = Path(SPECPATH).resolve().parent
src_dir = project_root / "src"

datas: list[tuple[str, str]] = [(str(project_root / "models.toml"), ".")]
binaries: list[tuple[str, str]] = []

# Вендорные protobuf-схемы CoreML импортируются динамически в coreml_compat.py.
hiddenimports: list[str] = [
    "genealogy_htr.recognition._coreml_proto.CustomModel_pb2",
    "genealogy_htr.recognition._coreml_proto.DataStructures_pb2",
    "genealogy_htr.recognition._coreml_proto.FeatureTypes_pb2",
    "genealogy_htr.recognition._coreml_proto.Model_pb2",
    "genealogy_htr.recognition._coreml_proto.NeuralNetwork_pb2",
    "genealogy_htr.recognition._coreml_proto.Parameters_pb2",
    "PIL.Image",
    "PIL.ImageOps",
    "pymupdf",
    "fitz",
    "google.protobuf",
]


def _available(package: str) -> bool:
    """Проверяет наличие пакета в среде сборки без его импорта."""
    try:
        return importlib.util.find_spec(package) is not None
    except (ImportError, ValueError):
        return False


for package in ("PIL", "pymupdf", "fitz"):
    if _available(package):
        hiddenimports.append(package)

# Ленивые импорты ML-адаптеров. Хуки PyInstaller для torch/torchvision/transformers
# подключаются, только когда соответствующий модуль попадает в граф импортов.
for package in (
    "torch",
    "torchvision",
    "transformers",
    "tokenizers",
    "safetensors",
    "huggingface_hub",
    "kraken",
):
    if _available(package):
        hiddenimports.append(package)

if _available("transformers"):
    hiddenimports += collect_submodules(
        "transformers",
        filter=lambda name: ".tests" not in name,
    )

EXCLUDED_MODEL_SUFFIXES = {".mlmodel", ".safetensors"}

if _available("kraken"):
    hiddenimports += collect_submodules(
        "kraken",
        filter=lambda name: ".tests" not in name,
    )
    datas += [
        (src, dest)
        for src, dest in collect_data_files("kraken")
        if Path(src).suffix.lower() not in EXCLUDED_MODEL_SUFFIXES
    ]
    # Kraken 7.1.1 ищет загрузчики .mlmodel через importlib.metadata entry_points
    # (группа kraken.loaders). Без .dist-info в бандле они пусты, и загрузка
    # закреплённой модели сегментации падает.
    datas += copy_metadata("kraken")

if _available("huggingface_hub"):
    hiddenimports += collect_submodules(
        "huggingface_hub",
        filter=lambda name: ".tests" not in name,
    )
    datas += copy_metadata("huggingface-hub")

if _available("transformers"):
    datas += copy_metadata("transformers")

if _available("torch"):
    datas += copy_metadata("torch")

if _available("torchvision"):
    datas += copy_metadata("torchvision")

if _available("safetensors"):
    hiddenimports += collect_submodules("safetensors")
    datas += copy_metadata("safetensors")

if _available("tokenizers"):
    hiddenimports += collect_submodules("tokenizers")
    datas += copy_metadata("tokenizers")

a = Analysis(
    [str(src_dir / "genealogy_htr" / "__main__.py")],
    pathex=[str(src_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "iniconfig",
        "ruff",
        "mypy",
        "mypy_extensions",
        "tests",
        "tkinter",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="GenealogyHTR",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="GenealogyHTR",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="GenealogyHTR.app",
        icon=None,
        bundle_identifier="ru.genealogyhtr.app",
        version="0.1.0",
        info_plist={
            "CFBundleDisplayName": "Genealogy HTR",
            "CFBundleName": "Genealogy HTR",
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "0.1.0",
            "NSHighResolutionCapable": True,
        },
    )
