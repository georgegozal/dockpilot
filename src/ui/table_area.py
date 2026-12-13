"""A panel's table area: its table, or an empty-state message in its place."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QStackedWidget, QWidget

from src.ui.runtime_message import not_running_message

BG       = "#1e1e1e"
TEXT_DIM = "#888888"


class TableArea(QStackedWidget):
    """Shows ``table``, or a message in its place.

    Panels call ``show_runtime_not_running`` when a list call raises
    RuntimeUnavailable, and ``show_table`` once a list succeeds again;
    ``show_message`` is for any other empty state.
    """

    def __init__(self, table: QWidget, parent=None):
        super().__init__(parent)
        self._table = table
        self._message = QLabel()
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setWordWrap(True)
        self._message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._message.setStyleSheet(
            f"background: {BG}; color: {TEXT_DIM}; font-size: 13px; padding: 24px;"
        )
        self.addWidget(table)
        self.addWidget(self._message)

    def show_table(self) -> None:
        self.setCurrentWidget(self._table)

    def show_message(self, text: str) -> None:
        self._message.setText(text)
        self.setCurrentWidget(self._message)

    def show_runtime_not_running(self) -> None:
        self.show_message(not_running_message())
