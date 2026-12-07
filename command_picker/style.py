from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


PATHS = {
    "terminal": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m6 8 4 4-4 4m7 0h4"/>',
    "monitor": '<rect x="2" y="3" width="20" height="14" rx="1.4"/><path d="M12 17v4m-5 0h10"/>',
    "server": '<rect x="2" y="3" width="20" height="7" rx="1.4"/><rect x="2" y="14" width="20" height="7" rx="1.4"/><path d="M5 6.5h1m3 0h1m-5 11h1m3 0h1"/>',
    "laptop": '<rect x="4" y="4" width="16" height="13" rx="1.5"/><path d="M4 17 1 20h22l-3-3"/>',
    "folder": '<path d="M2 6a1 1 0 0 1 1-1h6l2 2h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1Z"/>',
    "plus": '<path d="M12 4v16M4 12h16"/>',
    "down": '<path d="m6 9 6 6 6-6"/>', "right": '<path d="m9 6 6 6-6 6"/>',
    "play": '<path d="m6 3 13 9-13 9Z"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "edit": '<path d="m4 16 12-12 4 4L8 20l-5 1zM14 6l4 4"/>',
    "copy": '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 5V3H3v13h2"/>',
    "delete": '<path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>',
}


@lru_cache(maxsize=200)
def icon(name, color="#172b40", size=24):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>')
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def monospace():
    font = QFont()
    font.setFamilies(["Consolas", "Menlo", "DejaVu Sans Mono", "monospace"])
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


STYLE = """
QWidget { color: #151c24; font-size: 15px; }
QMainWindow, QDialog, QWidget#main, QWidget#rows, QScrollArea, QScrollArea > QWidget > QWidget { background: #fff; }
QLabel { background: transparent; }
QFrame#brand { background: #e9edf1; border-bottom: 1px solid #bdc6d0; }
QLabel#brandName { font-size: 20px; font-weight: 650; color: #121921; }
QFrame#sidebar { background: #e7ecf2; border-right: 1px solid #bbc6d2; }
QScrollArea#machineScroll, QScrollArea#machineScroll > QWidget > QWidget { background: #e7ecf2; }
QLabel#machinesTitle { font-size: 18px; font-weight: 650; }
QPushButton { background: #fff; border: 1px solid #bdc8d2; border-radius: 4px; padding: 5px 11px; }
QPushButton:hover { background: #eef4fb; }
QPushButton:pressed { background: #d8e7fb; }
QPushButton:focus, QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: #236bc2; }
QPushButton:disabled { color: #7c8590; }
QPushButton#primary { background: #236fc7; color: white; border-color: #236fc7; }
QPushButton#primary:hover { background: #185eae; }
QPushButton#machine, QPushButton#ssh, QPushButton#tool, QPushButton#category,
QPushButton#commandRow, QPushButton#sort { border: none; background: transparent; text-align: left; padding: 0; }
QPushButton#machine { border-radius: 5px; }
QPushButton#machine:hover, QPushButton#ssh:hover, QPushButton#tool:hover, QPushButton#sort:hover { background: #dce6f0; }
QPushButton#machine[selected="true"] { background: #357cce; }
QPushButton#machine[selected="true"] QLabel { color: white; }
QPushButton#machine:focus, QPushButton#commandRow:focus, QPushButton#category:focus,
QPushButton#ssh:focus, QPushButton#tool:focus, QPushButton#sort:focus { outline: none; border: 1px solid #487cb6; }
QLabel#machineName, QLabel#rowName { font-size: 17px; font-weight: 630; }
QLabel#machineOs, QLabel#subTitle, QLabel#script { color: #465364; }
QLabel#heading { font-size: 29px; font-weight: 680; }
QLabel#subTitle { font-size: 17px; }
QFrame#header, QFrame#toolbar { background: white; border-bottom: 1px solid #cbd2da; }
QFrame#rule { background: #c3ccd5; }
QLabel#columns { font-size: 15px; }
QPushButton#category { background: #e6ebf1; border-radius: 0; }
QPushButton#category:hover { background: #dce4ed; }
QLabel#groupName { font-size: 17px; font-weight: 650; }
QPushButton#commandRow { background: white; border-radius: 0; }
QPushButton#commandRow:hover, QPushButton#commandRow:focus { background: #e0edff; }
QLabel#script { font-size: 15px; }
QLabel#lastUsed { font-size: 15px; color: #344354; }
QPushButton::menu-indicator { image: none; width: 0; }
QMenu { background: #fff; border: 1px solid #bec8d2; padding: 4px; }
QMenu::item { padding: 6px 18px 6px 8px; border-radius: 3px; }
QMenu::item:selected { color: #132539; background: #deebfb; }
QMenu::separator { height: 1px; background: #d7dde3; margin: 4px; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit { background: #fff; border: 1px solid #b7c3d0; border-radius: 4px; padding: 5px; selection-background-color: #286dc0; }
QComboBox QAbstractItemView { background: white; selection-background-color: #dbeafe; selection-color: #152432; }
QFrame#output, QFrame#outputSource { background: #fff; }
QFrame#outputHeader { background: #e6ebf1; border-bottom: 1px solid #cbd2da; }
QPushButton#outputToggle { background: transparent; border: 1px solid transparent; text-align: left;
                           padding: 0 4px 0 0; font-size: 16px; font-weight: 620; }
QPushButton#outputToggle:hover, QComboBox#runHistory:hover { background: #dce4ed; }
QPushButton#outputToggle:focus, QComboBox#runHistory:focus { border-color: #487cb6; }
QLabel#runName, QComboBox#runHistory { color: #32475a; font-size: 14px; }
QComboBox#runHistory { background: transparent; border: 1px solid transparent; padding: 3px 6px; }
QComboBox#runHistory::drop-down { border: none; width: 16px; }
QLabel#invocation { color: #51677d; font-size: 13px; }
QLabel#runStatus { color: #42566a; font-size: 13px; }
QLabel#error { color: #a82b23; }
QPlainTextEdit#console { background: white; color: #172b40; border: none; padding: 4px 14px 6px 16px; font-size: 14px; }
QPlainTextEdit#console QScrollBar { background: #f3f5f8; border: none; }
QPlainTextEdit#console QScrollBar:horizontal { height: 11px; }
QPlainTextEdit#console QScrollBar:vertical { width: 11px; }
QPlainTextEdit#console QScrollBar::handle { background: #acb9c7; border: 2px solid #f3f5f8; border-radius: 5px; }
QPlainTextEdit#console QScrollBar::handle:horizontal { min-width: 24px; }
QPlainTextEdit#console QScrollBar::handle:vertical { min-height: 24px; }
QPlainTextEdit#console QScrollBar::handle:hover { background: #8395a8; }
QPlainTextEdit#console QScrollBar::add-line, QPlainTextEdit#console QScrollBar::sub-line { width: 0; height: 0; }
QPlainTextEdit#console QScrollBar::add-page, QPlainTextEdit#console QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: #cbd4dd; }
"""
