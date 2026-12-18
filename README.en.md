# Genealogy HTR

[Русский](README.md) · **English** · [Windows build](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml)

Genealogy HTR is a Windows desktop app for transcribing handwritten Cyrillic records. Open a parish register, compare the scan with an editable transcript, and save the corrected text as a UTF-8 file.

**Documents stay on your computer.** The first model download is about 2.5 GB. Once the models are installed, recognition works offline.

## Working with a record

1. Import a JPEG, PNG, TIFF, or PDF. Rotate the page if needed.
2. Run recognition. If you stop a long job, the app keeps completed lines so you can resume later.
3. Check names, dates, and place names against the scan. The model may transcribe `ѣ` as `е` and `і` as `и`.
4. Export a page, a document, or the entire project as plain text.

The interface is in Russian. The [user guide](docs/user-guide.md) lists the exact button labels for each step.

## How recognition works

| Stage | Implementation |
|---|---|
| Page layout | [Kraken BLLA](src/genealogy_htr/recognition/kraken_segmenter.py) locates text lines. A [compatibility layer](src/genealogy_htr/recognition/coreml_compat.py) lets Kraken read the model on Windows without installing `coremltools`. |
| Transcription | The [recognition service](src/genealogy_htr/application/recognize_pages.py) sorts and crops lines. The [recognizer](src/genealogy_htr/recognition/cyrillic_htr.py) processes them in batches with [Kansallisarkisto’s Cyrillic handwriting model](https://huggingface.co/Kansallisarkisto/cyrillic-large-handwritten). |
| Model storage | The [model store](src/genealogy_htr/infrastructure/model_store.py) checks downloads against the sizes and SHA-256 hashes in the [model catalog](models.toml). |

## Build and validation

The app targets Windows 11 x64 and uses Python 3.11 and PySide6. [Windows CI](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml) runs the tests, static checks, PyInstaller build, and installer build. On macOS, `packaging/build_macos.sh` builds `dist/GenealogyHTR.app` locally with the same `packaging/pyinstaller.spec`.

The 229 standard tests cover application behavior, including [cancellation and recovery](tests/gui/test_phase5_workers.py) and [model downloads](tests/unit/test_model_store.py). A separate [smoke test](tests/test_slow_models_smoke.py) checks that the real models find lines and return text. It passed on a synthetic scan. Accuracy on historical records and installation on a clean Windows 11 machine still need validation.

[Setup and build instructions](README.md) · [Verification checklist](docs/status.md) · [Releases](https://github.com/Voldek404/genealogy-htr/releases)
