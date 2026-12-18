# Genealogy HTR

[Русский](README.md) · **English** · [Windows builds](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml) · [Verification status](docs/status.md)

<p align="center">
  <a href="https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml"><img src="https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml/badge.svg?branch=master" alt="Windows build status"></a>
  <img src="https://img.shields.io/badge/Python-3.11-2A2119?style=flat-square&logo=python&logoColor=F6EEDF" alt="Python 3.11">
  <img src="https://img.shields.io/badge/PySide6-6.12-2A2119?style=flat-square&logo=qt&logoColor=F6EEDF" alt="PySide6 6.12">
  <img src="https://img.shields.io/badge/PyTorch-2.14-9E3D2F?style=flat-square&logo=pytorch&logoColor=white" alt="PyTorch 2.14">
  <img src="https://img.shields.io/badge/Transformers-4.46.3-9E3D2F?style=flat-square&logo=huggingface&logoColor=FFD21E" alt="Transformers 4.46.3">
  <img src="https://img.shields.io/badge/Kraken-7.1.1-6F5C48?style=flat-square" alt="Kraken 7.1.1">
  <img src="https://img.shields.io/badge/Pillow-12.3-6F5C48?style=flat-square" alt="Pillow 12.3">
  <img src="https://img.shields.io/badge/PyMuPDF-1.28-6F5C48?style=flat-square" alt="PyMuPDF 1.28">
  <img src="https://img.shields.io/badge/Windows-11%20x64-2A2119?style=flat-square&logo=windows11&logoColor=white" alt="Windows 11 x64">
  <img src="https://img.shields.io/badge/macOS-build%20from%20source-6F5C48?style=flat-square&logo=apple&logoColor=white" alt="macOS build from source">
</p>

<p align="center">
  <img src="./assets/readme/hero.en.svg" width="100%" alt="Genealogy HTR - local transcription of Cyrillic parish registers and old manuscripts into editable text next to the scan">
</p>

**Genealogy HTR** is a local desktop app for transcribing parish registers, archival manuscripts, and old books written in Cyrillic. It detects text lines on a scan and prepares a draft transcript next to the original page, so names, dates, and errors can be checked and corrected side by side.

Scans and transcripts stay on your computer. Recognition works offline after the first model download.

## What is verified

- **Windows build**: GitHub Actions runs 229 tests and static checks, builds `GenealogyHTR.exe`, and produces the installer.
- **Real models**: a separate slow smoke test on a synthetic scan on macOS passed: Kraken BLLA found lines and `cyrillic-large-handwritten` returned non-empty text. The test does not measure character error rate.
- **macOS build**: `dist/GenealogyHTR.app` with the full ML stack was built and launched locally on macOS 15 arm64.
- Clean Windows 11 installation and accuracy on real archival pages have not been validated yet.

Detailed requirements matrix and external limitations: [docs/status.md](docs/status.md).

## Where to get the app

For **Windows 11 x64**, the installer is built automatically. Open the [Windows build workflow](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml), select a successful `master` run, and download the **GenealogyHTR-windows-x64-installer** artifact. Unpack the archive and run the installer. Administrator rights are not required, and source files are never modified.

For **macOS**, there is no ready-made installer yet. Build the app from source with one command (macOS 11+, Python 3.11):

```bash
packaging/build_macos.sh
open dist/GenealogyHTR.app
```

The first model download needs internet access and about **2.5 GB** of free space. Models are stored in `%LOCALAPPDATA%\GenealogyHTR\models` on Windows or `~/.local/share/GenealogyHTR/models` on other platforms.

## Transcribing a page

1. On first launch, confirm the model download. If you postpone it, open **Модели → Загрузка моделей и каталог...**.
2. Click **Добавить файлы** and choose JPEG, PNG, TIFF, or PDF files, including multi-page TIFF and PDF.
3. Select a page, rotate it if needed, and click **Распознать**. After cancelling, completed lines are kept so you can resume later.
4. Check the text against the scan and edit it on the right. The project is saved automatically and restored after restart.
5. Click **Сохранить TXT** to export one page, one document, the entire project, or each document separately as UTF-8 text.

The interface is in Russian. The [user guide](docs/user-guide.md) lists the exact button labels for each step.

> **Old orthography warning.** Check spelling against the original. The model may normalize `ѣ` to `е` and `і` to `и`. If no lines are found, a page may receive the Done status with empty text.

## How recognition works

<p align="center">
  <img src="./assets/readme/workflow.en.svg" width="100%" alt="Workflow diagram: scan or PDF, Kraken BLLA line detection, Cyrillic handwriting recognition, manual editing, and UTF-8 TXT export">
</p>

| Stage | What the app does |
|---|---|
| Page preparation | Applies page rotation and detects lines with [Kraken BLLA](src/genealogy_htr/recognition/kraken_segmenter.py). A [compatibility layer](src/genealogy_htr/recognition/coreml_compat.py) lets Kraken read the model on Windows without `coremltools`. |
| Recognition | The [recognition service](src/genealogy_htr/application/recognize_pages.py) sorts lines in reading order and crops them with padding. The [recognizer](src/genealogy_htr/recognition/cyrillic_htr.py) processes them in batches with [Kansallisarkisto's Cyrillic handwriting model](https://huggingface.co/Kansallisarkisto/cyrillic-large-handwritten). |
| Saving results | Line coordinates, text, and per-line errors are stored in the `.ghtr` project. A failed line does not stop the remaining lines. |

The interface is built with PySide6. Recognition runs in a background thread. The app uses an NVIDIA GPU when CUDA is available in PyTorch and otherwise runs on CPU.

## What it can do

- reads scans and multi-page PDFs, including Cyrillic filenames and long Windows paths;
- shows the page with zoom and rotation next to an editable transcript;
- saves the `.ghtr` project automatically and restores it after restart;
- supports cancelling recognition without losing already completed text;
- exports a page, a document, the whole project, or each document as UTF-8 TXT;
- keeps a local log with paths and error codes, without images or recognized text.

## For developers

- Dependencies: `pyproject.toml`, `requirements.in`, and the pinned Windows `requirements.lock`; install Kraken separately with `pip install --no-deps kraken==7.1.1`, and `coremltools` is not needed on Windows.
- Run from source and tests: `python -m pip install -e ".[dev]"` and `python -m pytest -q`.
- **macOS build:** `packaging/build_macos.sh` produces `dist/GenealogyHTR.app`.
- **Windows build:** `packaging/pyinstaller.spec` and `packaging/installer.iss`.
- Full ML installation, build, and verification instructions (in Russian): [docs/development.md](docs/development.md).

[User guide](docs/user-guide.md) · [Verification status](docs/status.md) · [Specification](SPEC.md) · [Models and checksums](models.toml)
