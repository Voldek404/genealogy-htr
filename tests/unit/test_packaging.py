"""Проверки согласованности упаковочных файлов, lock и документации."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _read(relative_path: str) -> str:
    return (PROJECT_ROOT / relative_path).read_text(encoding="utf-8-sig")


def test_windows_lock_is_fully_pinned_and_excludes_coremltools_and_kraken() -> None:
    content = _read("requirements.lock")
    pins: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        assert "==" in line, f"Незакреплённая зависимость: {line}"
        assert " @ " not in line and "git+" not in line
        name, version = line.split("==", 1)
        normalized = re.sub(r"[-_.]+", "-", name).lower()
        assert normalized not in pins, f"Дубликат зависимости: {name}"
        pins[normalized] = version

    expected = {
        "transformers": "4.46.3",
        "huggingface-hub": "0.26.5",
        "safetensors": "0.7.0",
        "click": "8.2.1",
        "colorama": "0.4.6",
        "torch": "2.14.0",
        "torchvision": "0.29.2",
        "pillow": "12.3.0",
        "pymupdf": "1.28.2",
        "pyside6": "6.12.1",
        "protobuf": "7.37.0",
    }
    for package, version in expected.items():
        assert pins.get(package) == version, package

    assert "coremltools" not in pins
    assert "kraken" not in pins
    assert "pyinstaller" not in pins
    assert "macholib" not in pins
    assert "pefile" not in pins
    assert "genealogy-htr" not in pins
    assert "requirements.in" in content
    assert "Windows-only" in content or "colorama" in content


def test_requirements_in_matches_pyproject_direct_dependencies() -> None:
    pyproject = tomllib.loads(_read("pyproject.toml"))
    requirements_in = [
        line.strip()
        for line in _read("requirements.in").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    project = pyproject["project"]
    direct = list(project["dependencies"])
    optional = project["optional-dependencies"]
    direct.extend(optional["dev"])
    direct.extend(optional["ml"])

    for dependency in direct:
        assert dependency in requirements_in, dependency
    assert "colorama==0.4.6" in requirements_in


def test_pyinstaller_spec_is_onedir_windowed_with_models_catalog_and_shim() -> None:
    spec = _read("packaging/pyinstaller.spec")

    assert "models.toml" in spec
    assert "console=False" in spec
    assert "exclude_binaries=True" in spec
    assert "COLLECT(" in spec
    assert "name=\"GenealogyHTR\"" in spec
    assert "genealogy_htr.recognition._coreml_proto.Model_pb2" in spec
    assert "collect_submodules(" in spec
    assert "copy_metadata(" in spec
    assert 'copy_metadata("kraken")' in spec
    assert 'copy_metadata("transformers")' in spec
    assert 'copy_metadata("huggingface-hub")' in spec
    assert "\"kraken\"," in spec
    assert "excludes=[" in spec
    assert "\"pytest\"" in spec
    assert "\"tests\"" in spec
    assert 'EXCLUDED_MODEL_SUFFIXES = {".mlmodel", ".safetensors"}' in spec
    assert "blla.mlmodel" not in spec


def test_macos_build_script_and_app_bundle_configuration() -> None:
    spec = _read("packaging/pyinstaller.spec")
    script = _read("packaging/build_macos.sh")

    assert "import sys" in spec
    assert 'sys.platform == "darwin"' in spec
    assert "BUNDLE(" in spec
    assert 'name="GenealogyHTR.app"' in spec
    assert "CFBundleDisplayName" in spec
    assert "NSHighResolutionCapable" in spec
    assert "EXCLUDED_MODEL_SUFFIXES" in spec

    assert script.startswith("#!/usr/bin/env bash")
    for marker in (
        "packaging/build_macos.sh",
        "PyInstaller",
        "packaging/pyinstaller.spec",
        "dist/GenealogyHTR.app",
        "pyinstaller==6.22.3",
        "kraken==7.1.1",
        ".[dev,ml]",
        "--no-ml",
        "--skip-install",
        "--skip-tests",
    ):
        assert marker in script, marker


def test_installer_uses_per_user_install_and_safe_uninstall_model_prompt() -> None:
    installer = _read("packaging/installer.iss")

    assert "PrivilegesRequired=lowest" in installer
    assert "DefaultDirName={localappdata}\\Programs\\GenealogyHTR" in installer
    assert "Name: \"{group}\\{#MyAppName}\"" in installer
    assert "Tasks: desktopicon" in installer
    assert "Flags: unchecked" in installer
    assert "CurUninstallStepChanged" in installer
    assert "MB_YESNO or MB_DEFBUTTON2" in installer
    assert "DefaultModelsDirectory" in installer
    assert "{localappdata}\\GenealogyHTR\\models" in installer
    assert "DelTree(DefaultModelsDirectory()" in installer
    assert "DelTree(ExpandConstant('{localappdata}\\GenealogyHTR')" not in installer
    assert "projects" not in installer.lower().split("[code]", 1)[1]
    assert "Source: \"..\\dist\\GenealogyHTR\\*\"" in installer


def test_windows_workflow_runs_checks_shim_build_and_installer() -> None:
    workflow = _read(".github/workflows/windows-build.yml")

    for marker in (
        "push:",
        "pull_request:",
        "workflow_dispatch:",
        "windows-latest",
        "python-version: \"3.11\"",
        "architecture: x64",
        "QT_QPA_PLATFORM: offscreen",
        "requirements.lock",
        "kraken==7.1.1",
        "pyinstaller==6.22.3",
        "coremltools",
        "pytest -q",
        "ruff check .",
        "mypy",
        "git diff --check",
        "tools/check_kraken_shim.py",
        "packaging/pyinstaller.spec",
        "packaging\\installer.iss",
        "ISCC.exe",
        "actions/upload-artifact@v4",
    ):
        assert marker in workflow, marker

    assert "pip install --no-deps kraken==7.1.1" in workflow
    assert "python -m pip install --no-deps -r requirements.lock" in workflow
    assert "python -m pip install --no-deps --no-build-isolation -e ." in workflow


def test_kraken_shim_check_script_uses_pinned_store_and_no_coremltools() -> None:
    script = _read("tools/check_kraken_shim.py")

    assert "find_spec(\"coremltools\")" in script
    assert "install_coreml_compat()" in script
    assert "store.ensure_ready(keys=(\"segmenter\",))" in script
    assert "load_kraken_segmentation_model(model_path)" in script


def test_documentation_covers_build_usage_and_honest_status() -> None:
    readme = _read("README.md")
    user_guide = _read("docs/user-guide.md")
    status = _read("docs/status.md")

    for marker in (
        "requirements.lock",
        "pip install --no-deps kraken==7.1.1",
        "packaging/pyinstaller.spec",
        "packaging/installer.iss",
        "packaging/build_macos.sh",
        "Сборка на macOS",
        "dist/GenealogyHTR.app",
        "coremltools",
    ):
        assert marker in readme, marker

    for marker in (
        "Установка и первый запуск",
        "Добавление документов",
        "Просмотр страницы и поворот",
        "Распознавание текста",
        "Ручная правка текста",
        "Автосохранение и восстановление",
        "Экспорт TXT",
        "ѣ",
        "і",
        "что делать при ошибках",
    ):
        assert marker in user_guide, marker

    for marker in (
        "SPEC.md",
        "Внешние ограничения",
        "Windows 11",
        "не проверен",
    ):
        assert marker in status, marker
