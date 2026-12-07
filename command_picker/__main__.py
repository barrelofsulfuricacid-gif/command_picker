import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .library import Library
from .style import STYLE, icon
from .window import Window


def application():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Command Picker")
    app.setOrganizationName("Command Picker")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Segoe UI", "SF Pro Text", "Noto Sans", "DejaVu Sans"])
    font.setPixelSize(15)
    app.setFont(font)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(icon("terminal", size=64))
    return app


def main():
    app = application()
    directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    window = Window(Library(directory / "library.sqlite3"))
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
