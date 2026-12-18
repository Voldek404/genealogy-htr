#!/usr/bin/env bash
# Сборка Genealogy HTR на macOS в dist/GenealogyHTR.app.
#
# Использование:
#   packaging/build_macos.sh [--with-ml | --no-ml] [--skip-install] [--skip-tests]
#
# По умолчанию устанавливает ML-стек (torch/transformers и Kraken без coremltools)
# в .venv или указанный через VENV каталог, запускает проверки и собирает .app.
# --no-ml собирает только интерфейс и базовые функции без ML-зависимостей.
# --skip-install пропускает pip install, --skip-tests пропускает pytest/ruff/mypy.
set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Ошибка: скрипт предназначен для macOS." >&2
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

WITH_ML=1
SKIP_INSTALL=0
SKIP_TESTS=0

for arg in "$@"; do
  case "$arg" in
    --with-ml) WITH_ML=1 ;;
    --no-ml) WITH_ML=0 ;;
    --skip-install) SKIP_INSTALL=1 ;;
    --skip-tests) SKIP_TESTS=1 ;;
    -h|--help)
      sed -n '2,13p' "$0"
      exit 0
      ;;
    *)
      echo "Неизвестный аргумент: $arg" >&2
      exit 2
      ;;
  esac
done

VENV="${VENV:-.venv}"
PYTHON="${PYTHON:-python3.11}"
PY="$VENV/bin/python"

if [[ ! -x "$PY" ]]; then
  "$PYTHON" -m venv "$VENV"
fi

if [[ "$SKIP_INSTALL" -eq 0 ]]; then
  "$PY" -m pip install --upgrade pip
  if [[ "$WITH_ML" -eq 1 ]]; then
    "$PY" -m pip install -e ".[dev,ml]"
    "$PY" -m pip install --no-deps kraken==7.1.1
  else
    "$PY" -m pip install -e ".[dev]"
  fi
  "$PY" -m pip install pyinstaller==6.22.3
fi

if [[ "$SKIP_TESTS" -eq 0 ]]; then
  "$PY" -m pytest -q
  "$PY" -m ruff check .
  "$PY" -m mypy
  git diff --check
fi

"$PY" -m PyInstaller --noconfirm --clean packaging/pyinstaller.spec

APP="$ROOT_DIR/dist/GenealogyHTR.app"
if [[ ! -x "$APP/Contents/MacOS/GenealogyHTR" ]]; then
  echo "Ошибка: $APP не собран." >&2
  exit 1
fi

echo "Готово: $APP"
echo "Запуск: open \"$APP\""
echo "Проверка без окна: GENEALOGY_HTR_DATA_DIR=\"\$(mktemp -d)\" QT_QPA_PLATFORM=offscreen \"$APP/Contents/MacOS/GenealogyHTR\""
