"""Confirmation for actions that delete a lot of the user's data."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .widgets import button, label


def confirm_by_typing(
    parent: QWidget, title: str, question: str, details: str, phrase: str, action: str
) -> bool:
    """Ask yes or no, then have the user type `phrase` before `action` can be clicked."""
    yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
    answer = QMessageBox.warning(parent, title, f"{question}\n\n{details}", yes | no, no)
    return answer == yes and TypeToConfirm(parent, title, phrase, action).exec() == 1


class TypeToConfirm(QDialog):
    def __init__(self, parent: QWidget, title: str, phrase: str, action: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 24, 28, 24)
        box.setSpacing(10)
        box.addWidget(label("To confirm, type this in capital letters:"))
        box.addWidget(label(phrase, heading=26))

        self._confirm = button(action, self.accept, "red")
        self._confirm.setEnabled(False)
        self._confirm.setDefault(True)  # Enter works too, but only once it is enabled
        typed = QLineEdit()
        typed.setAccessibleName(f"Type {phrase}")
        typed.textChanged.connect(lambda text: self._confirm.setEnabled(text.strip() == phrase))
        box.addWidget(typed)

        cancel = button("Cancel", self.reject)
        cancel.setAutoDefault(False)
        line = QHBoxLayout()
        line.setSpacing(12)
        line.addStretch()
        line.addWidget(cancel)
        line.addWidget(self._confirm)
        box.addSpacing(8)
        box.addLayout(line)
        typed.setFocus()
