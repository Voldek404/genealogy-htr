# Genealogy HTR

**Русский** · [English](README.en.md) · [Руководство пользователя](docs/user-guide.md) · [Сборки Windows](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml)

**Genealogy HTR помогает расшифровывать метрические книги и другие архивные рукописи на кириллице.** Программа находит строки на скане и готовит черновик расшифровки. Оригинал и текст видны рядом, поэтому можно сразу сверить фамилии и даты, исправить ошибки и сохранить результат в TXT.

Приложение рассчитано на **Windows 11 x64**. Сканы и расшифровки остаются на вашем компьютере. Для первой загрузки моделей понадобится интернет и около **2,5 ГБ** свободного места. Дальше распознавание работает без сети.

## Где взять программу

Проект проходит тестирование. Установщик доступен в [сборках GitHub Actions](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml). Войдите в GitHub, откройте успешную сборку ветки `master` и в разделе **Artifacts** скачайте **GenealogyHTR-windows-x64-installer**. Распакуйте архив и запустите установщик. Отдельные публикации можно проверить в [Releases](https://github.com/Voldek404/genealogy-htr/releases).

Установщик собран автоматически. Установку на чистой Windows 11 и качество расшифровки реальных архивных страниц ещё предстоит проверить.

## Как расшифровать страницу

1. При первом запуске подтвердите загрузку моделей. Если отложили её, откройте меню **Модели → Загрузка моделей и каталог...**
2. Нажмите **Добавить файлы**. Подойдут JPEG, PNG, TIFF и PDF, в том числе многостраничные TIFF и PDF.
3. Выберите страницу, при необходимости поверните её и нажмите **Распознать**. После отмены можно продолжить работу с сохранёнными строками.
4. Сверьте текст справа со сканом и внесите правки. Программа автоматически сохраняет проект.
5. Нажмите **Сохранить TXT**. Можно выгрузить одну страницу, документ, весь проект или каждый документ отдельным файлом. Кодировка текста — UTF-8.

> **При работе с дореформенными записями** сверяйте написание с оригиналом. Модель может заменить `ѣ` на `е`, а `і` на `и`. Если программа не нашла строк, страница может получить статус «Готово» с пустым текстом.

## Как устроено распознавание

| Этап | Что делает программа |
|---|---|
| Подготовка страницы | Применяет поворот и находит строки с помощью [Kraken BLLA](src/genealogy_htr/recognition/kraken_segmenter.py). [Слой совместимости](src/genealogy_htr/recognition/coreml_compat.py) позволяет читать модель на Windows без установки `coremltools`. |
| Распознавание | [Сервис обработки](src/genealogy_htr/application/recognize_pages.py) сортирует строки в порядке чтения и вырезает их с отступом. [Распознаватель](src/genealogy_htr/recognition/cyrillic_htr.py) передаёт их пакетами модели `Kansallisarkisto/cyrillic-large-handwritten`. |
| Сохранение результата | Координаты строк, текст и ошибки сохраняются в проекте `.ghtr`. Если одна строка не распозналась, обработка остальных продолжается. |

Интерфейс написан на PySide6. Распознавание идёт в фоновом потоке. Программа использует NVIDIA GPU, когда в PyTorch доступна CUDA, иначе работает на CPU.

## Что проверено

- [Сборка Windows](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml) проходит тесты и статические проверки, собирает приложение и установщик.
- В стандартном наборе 229 тестов. Среди них есть проверки [отмены и продолжения работы](tests/gui/test_phase5_workers.py), [загрузки моделей](tests/unit/test_model_store.py) и [экспорта текста](tests/unit/test_export_text.py).
- [Отдельный тест с реальными моделями](tests/test_slow_models_smoke.py) прошёл на синтетическом скане на macOS. Он проверяет, что найдены строки и получен непустой текст. Долю ошибок в тексте он не измеряет.

[Подробный статус проверок](docs/status.md) · [Спецификация](SPEC.md) · [Версии и контрольные суммы моделей](models.toml)

## Для разработчиков

<details>
<summary><strong>Запуск из исходников с распознаванием на Windows</strong></summary>

Нужен Python 3.11 x64. Выполните команды в PowerShell из корня репозитория.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --no-deps -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
.\.venv\Scripts\python.exe -m pip install --no-deps kraken==7.1.1
.\.venv\Scripts\python.exe -m genealogy_htr
```

[requirements.lock](requirements.lock) фиксирует зависимости Windows. Kraken устанавливается отдельно для работы со встроенным слоем совместимости. Исходные ограничения версий перечислены в [requirements.in](requirements.in) и [pyproject.toml](pyproject.toml).

</details>

<details>
<summary><strong>Разработка и тесты без загрузки моделей</strong></summary>

В отдельном активированном окружении Python 3.11 установите зависимости для разработки. Этого достаточно для запуска интерфейса и обычных тестов. Для распознавания нужен ML-стек из предыдущего раздела.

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

</details>

<details>
<summary><strong>Сборка установщика Windows</strong></summary>

После установки зависимостей по `requirements.lock` и Kraken установите Inno Setup 6.3 или новее. Активируйте окружение и выполните команды из корня репозитория.

```powershell
python -m pip install pyinstaller==6.22.3
python tools\check_kraken_shim.py
pyinstaller --noconfirm --clean packaging\pyinstaller.spec
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

Приложение появится в `dist\GenealogyHTR`, установщик — в `dist\installer`. Веса моделей загружаются отдельно. Файлы сборки: `packaging/pyinstaller.spec` и `packaging/installer.iss`. Полная последовательность проверок и сборки приведена в [конфигурации Windows CI](.github/workflows/windows-build.yml).

</details>

<details>
<summary><strong>Сборка на macOS</strong></summary>

На macOS собирается бандл `dist/GenealogyHTR.app` с помощью того же `packaging/pyinstaller.spec`. Нужны macOS 11+ (проверено на macOS 15 arm64), Python 3.11 и PyInstaller 6.22.3.

```bash
packaging/build_macos.sh
```

Скрипт устанавливает `.[dev,ml]`, `kraken==7.1.1` без `coremltools` и PyInstaller, запускает проверки и собирает `.app`. Флаги: `--no-ml` для сборки без ML-зависимостей, `--skip-install` и `--skip-tests` для повторной сборки.

```bash
open dist/GenealogyHTR.app
```

Веса моделей в `.app` не входят и загружаются при первом запуске в `~/.local/share/GenealogyHTR/models`. Локальная сборка подписывается ad-hoc; для распространения на другие Mac нужно нотариальное подписание.

</details>

<details>
<summary><strong>Хранение проектов, журналов и моделей</strong></summary>

На Windows каталог данных по умолчанию — `%LOCALAPPDATA%\GenealogyHTR`. На других платформах используется `~/.local/share/GenealogyHTR`. Для локальных тестов можно задать `GENEALOGY_HTR_DATA_DIR`.

| Путь | Содержимое |
|---|---|
| `projects/current.ghtr` | Текущий проект, распознанный текст, правки и состояние страниц |
| `projects/working/` | Рабочие изображения страниц |
| `models/` | Модели, если пользователь не выбрал другой каталог |
| `logs/genealogy-htr.log` | Диагностика с путями к файлам, без изображений и расшифровок |

При загрузке [хранилище моделей](src/genealogy_htr/infrastructure/model_store.py) сверяет размер и SHA-256 каждого файла со значениями из `models.toml`. При повторной попытке уже проверенные файлы скачивать заново не нужно.

</details>
