from datetime import datetime, timedelta

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout)

from .library import LOCAL
from .style import icon, monospace


def label(text, name=""):
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setObjectName(name)
    return result


class Elided(QLabel):
    def __init__(self, text, name):
        super().__init__()
        self.full_text = text
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(text)
        self.update_text()

    def update_text(self):
        self.setText(self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideRight, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_text()


def glyph(name, size=22, color="#192d41"):
    result = QLabel()
    result.setFixedSize(size, size)
    result.setPixmap(icon(name, color, size).pixmap(QSize(size, size), result.devicePixelRatioF()))
    return result


def rule(vertical=False):
    line = QFrame()
    line.setObjectName("rule")
    if vertical:
        line.setFixedSize(1, 25)
    else:
        line.setFixedHeight(1)
    return line


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


def tool(text, action, symbol=None, name="tool"):
    result = QPushButton(text)
    result.setObjectName(name)
    result.setFixedHeight(34)
    if symbol:
        result.setIcon(icon(symbol))
        result.setIconSize(QSize(22, 22))
    result.clicked.connect(action)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    return result


def row_layout(button, margins, spacing):
    row = QHBoxLayout(button)
    row.setContentsMargins(*margins)
    row.setSpacing(spacing)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return row


def stack(row, name, subtitle, kind):
    line = QVBoxLayout()
    line.setSpacing(0)
    line.addStretch()
    line.addWidget(Elided(name, "machineName" if kind == "machine" else "rowName"))
    detail = Elided(subtitle, "machineOs" if kind == "machine" else "script")
    if kind == "command":
        detail.setFont(monospace())
    line.addWidget(detail)
    line.addStretch()
    row.addLayout(line, 1)


def passive_children(button):
    for child in button.findChildren(QLabel):
        child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class MachineButton(QPushButton):
    def __init__(self, machine, selected):
        super().__init__()
        self.setObjectName("machine")
        self.setAccessibleName(f'{machine["name"]}, {machine["os"]}')
        self.setProperty("selected", selected)
        self.setFixedHeight(56)
        row = row_layout(self, (15, 2, 7, 2), 13)
        symbol = "monitor" if machine["id"] == LOCAL else ("laptop" if machine["os"] == "macOS" else "server")
        row.addWidget(glyph(symbol, 25, "#ffffff" if selected else "#21364b"))
        stack(row, machine["name"], machine["os"], "machine")
        passive_children(self)


def when_used(timestamp):
    if timestamp is None:
        return "—"
    when = datetime.fromtimestamp(timestamp)
    today = datetime.now().date()
    if when.date() == today:
        return when.strftime("Today at %H:%M")
    if when.date() == today - timedelta(days=1):
        return when.strftime("Yesterday at %H:%M")
    return when.strftime("%Y-%m-%d %H:%M")


class CommandButton(QPushButton):
    def __init__(self, command, machine):
        super().__init__()
        self.setObjectName("commandRow")
        self.setAccessibleName(f'Run {command["name"]} on {machine["name"]}')
        self.setToolTip(command["script"])
        self.setFixedHeight(54)
        row = row_layout(self, (35, 0, 20, 0), 18)
        row.addWidget(glyph("terminal", 25))
        stack(row, command["name"], " ".join(command["script"].splitlines()), "command")
        self.play = glyph("play", 16)
        row.addWidget(self.play)
        self.play.hide()
        used = label(when_used(command["last_used"]), "lastUsed")
        used.setMinimumWidth(118)
        used.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(used)
        passive_children(self)

    def enterEvent(self, event):
        self.play.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.play.hide()
        super().leaveEvent(event)


class CategoryButton(QPushButton):
    def __init__(self, name, expanded):
        super().__init__()
        self.setObjectName("category")
        self.setFixedHeight(38)
        self.setAccessibleName(f'{name}, {"expanded" if expanded else "collapsed"}')
        row = row_layout(self, (20, 0, 12, 0), 12)
        row.addWidget(glyph("down" if expanded else "right", 16))
        row.addWidget(glyph("folder", 22))
        row.addWidget(Elided(name, "groupName"), 1)
        passive_children(self)
