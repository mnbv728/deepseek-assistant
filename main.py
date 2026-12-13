#!/usr/bin/env python3
"""Entry point for DeepSeek Assistant."""
import sys

from PySide6.QtWidgets import QApplication

from assistant.ui import MainWindow, apply_dark_theme


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("DeepSeek Assistant")
    app.setOrganizationName("DeepSeek Assistant")
    # Keep running in the tray when the window is closed.
    app.setQuitOnLastWindowClosed(False)
    apply_dark_theme(app)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
