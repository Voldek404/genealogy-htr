"""Редактор расшифровки выбранной страницы."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QVBoxLayout, QWidget

EMPTY_TEXT_PLACEHOLDER = "Текст страницы пока не распознан."
TRANSCRIPTION_HINT = (
    "Модель может нормализовать «ѣ» → «е» и «і» → «и» "
    "и не гарантирует дореформенную орфографию."
)


class TranscriptionEditor(QWidget):
    """Многострочное поле расшифровки с подсказкой об ограничении модели."""

    user_text_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.title_label = QLabel("Расшифровка", self)
        layout.addWidget(self.title_label)

        self.text_edit = QPlainTextEdit(self)
        self.text_edit.setObjectName("transcriptionEditor")
        self.text_edit.setPlaceholderText(EMPTY_TEXT_PLACEHOLDER)
        self.text_edit.setTabChangesFocus(True)
        self.text_edit.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.text_edit, 1)

        self.hint_label = QLabel(TRANSCRIPTION_HINT, self)
        self.hint_label.setObjectName("transcriptionHint")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

    @property
    def text(self) -> str:
        """Текущий текст редактора."""
        return self.text_edit.toPlainText()

    def set_text(self, text: str) -> None:
        """Показывает текст страницы, не считая это ручной правкой."""
        self._loading = True
        try:
            self.text_edit.setPlainText(text)
        finally:
            self._loading = False

    def clear(self) -> None:
        """Очищает редактор."""
        self.set_text("")

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self.user_text_changed.emit(self.text_edit.toPlainText())
