# Разработка и сборка Genealogy HTR

Основное описание приложения и сценарий пользователя находятся в [README.md](../README.md) и [руководстве пользователя](user-guide.md).

## Требования

- Windows 11 x64 - целевая платформа;
- Python 3.11 - для запуска из исходников и сборки;
- macOS 11+ - для локальной сборки `.app` (проверено на macOS 15 arm64);
- около 2,5 ГБ свободного места для моделей распознавания;
- для сборки установщика Windows: PyInstaller 6.22.3 и Inno Setup 6.3+.

Файлы зависимостей:

- [`pyproject.toml`](../pyproject.toml) - основные зависимости, dev-инструменты (`.[dev]`) и ML-стек (`.[ml]`);
- [`requirements.in`](../requirements.in) - прямые зависимости для генерации Windows-lock;
- [`requirements.lock`](../requirements.lock) - закреплённый набор версий для Windows 11 x64 / Python 3.11; `kraken==7.1.1` и PyInstaller ставятся отдельными шагами, а `coremltools` намеренно исключён.

## Запуск из исходников с распознаванием на Windows

Нужен Python 3.11 x64. Выполните команды в PowerShell из корня репозитория.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --no-deps -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
.\.venv\Scripts\python.exe -m pip install --no-deps kraken==7.1.1
.\.venv\Scripts\python.exe -m genealogy_htr
```

[requirements.lock](../requirements.lock) фиксирует зависимости Windows. Kraken устанавливается отдельно для работы со встроенным слоем совместимости. Исходные ограничения версий перечислены в [requirements.in](../requirements.in) и [pyproject.toml](../pyproject.toml).

## Установка ML-зависимостей для разработки

Обычная установка для разработки и тестов не требует тяжёлых ML-пакетов:

```bash
pip install -e ".[dev]"
```

Для реального распознавания установите ML-стек и Kraken отдельно:

```bash
pip install -e ".[dev,ml]"
pip install --no-deps kraken==7.1.1
```

Kraken не ставится обычным pip-resolve из-за `coremltools`, у которого нет Windows-колёс. Перед импортом Kraken регистрируется совместимый слой `recognition/coreml_compat.py` с минимальными вендорными CoreML protobuf-схемами чтения `.mlmodel`. Модели загружаются только из закреплённых revision по HTTPS и хранятся локально, поэтому при наличии файлов сетевые запросы не выполняются.

## Разработка и тесты без загрузки моделей

В отдельном активированном окружении Python 3.11 установите зависимости для разработки. Этого достаточно для запуска интерфейса и обычных тестов.

```shell
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check .
mypy
git diff --check
```

Чтобы отдельно проверить реальные модели, в окружении с ML-зависимостями укажите путь к разрешённому для тестирования скану и каталог загруженных моделей.

```powershell
$env:GENEALOGY_HTR_SLOW_TEST_IMAGE = "C:\HTR\scan.png"
$env:GENEALOGY_HTR_SLOW_MODELS_DIR = "$env:LOCALAPPDATA\GenealogyHTR\models"
python -m pytest -m slow tests/test_slow_models_smoke.py
```

В текущем окружении тест пройден на синтетическом скане с локально скачанными закреплёнными моделями; реальный архивный скан не использовался.

## Сборка на macOS

На macOS собирается бандл `dist/GenealogyHTR.app` с помощью того же `packaging/pyinstaller.spec`. Нужны macOS 11+, Python 3.11 и PyInstaller 6.22.3; сборка идёт под архитектуру установленного Python (arm64 на Apple Silicon).

Полная сборка с ML-стеком одной командой:

```bash
packaging/build_macos.sh
```

Скрипт создаёт или использует `.venv`, устанавливает `.[dev,ml]`, `kraken==7.1.1` с `--no-deps` и PyInstaller 6.22.3, запускает `pytest`, `ruff`, `mypy` и `git diff --check`, затем собирает `dist/GenealogyHTR.app`.

Полезные варианты:

```bash
packaging/build_macos.sh --no-ml          # быстрая сборка без ML-зависимостей
packaging/build_macos.sh --skip-install   # использовать уже установленное окружение
packaging/build_macos.sh --skip-tests     # пропустить проверки перед сборкой
VENV=.venv-macos packaging/build_macos.sh # отдельное виртуальное окружение
```

Запуск собранного приложения:

```bash
open dist/GenealogyHTR.app
```

Headless-проверка запуска бандла:

```bash
GENEALOGY_HTR_DATA_DIR="$(mktemp -d)" QT_QPA_PLATFORM=offscreen dist/GenealogyHTR.app/Contents/MacOS/GenealogyHTR
```

Модели в `.app` не входят: при первом запуске приложение скачает их в `~/.local/share/GenealogyHTR/models` (или выбранный каталог). Локальная сборка подписывается ad-hoc; для переноса на другой Mac без предупреждений Gatekeeper нужно нотариальное подписание, которое в проект не входит. На macOS 15 arm64 проверены обе сборки: `--no-ml` и полная с ML-стеком (`dist/GenealogyHTR.app` около 1,0 ГБ, headless-запуск прошёл, `models.toml` внутри, веса моделей не включены).

## Сборка установщика Windows

После установки зависимостей по `requirements.lock` и Kraken установите Inno Setup 6.3 или новее. Активируйте окружение и выполните команды из корня репозитория.

```powershell
python -m pip install pyinstaller==6.22.3
python tools\check_kraken_shim.py
pyinstaller --noconfirm --clean packaging\pyinstaller.spec
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

Приложение появится в `dist\GenealogyHTR`, установщик - в `dist\installer`. Веса моделей загружаются отдельно. Файлы сборки: [packaging/pyinstaller.spec](../packaging/pyinstaller.spec) и [packaging/installer.iss](../packaging/installer.iss). Полная последовательность проверок и сборки приведена в [конфигурации Windows CI](../.github/workflows/windows-build.yml).

Workflow `.github/workflows/windows-build.yml` запускается на `push`, `pull_request` и `workflow_dispatch`: ставит Python 3.11 x64 и зависимости по lock, проверяет отсутствие `coremltools`, запускает `pytest`, `ruff`, `mypy`, `git diff --check`, проверяет загрузку закреплённого `blla.mlmodel` через CoreML shim, собирает onedir и установщик и выгружает артефакты.

## Хранение проектов, журналов и моделей

На Windows каталог данных по умолчанию - `%LOCALAPPDATA%\GenealogyHTR`. На других платформах используется `~/.local/share/GenealogyHTR`. Для локальных тестов можно задать `GENEALOGY_HTR_DATA_DIR`.

| Путь | Содержимое |
|---|---|
| `projects/current.ghtr` | Текущий проект, распознанный текст, правки и состояние страниц |
| `projects/working/` | Рабочие изображения страниц |
| `models/` | Модели, если пользователь не выбрал другой каталог |
| `logs/genealogy-htr.log` | Диагностика с путями к файлам, без изображений и расшифровок |

При загрузке [хранилище моделей](../src/genealogy_htr/infrastructure/model_store.py) сверяет размер и SHA-256 каждого файла со значениями из [models.toml](../models.toml). При повторной попытке уже проверенные файлы скачивать заново не нужно.
