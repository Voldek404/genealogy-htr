"""Тесты точки запуска приложения."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
import time
from pathlib import Path


def test_main_module_is_importable() -> None:
    module = importlib.import_module("genealogy_htr.__main__")

    assert callable(module.main)


def test_headless_startup_creates_data_directories_without_traceback(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["GENEALOGY_HTR_DATA_DIR"] = str(data_dir)
    src_path = Path(__file__).resolve().parents[2] / "src"
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        f"{src_path}{os.pathsep}{existing_pythonpath}"
        if existing_pythonpath
        else str(src_path)
    )

    process = subprocess.Popen(
        [sys.executable, "-m", "genealogy_htr"],
        cwd=str(tmp_path),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    started = False
    alive_after_start = False
    stdout = ""
    stderr = ""
    try:
        deadline = time.monotonic() + 20.0
        log_path = data_dir / "logs" / "genealogy-htr.log"
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            if log_path.exists() and (data_dir / "projects").is_dir():
                started = True
                break
            time.sleep(0.1)
        time.sleep(0.3)
        alive_after_start = started and process.poll() is None
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            stdout, stderr = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate(timeout=5)

    assert started, f"Приложение не создало каталоги данных: stderr={stderr!r}"
    assert alive_after_start, (
        f"Приложение завершилось сразу после запуска: stdout={stdout!r} stderr={stderr!r}"
    )
    assert (data_dir / "projects" / "working").is_dir()
    assert (data_dir / "models").is_dir()
    assert (data_dir / "logs").is_dir()
    assert "Traceback" not in stderr
