# Genealogy HTR

**Русский** · [English](README.en.md) · [Руководство пользователя](docs/user-guide.md) · [Статус проверок](docs/status.md) · [Сборки Windows](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml)

<p align="center">
  <a href="https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml"><img src="https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml/badge.svg?branch=master" alt="Статус сборки Windows"></a>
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
  <img src="./assets/readme/hero.svg" width="100%" alt="Genealogy HTR - локальная расшифровка метрических книг и старых рукописей на кириллице в редактируемый текст рядом со сканом">
</p>

**Genealogy HTR** помогает расшифровывать метрические книги, архивные рукописи и старые книги на кириллице. Приложение находит строки на скане и готовит черновик текста, а оригинал и расшифровку показывает рядом, чтобы можно было сверить фамилии, даты и сразу исправить ошибки.

Сканы и расшифровки остаются на вашем компьютере. После первой загрузки моделей распознавание работает без сети.

## Что уже проверено

- **Windows-сборка** в GitHub Actions проходит 229 тестов и статические проверки, собирает `GenealogyHTR.exe` и установщик.
- **Реальные модели** прошли отдельный smoke-тест на синтетическом скане на macOS: Kraken BLLA нашла строки, модель `cyrillic-large-handwritten` вернула непустой текст. Долю ошибок в тексте этот тест не измеряет.
- **Сборка на macOS** проверена локально на macOS 15 arm64: `dist/GenealogyHTR.app` с ML-стеком собирается и запускается.
- Установка на чистую Windows 11 и качество распознавания реальных архивных страниц ещё не проверялись.

Подробная матрица требований и внешних ограничений: [docs/status.md](docs/status.md).

## Где взять программу

Для **Windows 11 x64** установщик собирается автоматически. Откройте [сборки GitHub Actions](https://github.com/Voldek404/genealogy-htr/actions/workflows/windows-build.yml), выберите успешный запуск ветки `master` и в разделе **Artifacts** скачайте **GenealogyHTR-windows-x64-installer**. Распакуйте архив и запустите установщик. Права администратора не нужны, исходные файлы документов не изменяются.

Для **macOS** готового установщика пока нет. Приложение собирается из исходников одной командой (macOS 11+, Python 3.11):

```bash
packaging/build_macos.sh
open dist/GenealogyHTR.app
```

Для первой загрузки моделей понадобится интернет и около **2,5 ГБ** свободного места. Модели хранятся в `%LOCALAPPDATA%\GenealogyHTR\models` на Windows или в `~/.local/share/GenealogyHTR/models` на других платформах.

## Как расшифровать страницу

1. При первом запуске подтвердите загрузку моделей. Если отложили её, откройте меню **Модели → Загрузка моделей и каталог...**
2. Нажмите **Добавить файлы**. Подойдут JPEG, PNG, TIFF и PDF, в том числе многостраничные TIFF и PDF.
3. Выберите страницу, при необходимости поверните её и нажмите **Распознать**. После отмены можно продолжить работу с уже сохранёнными строками.
4. Сверьте текст справа со сканом и внесите правки. Программа автоматически сохраняет проект и восстанавливает его после перезапуска.
5. Нажмите **Сохранить TXT**. Можно выгрузить одну страницу, документ, весь проект или каждый документ отдельным файлом в UTF-8.

> **При работе с дореформенными записями** сверяйте написание с оригиналом. Модель может заменить `ѣ` на `е`, а `і` на `и`. Если программа не нашла строк, страница может получить статус «Готово» с пустым текстом.

## Как устроено распознавание

<p align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="Схема обработки: скан или PDF, поиск строк Kraken BLLA, распознавание кириллической модели, ручная правка и экспорт UTF-8 TXT">
</p>

| Этап | Что делает программа |
|---|---|
| Подготовка страницы | Применяет поворот и находит строки с помощью [Kraken BLLA](src/genealogy_htr/recognition/kraken_segmenter.py). [Слой совместимости](src/genealogy_htr/recognition/coreml_compat.py) позволяет читать модель на Windows без установки `coremltools`. |
| Распознавание | [Сервис обработки](src/genealogy_htr/application/recognize_pages.py) сортирует строки в порядке чтения и вырезает их с отступом. [Распознаватель](src/genealogy_htr/recognition/cyrillic_htr.py) передаёт их пакетами модели `Kansallisarkisto/cyrillic-large-handwritten`. |
| Сохранение результата | Координаты строк, текст и ошибки сохраняются в проекте `.ghtr`. Если одна строка не распозналась, обработка остальных продолжается. |

Интерфейс написан на PySide6. Распознавание идёт в фоновом потоке. Программа использует NVIDIA GPU, когда в PyTorch доступна CUDA, иначе работает на CPU.

## Что умеет

- читает сканы и многостраничные PDF, поддерживает кириллические имена и длинные пути Windows;
- показывает страницу с масштабом и поворотом и редактируемую расшифровку рядом;
- сохраняет проект `.ghtr` автоматически и восстанавливает его после перезапуска;
- поддерживает отмену обработки без потери уже готового текста;
- экспортирует одну страницу, документ, весь проект или каждый документ отдельно в UTF-8 TXT;
- пишет локальный журнал с путями и кодами ошибок, но без изображений и распознанного текста.

## Для разработчиков

- Зависимости: `pyproject.toml`, `requirements.in` и закреплённый Windows-lock `requirements.lock`; `kraken==7.1.1` ставится отдельно командой `pip install --no-deps kraken==7.1.1`, а `coremltools` на Windows не нужен.
- Запуск из исходников и тесты: `python -m pip install -e ".[dev]"` и `python -m pytest -q`.
- **Сборка на macOS:** `packaging/build_macos.sh` создаёт `dist/GenealogyHTR.app`.
- **Сборка Windows:** `packaging/pyinstaller.spec` и `packaging/installer.iss`.
- Полные инструкции по установке ML-стека, сборке и проверкам: [docs/development.md](docs/development.md).

[Руководство пользователя](docs/user-guide.md) · [Статус проверок](docs/status.md) · [Спецификация](SPEC.md) · [Версии и контрольные суммы моделей](models.toml)
