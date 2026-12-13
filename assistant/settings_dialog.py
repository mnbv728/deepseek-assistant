"""Settings dialog: API key, model, prompt and behaviour options."""
from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QVBoxLayout,
)

from .api import KNOWN_MODELS, DeepSeekError, list_models


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, api_key: Optional[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        self._settings = dict(settings)

        self.key_edit = QLineEdit(api_key or "")
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("sk-...")
        show_key = QCheckBox("Show")
        show_key.toggled.connect(
            lambda on: self.key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        key_row = QHBoxLayout()
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(show_key)

        key_link = QLabel('<a href="https://platform.deepseek.com/api_keys">Get an API key</a>'
                          " &middot; stored in your system keychain")
        key_link.setOpenExternalLinks(True)
        key_link.setStyleSheet("color: #8a8f98;")

        self.base_edit = QLineEdit(settings["base_url"])

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(KNOWN_MODELS)
        self.model_combo.setCurrentText(settings["model"])
        test_btn = QPushButton("Test && load models")
        test_btn.clicked.connect(self._test_connection)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_combo, 1)
        model_row.addWidget(test_btn)

        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setValue(float(settings["temperature"]))
        self.temp_spin.setToolTip("0.0 for code/math, ~1.3 for conversation, 1.5 for creative writing. "
                                  "Ignored by reasoning models.")

        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(2, 500)
        self.ctx_spin.setValue(int(settings["context_messages"]))
        self.ctx_spin.setToolTip("How many recent messages are sent with each request.")

        self.prompt_edit = QPlainTextEdit(settings["system_prompt"])
        self.prompt_edit.setFixedHeight(110)

        self.reasoning_check = QCheckBox("Show the model's thinking (reasoning models)")
        self.reasoning_check.setChecked(bool(settings["show_reasoning"]))
        self.top_check = QCheckBox("Keep window on top of other apps")
        self.top_check.setChecked(bool(settings["always_on_top"]))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        form.addRow("API key:", key_row)
        form.addRow("", key_link)
        form.addRow("API base URL:", self.base_edit)
        form.addRow("Model:", model_row)
        form.addRow("Temperature:", self.temp_spin)
        form.addRow("Context messages:", self.ctx_spin)
        form.addRow("System prompt:", self.prompt_edit)
        form.addRow("", self.reasoning_check)
        form.addRow("", self.top_check)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _test_connection(self) -> None:
        key = self.key_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "Settings", "Enter an API key first.")
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            models = list_models(key, self.base_edit.text().strip())
        except DeepSeekError as exc:
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Connection failed", str(exc))
            return
        QGuiApplication.restoreOverrideCursor()
        current = self.model_combo.currentText()
        self.model_combo.clear()
        self.model_combo.addItems(models or KNOWN_MODELS)
        self.model_combo.setCurrentText(current if current in models or not models else models[0])
        QMessageBox.information(self, "Connected", "API key works. Available models:\n\n" + "\n".join(models))

    def values(self) -> Tuple[dict, str]:
        settings = dict(self._settings)
        settings.update(
            base_url=self.base_edit.text().strip() or "https://api.deepseek.com",
            model=self.model_combo.currentText().strip() or "deepseek-chat",
            temperature=round(self.temp_spin.value(), 2),
            context_messages=self.ctx_spin.value(),
            system_prompt=self.prompt_edit.toPlainText().strip(),
            show_reasoning=self.reasoning_check.isChecked(),
            always_on_top=self.top_check.isChecked(),
        )
        return settings, self.key_edit.text().strip()
