import sqlite3

import paramiko
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QInputDialog,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from .library import LOCAL
from .runner import NewHost, Task
from .style import icon, monospace
from .widgets import Elided, label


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
        self.open = False
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(14, 0, 14, 0)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.toggle = QPushButton("Output")
        self.toggle.setObjectName("tool")
        self.toggle.setFixedHeight(36)
        self.toggle.setIconSize(QSize(16, 16))
        self.toggle.setCheckable(True)
        self.toggle.setAccessibleName("Expand or collapse output")
        self.toggle.clicked.connect(self.set_open)
        header.addWidget(self.toggle)
        self.history = QComboBox()
        self.history.setAccessibleName("Command run")
        self.history.setMaximumWidth(350)
        self.history.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.history.currentIndexChanged.connect(self.render)
        header.addWidget(self.history)
        header.addStretch()
        self.status = label("", "runStatus")
        header.addWidget(self.status)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_current)
        header.addWidget(self.stop_button)
        layout.addLayout(header)
        self.invocation = Elided("", "invocation")
        self.invocation.setFont(monospace())
        self.invocation.setMinimumHeight(28)
        layout.addWidget(self.invocation)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.console.setFont(monospace())
        self.console.setPlaceholderText("Run a command to see its output.")
        layout.addWidget(self.console, 1)
        self.history.hide()
        self.stop_button.hide()
        self.set_open(False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(120)

    def set_open(self, opened):
        self.open = opened
        self.toggle.setChecked(opened)
        self.setProperty("expanded", opened)
        for widget in [self, self.toggle, self.status, self.history]:
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.toggle.setIcon(icon("down" if opened else "right", "#d9e6f2" if opened else "#192d41"))
        self.invocation.setVisible(opened and bool(self.runs))
        self.console.setVisible(opened)
        self.setMinimumHeight(110 if opened else 38)
        self.setMaximumHeight(16777215 if opened else 38)
        self.layout().setContentsMargins(14, 0, 14, 9 if opened else 0)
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
        self.history.show()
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
        self.invocation.setVisible(self.open)
        invocation = {"PowerShell": "PS> ", "cmd": "> "}.get(task.command["shell"], "$ ") + task.command["script"]
        if invocation != self.invocation.toolTip():
            self.invocation.full_text = " ".join(invocation.splitlines())
            self.invocation.setToolTip(invocation)
            self.invocation.update_text()
        self.status.setText(task.status)
        self.stop_button.setVisible(not run.complete)
        self.stop_button.setText("Stop" if task.machine["id"] == LOCAL else "Disconnect")
        self.stop_button.setEnabled(not task.stop.is_set())
        key = (task, task.revision)
        if self.open and key != self.render_key:
            self.render_key = key
            bar = self.console.verticalScrollBar()
            old_position = bar.value()
            follow = old_position == bar.maximum()
            self.console.setPlainText(task.output())
            if follow:
                self.console.moveCursor(QTextCursor.MoveOperation.End)
            else:
                bar.setValue(old_position)

    def stop_current(self):
        index = self.history.currentIndex()
        if 0 <= index < len(self.runs):
            self.runs[index].task.stop.set()
            self.render()
