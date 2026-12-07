import sqlite3

import paramiko
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor, QTextOption
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QInputDialog,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from .library import LOCAL
from .runner import NewHost, Task
from .style import icon, monospace
from .widgets import Elided, glyph, label, rule


def ask_secret(parent, title, prompt):
    value, ok = QInputDialog.getText(parent, title, prompt, QLineEdit.EchoMode.Password)
    return value if ok else None


class Attempt:
    """Handle host trust and credentials on the GUI thread, before retrying a worker."""
    def __init__(self, library, task):
        self.library, self.task = library, task
        self.password = self.passphrase = None
        self.complete = False

    def start(self, parent):
        m = self.task.machine
        if m["auth"] == "Password":
            self.password = ask_secret(parent, "SSH password", f'Password for {m["username"]}@{m["host"]}')
            if self.password is None:
                return False
        self.retry()
        return True

    def retry(self):
        m = self.task.machine
        self.task.start(self.library.host_key(m["host"], m["port"]), self.password, self.passphrase)

    def finish(self, parent):
        if self.complete or not self.task.done.is_set():
            return
        self.complete = True  # Modal dialogs can re-enter the polling timer.
        task, error = self.task, self.task.error
        m = task.machine
        retry = False
        if not task.stop.is_set() and isinstance(error, NewHost):
            answer = QMessageBox.question(parent, "Trust SSH host key?",
                       f'First connection to {m["host"]}:{m["port"]}.\n\n'
                       f'{error.key[0]}  {error.fingerprint}\n\nTrust this host key?',
                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    self.library.trust(m["host"], m["port"], error.key)
                    retry = True
                except ValueError as changed:
                    error = changed
            else:
                error = None
                task.status = "Cancelled"
        elif (not task.stop.is_set() and m["auth"] == "Key file" and self.passphrase is None
              and (isinstance(error, paramiko.PasswordRequiredException)
                   or error and any(word in str(error).lower() for word in ("encrypted", "passphrase", "password was not given")))):
            self.passphrase = ask_secret(parent, "Unlock private key", f'Passphrase for {m["keyfile"]}')
            retry = self.passphrase is not None
        if retry:
            self.complete = False
            self.retry()
            return
        if error and not task.stop.is_set():
            if isinstance(error, paramiko.BadHostKeyException):
                task.write("SSH host key changed. Verify the server identity before reconnecting.")
            else:
                task.write(str(error) or type(error).__name__)
        self.password = self.passphrase = None


def test_connection(library, machine, parent):
    task = Task(machine)
    attempt = Attempt(library, task)
    if not attempt.start(parent):
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle("Test SSH connection")
    dialog.setMinimumWidth(380)
    box = QVBoxLayout(dialog)
    box.setContentsMargins(20, 20, 20, 20)
    message = label(f'Connecting to {machine["username"]}@{machine["host"]}…')
    message.setWordWrap(True)
    message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    box.addWidget(message)
    button = QPushButton("Cancel")
    button.clicked.connect(dialog.reject)
    box.addWidget(button)
    timer = QTimer(dialog)
    def check():
        attempt.finish(dialog)
        if attempt.complete:
            message.setText(f'{task.status} · {machine["host"]}:{machine["port"]}\n{task.output()}'.strip())
            button.setText("Close")
            timer.stop()
    timer.timeout.connect(check)
    timer.start(120)
    dialog.exec()
    timer.stop()
    task.stop.set()


class Output(QFrame):
    usageChanged = Signal()
    expandedChanged = Signal(bool)

    def __init__(self, library):
        super().__init__()
        self.setObjectName("output")
        self.library = library
        self.runs = []
        self.render_key = None
        self.rendered_text = ""
        self.open = False
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = QFrame()
        heading.setObjectName("outputHeader")
        heading.setFixedHeight(38)
        header = QHBoxLayout(heading)
        header.setContentsMargins(18, 0, 18, 0)
        header.setSpacing(12)
        self.toggle = QPushButton("Output")
        self.toggle.setObjectName("outputToggle")
        self.toggle.setFixedHeight(36)
        self.toggle.setIconSize(QSize(16, 16))
        self.toggle.setCheckable(True)
        self.toggle.setAccessibleName("Expand or collapse output")
        self.toggle.clicked.connect(self.set_open)
        header.addWidget(self.toggle)
        self.separator = rule(vertical=True)
        self.separator.setFixedHeight(16)
        header.addWidget(self.separator)
        self.run_name = Elided("", "runName")
        header.addWidget(self.run_name, 1)
        self.history = QComboBox()
        self.history.setObjectName("runHistory")
        self.history.setAccessibleName("Command run")
        self.history.setMaximumWidth(350)
        self.history.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.history.currentIndexChanged.connect(self.render)
        header.addWidget(self.history)
        self.history_space = QFrame()
        header.addWidget(self.history_space, 1)
        self.status = label("", "runStatus")
        header.addWidget(self.status)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_current)
        header.addWidget(self.stop_button)
        layout.addWidget(heading)
        self.source = QFrame()
        self.source.setObjectName("outputSource")
        source_line = QHBoxLayout(self.source)
        source_line.setContentsMargins(20, 6, 18, 3)
        source_line.setSpacing(8)
        source_line.addWidget(glyph("terminal", 15, "#62758a"))
        self.invocation = Elided("", "invocation")
        self.invocation.setFont(monospace())
        source_line.addWidget(self.invocation, 1)
        layout.addWidget(self.source)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.set_wrap(library.pref("wrapOutput", "0") == "1")
        self.console.setFont(monospace())
        self.console.setPlaceholderText("Run a command to see its output.")
        layout.addWidget(self.console, 1)
        self.history.hide()
        self.run_name.hide()
        self.separator.hide()
        self.stop_button.hide()
        self.set_open(False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(120)

    def set_wrap(self, enabled):
        mode = QPlainTextEdit.LineWrapMode
        self.console.setLineWrapMode(mode.WidgetWidth if enabled else mode.NoWrap)
        self.console.horizontalScrollBar().setValue(0)

    def set_open(self, opened):
        self.open = opened
        self.toggle.setChecked(opened)
        self.toggle.setIcon(icon("down" if opened else "right"))
        self.source.setVisible(opened and bool(self.runs))
        self.console.setVisible(opened)
        self.setMinimumHeight(110 if opened else 38)
        self.setMaximumHeight(16777215 if opened else 38)
        self.expandedChanged.emit(opened)
        self.render()

    def launch(self, machine, command):
        task = Task(machine, command)
        attempt = Attempt(self.library, task)
        if not attempt.start(self.window()):
            return
        self.runs.append(attempt)
        self.history.addItem(f'{command["name"]} · {machine["name"]}')
        self.history.setCurrentIndex(len(self.runs) - 1)
        if not self.open:
            self.set_open(True)
        self.render()

    def poll(self):
        for run in list(self.runs):
            task = run.task
            run.finish(self.window())
            if task.started and not task.counted:
                task.counted = True
                try:
                    self.library.used(task.machine["id"], task.command["id"])
                except sqlite3.IntegrityError:
                    pass  # The machine or command was removed during this run.
                self.usageChanged.emit()
        while len(self.runs) > 24:
            index = next((i for i, r in enumerate(self.runs)
                          if r.complete and i != self.history.currentIndex()), None)
            if index is None:
                break
            self.runs.pop(index)
            self.history.removeItem(index)
        self.render()

    def render(self, *_):
        index = self.history.currentIndex()
        if not 0 <= index < len(self.runs):
            return
        run = self.runs[index]
        task = run.task
        multiple = len(self.runs) > 1
        self.history.setVisible(multiple)
        self.history_space.setVisible(multiple)
        self.run_name.setVisible(not multiple)
        self.separator.show()
        name = self.history.currentText()
        if self.run_name.full_text != name:
            self.run_name.full_text = name
            self.run_name.setToolTip(name)
            self.run_name.update_text()
        self.source.setVisible(self.open)
        invocation = task.command["script"]
        if invocation != self.invocation.toolTip():
            self.invocation.full_text = " ".join(invocation.splitlines())
            self.invocation.setToolTip(invocation)
            self.invocation.update_text()
        self.status.setText(task.status)
        self.console.setPlaceholderText("No output." if run.complete else "Waiting for output…")
        self.stop_button.setVisible(not run.complete)
        self.stop_button.setText("Stop" if task.machine["id"] == LOCAL else "Disconnect")
        self.stop_button.setEnabled(not task.stop.is_set())
        key = (task, task.revision)
        if self.open and key != self.render_key:
            same_run = self.render_key is not None and self.render_key[0] is task
            self.update_text(task.output(), same_run)
            self.render_key = key

    def update_text(self, text, same_run):
        horizontal = self.console.horizontalScrollBar()
        vertical = self.console.verticalScrollBar()
        x = horizontal.value() if same_run else 0
        y = vertical.value()
        follow = not same_run or y == vertical.maximum()
        if same_run and text.startswith(self.rendered_text):
            # A document cursor can append without pulling the viewport to a long line's end.
            writer = QTextCursor(self.console.document())
            writer.movePosition(QTextCursor.MoveOperation.End)
            writer.insertText(text[len(self.rendered_text):])
        else:
            self.console.setPlainText(text)
        self.rendered_text = text
        vertical.setValue(vertical.maximum() if follow else y)
        horizontal.setValue(x)

    def stop_current(self):
        index = self.history.currentIndex()
        if 0 <= index < len(self.runs):
            self.runs[index].task.stop.set()
            self.render()
