# Статус реализации MVP Genealogy HTR

Документ сверяет `SPEC.md` (версия 1.0 MVP) с фактическим кодом, тестами и внешними ограничениями.
Статус «проверено» означает, что соответствующий сценарий выполнен автоматическим тестом или проверкой в текущем окружении.
Реальные модели, чистая Windows 11 VM, Windows-установщик и GitHub Actions в текущем окружении не проверялись и перечислены в разделе внешних ограничений.

## Матрица требований

| Раздел SPEC.md | Статус | Реализация | Проверка |
|---|---|---|---|
| §3.1 Границы MVP | Реализовано | Основной сценарий: импорт, просмотр, распознавание, правка, автосохранение, экспорт TXT | `tests/integration/test_import_documents.py`, `tests/gui/test_phase4_recognition.py` |
| §3.2 Вне MVP | Соблюдено | Облако, аккаунты, обучение, дерево, извлечение сущностей, перевод, телеметрия не добавлялись | Проверка состава пакетов и зависимостей |
| §4.1 Сегментация Kraken BLLA | Реализовано; на macOS проверены реальная загрузка Kraken 7.1.1 через shim и инференс на синтетическом изображении; на Windows не проверено | `recognition/segmenter.py`, `recognition/kraken_segmenter.py`, `recognition/coreml_compat.py` с вендорными protobuf-схемами | `tests/unit/test_kraken_segmenter.py`, `tests/unit/test_coreml_compat.py`; реальная загрузка `blla.mlmodel` без `coremltools` и вызов `find_lines` проверены одноразово в текущем окружении |
| §4.2 Распознавание cyrillic-large-handwritten | Реализовано; на macOS проверены загрузка адаптера на реальных конфигах и токенизаторе с крошечной локальной моделью; полные веса и реальный скан не проверялись | `recognition/recognizer.py`, `recognition/cyrillic_htr.py`, локальный `TrOCRProcessorCustom`, `local_files_only=True`, `trust_remote_code=False` | `tests/unit/test_cyrillic_htr.py`; mocked-тесты, сборка процессора и вызов `recognize` с `transformers==4.46.3` без загрузки весов 2,44 ГБ |
| §4.3 Предупреждение о нормализации `ѣ`/`і` | Реализовано и проверено | `ui/main_window.py`, `infrastructure/app_settings.py`, подсказка в `ui/transcription_editor.py` | `tests/gui/test_phase4_recognition.py`, `tests/unit/test_app_settings.py` |
| §4.4 Последовательность обработки | Реализовано и проверено на подставных адаптерах | `application/recognize_pages.py`, `infrastructure/image_preprocessing.py`: поворот один раз, сортировка строк, отступ 8 px, пакеты строк, сборка текста | `tests/unit/test_recognize_pages.py`, `tests/unit/test_image_preprocessing.py` |
| §5.1 Главное окно и пять областей | Реализовано и проверено headless | `ui/main_window.py`, `ui/page_viewer.py` с видимыми кнопками масштаба и поворота, `ui/transcription_editor.py`, `ui/thumbnails.py`; минимальный текст 14 px | `tests/gui/test_phase1_ui.py`, `tests/gui/test_main_window.py` |
| §5.1 Масштаб Windows 100/125/150% | Не проверялось визуально | Qt-интерфейс без фиксированных пиксельных размеров окна; шрифт 14 px | Требуется ручная проверка на Windows 11 |
| §5.2 Статусы страниц | Реализовано и проверено | `domain/page.py`, `application/project_session.py`, `application/recognize_pages.py`, `ui/main_window.py` | `tests/unit/test_domain_models.py`, `tests/unit/test_recognize_pages.py` |
| §5.3 Первый запуск и каталог моделей | Реализовано; реальная HTTPS-загрузка `blla.mlmodel` и малых файлов распознавателя проверена, полная загрузка 2,44 ГБ и Windows-сеть не проверены | `ui/first_run.py`, `ui/workers.py`, `infrastructure/model_store.py`, `infrastructure/app_paths.py` | `tests/gui/test_phase6_first_run.py`, `tests/unit/test_model_store.py` с подставным загрузчиком; реальное совпадение размера и SHA-256 малых файлов проверено одноразово |
| §6.1 Импорт документов | Реализовано и проверено | `application/import_documents.py`, `infrastructure/image_reader.py`, `infrastructure/pdf_reader.py`, `infrastructure/import_service.py` | `tests/integration/test_import_documents.py` |
| §6.2 Рабочий проект `.ghtr` | Реализовано и проверено | `infrastructure/project_repository.py`, `application/save_project.py`, атомарная запись, автосохранение, восстановление | `tests/unit/test_project_repository.py`, `tests/unit/test_save_project.py`, `tests/gui/test_phase2_project.py` |
| §6.3 Экспорт TXT | Реализовано и проверено | `application/export_text.py`, `infrastructure/text_writer.py`, кнопки экспорта в `ui/main_window.py` | `tests/unit/test_export_text.py`, `tests/gui/test_phase3_export.py` |
| §7 Производительность и worker-задачи | Реализовано и проверено на подставных операциях | `ui/workers.py`, `application/recognize_pages.py`, `application/device.py`, `infrastructure/device_probe.py` | `tests/gui/test_phase5_workers.py`, `tests/unit/test_phase5_workers.py` |
| §8 Архитектура и контракты | Реализовано и проверено | `domain/`, `application/`, `recognition/`, `infrastructure/`, `ui/`; протоколы `PageSegmenter`, `TextRecognizer`, `ProjectRepository`, `ImagePreprocessor` | `tests/unit/test_architecture.py` |
| §9 Ошибки и восстановление | Реализовано и проверено на контролируемых сценариях | Безопасные сообщения, ротационный журнал, обработка ошибок импорта, проекта, моделей, страниц, строк и TXT | `tests/unit/test_export_text.py`, `tests/unit/test_model_store.py`, `tests/gui/test_phase5_workers.py` |
| §10 Конфиденциальность и безопасность | Реализовано и проверено | Локальная обработка, отсутствие телеметрии, HTTPS-загрузка по закреплённым revision, лог без текста и изображений | `tests/unit/test_model_store.py`, `tests/unit/test_app_paths.py`, тесты логирования |
| §11.1 Обязательные автоматические тесты | Реализовано и проверено | Все перечисленные сценарии покрыты тестами, включая headless E2E на подставных адаптерах | `pytest -q` (обычный запуск без `slow`) |
| §11.2 Медленный smoke-тест моделей | Реализовано; фактически не запускался | `tests/test_slow_models_smoke.py` с маркером `slow`, исключён из обычного запуска | Без ML-стека, моделей и скана тест пропускается |
| §12 Сборка PyInstaller onedir | Файлы готовы; Windows-сборка не проверена | `packaging/pyinstaller.spec` | Smoke-сборка onedir на macOS без ML-стека прошла, `models.toml` включён, бинарник запускался headless 4 с; Windows CI не запускался |
| §12 Установщик Inno Setup | Файлы готовы; установщик не собирался | `packaging/installer.iss` | Проверка текста и согласованности тестом; Inno Setup и Windows VM недоступны |
| §12 CI | Workflow готов; не запускался | `.github/workflows/windows-build.yml` | Локальная проверка содержимого и синтаксиса; remote/runner отсутствует |
| §12 Lock-файл Windows | Кросс-резолв готов; установка на Windows не проверена | `requirements.lock` без `coremltools` и `kraken`, Kraken ставится `--no-deps` | `tests/unit/test_packaging.py`; установка и импорт ожидают Windows CI |
| §13 Критерии приёмки на чистой Windows 11 x64 | Не проверено полностью | Сценарий покрыт headless E2E на подставных моделях; установщик и реальные модели требуют Windows VM | Внешнее ограничение |
| §14 Порядок реализации | Реализовано по фазам 1-7; финальная сверка выполнена | Код, тесты, упаковочные файлы и документация в репозитории | Локальные проверки `pytest`, `ruff`, `mypy`, `git diff --check` |

## Внешние ограничения и непроверенное

- Реальная установка `requirements.lock` на Windows 11 x64, импорт `kraken==7.1.1` без `coremltools` и загрузка `blla.mlmodel` через shim на Windows не проверены в текущем окружении; на macOS загрузка Kraken 7.1.1 без `coremltools`, чтение реального `blla.mlmodel` и запуск инференса на синтетическом изображении проверены. Windows-проверку выполняет Windows CI или чистая Windows VM.
- Реальные веса `cyrillic-large-handwritten` (`model.safetensors`, около 2,44 ГБ) не загружались и полный инференс на архивном скане не запускался; медленный smoke-тест `tests/test_slow_models_smoke.py` без моделей и скана пропускается. На macOS проверены реальные `config.json`, `processor_config.json`, `tokenizer.json`, загрузка адаптера с `transformers==4.46.3`, `local_files_only=True` и вызов `recognize` на крошечной локально созданной модели `VisionEncoderDecoder`.
- Реальная HTTPS-загрузка `blla.mlmodel` и всех малых файлов `cyrillic-large-handwritten` с проверкой размера и SHA-256 выполнена одноразово в текущем окружении; полная загрузка 2,5 ГБ, прогресс и отмена на реальном канале проверены только с подставным загрузчиком и по публичным метаданным.
- Сборка `.exe` и установщика `.exe` на Windows не выполнялась: в текущем окружении нет Windows VM и Inno Setup; PyInstaller-спецификация проверена локальной smoke-сборкой onedir на macOS без ML-зависимостей (собранный бинарник запускался headless 4 с с изолированным каталогом данных) и тестами.
- Проверка установки, ярлыков, деинсталлятора и сохранения пользовательских проектов при удалении на чистой Windows 11 x64 VM не выполнялась.
- Workflow `.github/workflows/windows-build.yml` не запускался, потому что git remote и CI-runner отсутствуют.
- Масштабирование Windows 100%, 125%, 150% и открытие TXT в стандартном Блокноте Windows не проверялись визуально.
- Реальный расход памяти и время распознавания на целевом компьютере не измерялись, обещания скорости не заявляются.
