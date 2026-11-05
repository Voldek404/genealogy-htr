# Genealogy HTR

Локальное приложение для расшифровки рукописных архивных документов.

## Требования

- Python 3.11
- Windows 11 x64 (целевая платформа)

## Установка для разработки

```bash
python3.11 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Запуск

```bash
python -m genealogy_htr
```

## Проверки

```bash
pytest
ruff check .
mypy
```
