"""Main window, tray icon and streaming worker."""
from __future__ import annotations

import threading
import time
from typing import List, Optional

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction, QColor, QFont, QIcon, QKeySequence, QPainter, QPalette, QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
    QSplitter, QSystemTrayIcon, QTextBrowser, QVBoxLayout, QWidget,
)

from . import storage
from .api import KNOWN_MODELS, ChatStream
from .render import render_conversation
from .settings_dialog import SettingsDialog

ACCENT = "#4d6bfe"

QSS = f"""
QMainWindow, QDialog {{ background: #1f2023; }}
QListWidget {{ background: #18191c; border: none; padding: 6px; font-size: 13px; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; color: #c9ccd2; }}
QListWidget::item:selected {{ background: #2c2f38; color: #ffffff; }}
QListWidget::item:hover:!selected {{ background: #232429; }}
QTextBrowser {{ background: #1f2023; border: none; padding: 8px 18px; }}
QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: #2a2b30; border: 1px solid #3a3c43; border-radius: 8px; padding: 6px; color: #e6e6e6; }}
QPlainTextEdit:focus, QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QPushButton {{ background: #2a2b30; border: 1px solid #3a3c43; border-radius: 8px; padding: 6px 14px; color: #e6e6e6; }}
QPushButton:hover {{ background: #33353c; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; font-weight: bold; }}
QPushButton#primary:hover {{ background: #5f7bff; }}
QPushButton#primary[busy="true"] {{ background: #c0392b; }}
QLabel#error {{ background: #3b1f22; color: #ff9b9b; border-radius: 6px; padding: 6px 10px; }}
QLabel#status {{ color: #6b707a; font-size: 11px; }}
QSplitter::handle {{ background: #2a2b30; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #3a3c43; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    colors = {
        QPalette.Window: "#1f2023", QPalette.WindowText: "#e6e6e6", QPalette.Base: "#2a2b30",
        QPalette.AlternateBase: "#232429", QPalette.Text: "#e6e6e6", QPalette.Button: "#2a2b30",
        QPalette.ButtonText: "#e6e6e6", QPalette.Highlight: ACCENT, QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase: "#2a2b30", QPalette.ToolTipText: "#e6e6e6", QPalette.Link: "#7c95ff",
        QPalette.PlaceholderText: "#7a7f88",
    }
    for role, color in colors.items():
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(QSS)


def make_icon() -> QIcon:
    pix = QPixmap(128, 128)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(ACCENT))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(4, 4, 120, 120, 30, 30)
    p.setPen(QColor("white"))
    font = QFont()
    font.setPixelSize(76)
    font.setBold(True)
    p.setFont(font)
    p.drawText(pix.rect(), Qt.AlignCenter, "✦")
    p.end()
    return QIcon(pix)


def make_title(text: str) -> str:
    line = " ".join(text.split())
    return line[:48] + ("…" if len(line) > 48 else "") or "New chat"


class StreamWorker(QObject):
    """Runs a ChatStream on a background thread and forwards chunks via Qt signals."""

    chunk = Signal(str, str)  # kind ("reasoning" | "content"), text
    failed = Signal(str)
    finished = Signal()

    def __init__(self, stream: ChatStream):
        super().__init__()
        self.stream = stream
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.stream.close()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def _run(self) -> None:
        try:
            for kind, text in self.stream:
                if self._stop.is_set():
                    break
                self.chunk.emit(kind, text)
        except Exception as exc:  # noqa: BLE001 - surface everything to the UI
            if not self._stop.is_set():
                self.failed.emit(str(exc))
        finally:
            self.stream.close()
            self.finished.emit()


class InputBox(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = storage.load_settings()
        self.conversations: List[dict] = storage.load_conversations()
        self.current: Optional[dict] = None
        self.worker: Optional[StreamWorker] = None
        self.live_msg: Optional[dict] = None
        self._stream_error: Optional[str] = None
        self._dirty = False
        self._quitting = False

        self.setWindowTitle("DeepSeek Assistant")
        self.setWindowIcon(make_icon())
        self.resize(1040, 740)

        self._build_ui()
        self._build_menus()
        self._build_tray()
        self._apply_always_on_top(self.settings["always_on_top"])

        self.render_timer = QTimer(self)
        self.render_timer.setInterval(50)
        self.render_timer.timeout.connect(self._flush_render)

        if self.conversations:
            self.open_conversation(self.conversations[0])
        else:
            self.new_chat()

        if not storage.get_api_key():
            QTimer.singleShot(400, self._first_run)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        # Sidebar
        new_btn = QPushButton("+  New chat")
        new_btn.clicked.connect(self.new_chat)
        self.conv_list = QListWidget()
        self.conv_list.itemClicked.connect(self._on_item_clicked)
        self.conv_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.conv_list.customContextMenuRequested.connect(self._list_menu)
        settings_btn = QPushButton("Settings")
        settings_btn.clicked.connect(self.open_settings)

        sidebar = QWidget()
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(8, 10, 8, 10)
        sb_layout.addWidget(new_btn)
        sb_layout.addWidget(self.conv_list, 1)
        sb_layout.addWidget(settings_btn)

        # Top bar
        self.title_label = QLabel()
        self.title_label.setStyleSheet("font-size: 15px; font-weight: bold; color: #ffffff;")
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setMinimumWidth(180)
        models = list(KNOWN_MODELS)
        if self.settings["model"] not in models:
            models.append(self.settings["model"])
        self.model_combo.addItems(models)
        self.model_combo.setCurrentText(self.settings["model"])
        self.model_combo.currentTextChanged.connect(self._on_model_changed)
        copy_btn = QPushButton("Copy reply")
        copy_btn.setToolTip("Copy the last reply to the clipboard")
        copy_btn.clicked.connect(self.copy_last_reply)

        top = QHBoxLayout()
        top.addWidget(self.title_label, 1)
        top.addWidget(QLabel("Model:"))
        top.addWidget(self.model_combo)
        top.addWidget(copy_btn)

        # Conversation view
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)

        # Input area
        self.error_label = QLabel()
        self.error_label.setObjectName("error")
        self.error_label.setWordWrap(True)
        self.error_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.error_label.hide()

        self.input = InputBox()
        self.input.setPlaceholderText("Message DeepSeek…")
        self.input.setFixedHeight(84)
        self.input.submitted.connect(self.send_or_stop)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("primary")
        self.send_btn.setFixedWidth(90)
        self.send_btn.setFixedHeight(84)
        self.send_btn.clicked.connect(self.send_or_stop)

        input_row = QHBoxLayout()
        input_row.addWidget(self.input, 1)
        input_row.addWidget(self.send_btn)

        self.status_label = QLabel()
        self.status_label.setObjectName("status")

        chat = QWidget()
        chat_layout = QVBoxLayout(chat)
        chat_layout.setContentsMargins(14, 10, 14, 8)
        chat_layout.addLayout(top)
        chat_layout.addWidget(self.view, 1)
        chat_layout.addWidget(self.error_label)
        chat_layout.addLayout(input_row)
        chat_layout.addWidget(self.status_label)

        splitter = QSplitter()
        splitter.addWidget(sidebar)
        splitter.addWidget(chat)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 800])
        splitter.setCollapsible(1, False)
        self.setCentralWidget(splitter)

    def _build_menus(self) -> None:
        def action(text, slot, shortcut=None, checkable=False):
            act = QAction(text, self)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.setCheckable(checkable)
            act.triggered.connect(slot)
            self.addAction(act)
            return act

        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(action("New Chat", self.new_chat, QKeySequence.New))
        file_menu.addAction(action("Settings…", self.open_settings, "Ctrl+,"))
        file_menu.addSeparator()
        file_menu.addAction(action("Quit", self.quit_app, QKeySequence.Quit))

        chat_menu = self.menuBar().addMenu("&Chat")
        chat_menu.addAction(action("Stop Generating", self.stop_generation, "Esc"))
        chat_menu.addAction(action("Regenerate Last Reply", self.regenerate, "Ctrl+R"))
        chat_menu.addAction(action("Copy Last Reply", self.copy_last_reply, "Ctrl+Shift+C"))
        chat_menu.addSeparator()
        chat_menu.addAction(action("Rename Chat…", lambda: self.rename_conversation(self.current)))
        chat_menu.addAction(action("Delete Chat", lambda: self.delete_conversation(self.current)))

        view_menu = self.menuBar().addMenu("&View")
        self.on_top_action = action("Always on Top", self._toggle_on_top, "Ctrl+T", checkable=True)
        self.on_top_action.setChecked(self.settings["always_on_top"])
        view_menu.addAction(self.on_top_action)
        view_menu.addAction(action("Focus Input", lambda: self.input.setFocus(), "Ctrl+L"))

    def _build_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip("DeepSeek Assistant")
        menu = QMenu()
        menu.addAction("Show / Hide", self.toggle_visible)
        menu.addAction("New Chat", lambda: (self._show(), self.new_chat()))
        menu.addSeparator()
        menu.addAction("Quit", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_visible() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()
        self._tray_menu = menu  # keep a reference

    # ------------------------------------------------------------------ conversations

    def refresh_list(self) -> None:
        self.conv_list.clear()
        for conv in self.conversations:
            item = QListWidgetItem(conv["title"])
            item.setData(Qt.UserRole, conv["id"])
            item.setToolTip(time.strftime("%b %d, %Y %H:%M", time.localtime(conv.get("updated", 0))))
            self.conv_list.addItem(item)
            if self.current is conv:
                item.setSelected(True)
                self.conv_list.setCurrentItem(item)

    def _find(self, conv_id: str) -> Optional[dict]:
        return next((c for c in self.conversations if c["id"] == conv_id), None)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        conv = self._find(item.data(Qt.UserRole))
        if conv and conv is not self.current:
            self.open_conversation(conv)

    def open_conversation(self, conv: dict) -> None:
        if self.worker:
            return
        self._drop_empty_current(except_conv=conv)
        self.current = conv
        self.title_label.setText(conv["title"])
        self.error_label.hide()
        self.refresh_list()
        self.render(force_bottom=True)
        self.input.setFocus()

    def _drop_empty_current(self, except_conv=None) -> None:
        cur = self.current
        if cur is not None and cur is not except_conv and not cur["messages"] and cur in self.conversations:
            self.conversations.remove(cur)

    def new_chat(self) -> None:
        if self.worker:
            return
        if self.current is not None and not self.current["messages"]:
            self.input.setFocus()
            return
        conv = storage.new_conversation()
        self.conversations.insert(0, conv)
        self.open_conversation(conv)

    def rename_conversation(self, conv: Optional[dict]) -> None:
        if not conv:
            return
        title, ok = QInputDialog.getText(self, "Rename chat", "Title:", text=conv["title"])
        if ok and title.strip():
            conv["title"] = title.strip()
            storage.save_conversation(conv)
            if conv is self.current:
                self.title_label.setText(conv["title"])
            self.refresh_list()

    def delete_conversation(self, conv: Optional[dict]) -> None:
        if not conv or (self.worker and conv is self.current):
            return
        if conv["messages"] and QMessageBox.question(
                self, "Delete chat", f"Delete “{conv['title']}”?") != QMessageBox.Yes:
            return
        storage.delete_conversation(conv["id"])
        self.conversations.remove(conv)
        if conv is self.current:
            self.current = None
            if self.conversations:
                self.open_conversation(self.conversations[0])
            else:
                self.new_chat()
        else:
            self.refresh_list()

    def _list_menu(self, pos: QPoint) -> None:
        item = self.conv_list.itemAt(pos)
        if not item:
            return
        conv = self._find(item.data(Qt.UserRole))
        menu = QMenu(self)
        menu.addAction("Rename…", lambda: self.rename_conversation(conv))
        menu.addAction("Delete", lambda: self.delete_conversation(conv))
        menu.exec(self.conv_list.mapToGlobal(pos))

    # ------------------------------------------------------------------ chatting

    def send_or_stop(self) -> None:
        if self.worker:
            self.stop_generation()
        else:
            self.send()

    def send(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or self.worker:
            return
        conv = self.current
        conv["messages"].append({"role": "user", "content": text})
        if conv["title"] == "New chat":
            conv["title"] = make_title(text)
            self.title_label.setText(conv["title"])
        self.input.clear()
        self._start_stream(restore_text=text)

    def regenerate(self) -> None:
        conv = self.current
        if self.worker or not conv or not conv["messages"]:
            return
        if conv["messages"][-1]["role"] == "assistant":
            conv["messages"].pop()
        if conv["messages"] and conv["messages"][-1]["role"] == "user":
            self._start_stream(restore_text=None)

    def _start_stream(self, restore_text: Optional[str]) -> None:
        key = storage.get_api_key()
        conv = self.current
        if not key:
            if restore_text is not None:
                conv["messages"].pop()
                self.input.setPlainText(restore_text)
            self._show_error("Add your DeepSeek API key in Settings to start chatting.")
            self.open_settings()
            return

        model = self.model_combo.currentText().strip() or self.settings["model"]
        api_messages = self._build_context(conv["messages"])
        self.live_msg = {"role": "assistant", "content": "", "reasoning": "", "model": model}
        conv["messages"].append(self.live_msg)
        self._restore_text = restore_text
        self._stream_error = None
        self._started_at = time.time()

        stream = ChatStream(
            api_key=key,
            model=model,
            messages=api_messages,
            temperature=self.settings["temperature"],
            base_url=self.settings["base_url"],
        )
        self.worker = StreamWorker(stream)
        self.worker.chunk.connect(self._on_chunk)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

        self._set_busy(True)
        self.error_label.hide()
        self.status_label.setText(f"Generating with {model}…")
        self.render(force_bottom=True)
        self.render_timer.start()

    def _build_context(self, messages: List[dict]) -> List[dict]:
        recent = [{"role": m["role"], "content": m["content"]}
                  for m in messages if m["content"]][-int(self.settings["context_messages"]):]
        while recent and recent[0]["role"] != "user":
            recent.pop(0)
        prompt = self.settings["system_prompt"].strip()
        return ([{"role": "system", "content": prompt}] if prompt else []) + recent

    def _on_chunk(self, kind: str, text: str) -> None:
        if self.live_msg is None:
            return
        self.live_msg["reasoning" if kind == "reasoning" else "content"] += text
        self._dirty = True

    def _on_failed(self, message: str) -> None:
        self._stream_error = message

    def _on_finished(self) -> None:
        self.render_timer.stop()
        conv, msg, worker = self.current, self.live_msg, self.worker
        self.worker = None
        self.live_msg = None
        self._set_busy(False)

        if msg is not None and not msg["content"]:
            # Nothing useful came back: undo the turn and give the text back.
            conv["messages"].remove(msg)
            if self._restore_text is not None and conv["messages"] and conv["messages"][-1]["role"] == "user":
                conv["messages"].pop()
                if not self.input.toPlainText().strip():
                    self.input.setPlainText(self._restore_text)
            if self._stream_error:
                self._show_error(self._stream_error)
            self.status_label.setText("Stopped." if worker and worker.stopped else "")
        else:
            if msg is not None and not msg["reasoning"]:
                msg.pop("reasoning", None)
            if self._stream_error:
                self._show_error(self._stream_error + " (partial reply kept)")
            elapsed = time.time() - self._started_at
            self.status_label.setText(("Stopped" if worker and worker.stopped else "Done") + f" in {elapsed:.1f}s")

        if conv["messages"]:
            conv["updated"] = time.time()
            storage.save_conversation(conv)
            if conv in self.conversations:
                self.conversations.remove(conv)
            self.conversations.insert(0, conv)
        self.refresh_list()
        self.render()
        self.input.setFocus()

    def stop_generation(self) -> None:
        if self.worker:
            self.worker.stop()
            self.status_label.setText("Stopping…")

    def _set_busy(self, busy: bool) -> None:
        self.send_btn.setText("Stop" if busy else "Send")
        self.send_btn.setProperty("busy", "true" if busy else "false")
        self.send_btn.style().unpolish(self.send_btn)
        self.send_btn.style().polish(self.send_btn)
        self.conv_list.setEnabled(not busy)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    # ------------------------------------------------------------------ rendering

    def _flush_render(self) -> None:
        if self._dirty:
            self._dirty = False
            self.render()

    def render(self, force_bottom: bool = False) -> None:
        bar = self.view.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 40
        old = bar.value()
        messages = self.current["messages"] if self.current else []
        self.view.setHtml(render_conversation(messages, self.settings["show_reasoning"], self.live_msg))
        if force_bottom or at_bottom:
            bar.setValue(bar.maximum())
            QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))
        else:
            bar.setValue(old)

    # ------------------------------------------------------------------ misc actions

    def copy_last_reply(self) -> None:
        if not self.current:
            return
        for msg in reversed(self.current["messages"]):
            if msg["role"] == "assistant" and msg["content"]:
                QApplication.clipboard().setText(msg["content"])
                self.status_label.setText("Reply copied to clipboard.")
                return

    def _on_model_changed(self, model: str) -> None:
        model = model.strip()
        if model and model != self.settings["model"]:
            self.settings["model"] = model
            storage.save_settings(self.settings)

    def _first_run(self) -> None:
        QMessageBox.information(
            self, "Welcome",
            "Welcome to DeepSeek Assistant!\n\nAdd your DeepSeek API key to get started. "
            "You can create one at platform.deepseek.com.")
        self.open_settings()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, storage.get_api_key(), self)
        if dlg.exec() != SettingsDialog.Accepted:
            return
        settings, key = dlg.values()
        try:
            storage.set_api_key(key)
        except OSError as exc:
            QMessageBox.critical(self, "Settings", f"Could not save the API key: {exc}")
        self.settings = settings
        storage.save_settings(settings)
        self.model_combo.blockSignals(True)
        if self.model_combo.findText(settings["model"]) < 0:
            self.model_combo.addItem(settings["model"])
        self.model_combo.setCurrentText(settings["model"])
        self.model_combo.blockSignals(False)
        self.on_top_action.setChecked(settings["always_on_top"])
        self._apply_always_on_top(settings["always_on_top"])
        self.error_label.hide()
        self.render()

    def _toggle_on_top(self, checked: bool) -> None:
        self.settings["always_on_top"] = checked
        storage.save_settings(self.settings)
        self._apply_always_on_top(checked)

    def _apply_always_on_top(self, on: bool) -> None:
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) == on:
            return
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        if visible:
            self.show()

    def _show(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def toggle_visible(self) -> None:
        if self.isVisible() and self.isActiveWindow():
            self.hide()
        else:
            self._show()

    def quit_app(self) -> None:
        self._quitting = True
        if self.worker:
            self.worker.stop()
        if self.tray:
            self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if self.tray and not self._quitting:
            # Closing the window keeps the assistant running in the tray / menu bar.
            event.ignore()
            self.hide()
            return
        self.quit_app()
        event.accept()
