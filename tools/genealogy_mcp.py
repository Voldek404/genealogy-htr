from pathlib import Path

from fastmcp import FastMCP

from genealogy_htr.application.supported_formats import SUPPORTED_EXTENSION_SET

mcp = FastMCP("Genealogy HTR")

SUPPORTED_EXTENSIONS = SUPPORTED_EXTENSION_SET


@mcp.tool
def list_supported_formats() -> list[str]:
    """
    Возвращает расширения документов, которые принимает Genealogy HTR.
    """
    return sorted(SUPPORTED_EXTENSIONS)


@mcp.tool
def inspect_document(path: str) -> dict[str, object]:
    """
    Выполняет предварительную проверку локального документа.

    Функция ничего не изменяет и не читает содержимое документа.
    Проверяются только путь, тип объекта, расширение и размер файла.
    """
    candidate = Path(path).expanduser().resolve()

    exists = candidate.exists()
    is_file = candidate.is_file()
    extension = candidate.suffix.lower()
    extension_supported = extension in SUPPORTED_EXTENSIONS

    size_bytes: int | None = None

    if is_file:
        size_bytes = candidate.stat().st_size

    ready_for_validation = bool(
        exists
        and is_file
        and extension_supported
        and size_bytes
        and size_bytes > 0
    )

    if not exists:
        message = "Файл не найден"
    elif not is_file:
        message = "Указанный путь не является файлом"
    elif not extension_supported:
        shown_extension = extension or "<без расширения>"
        message = f"Расширение {shown_extension} не поддерживается"
    elif size_bytes == 0:
        message = "Файл пуст"
    else:
        message = (
            "Путь прошёл предварительную проверку. "
            "Содержимое должен проверить импортёр приложения."
        )

    return {
        "path": str(candidate),
        "exists": exists,
        "is_file": is_file,
        "extension": extension,
        "extension_supported": extension_supported,
        "size_bytes": size_bytes,
        "ready_for_validation": ready_for_validation,
        "message": message,
    }


@mcp.tool
def make_page_marker(page_number: int) -> str:
    """
    Формирует разделитель страницы для экспорта распознанного текста.
    """
    if page_number < 1:
        raise ValueError("Номер страницы должен быть не меньше 1")

    return f"--- Страница {page_number} ---"


@mcp.resource("genealogy://mvp/scope")
def mvp_scope() -> str:
    """
    Возвращает краткое описание границ MVP Genealogy HTR.
    """
    return """
Genealogy HTR — локальное Windows-приложение для расшифровки
сканов исторических документов.

Основной сценарий:
1. Пользователь добавляет JPG, JPEG, PNG, TIFF или PDF.
2. Приложение разбивает документ на страницы.
3. Локальная HTR/OCR-модель распознаёт текст.
4. Пользователь редактирует результат.
5. Текст экспортируется в UTF-8 TXT.

Ограничения:
- документы и распознанный текст не отправляются во внешние сервисы;
- MCP не заменяет предметную валидацию импортёра;
- первая версия не содержит облачной синхронизации;
- страницы экспортируются с разделителями вида:
  --- Страница N ---
""".strip()


if __name__ == "__main__":
    mcp.run()
