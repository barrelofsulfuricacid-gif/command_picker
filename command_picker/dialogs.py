import getpass
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from .library import ALL_SYSTEMS, SHELLS, SYSTEMS, UNIX, current_system
from .style import monospace


def combo(items, selected=None):
    widget = QComboBox()
    widget.addItems(items)
    if selected in items:
        widget.setCurrentText(selected)
    return widget


class Form(QDialog):
    def __init__(self, parent, title, save_text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(430)
        self.resize(500, self.height())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        heading = QLabel(title)
        heading.setObjectName("machinesTitle")
        layout.addWidget(heading)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setHorizontalSpacing(18)
        self.form.setVerticalSpacing(12)
        layout.addLayout(self.form)
        self.message = QLabel()
        self.message.setObjectName("error")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.message.hide()
        self.footer = QHBoxLayout()
        self.footer.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.footer.addWidget(cancel)
        save = QPushButton(save_text)
        save.setObjectName("primary")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        self.footer.addWidget(save)
        layout.addLayout(self.footer)

    def invalid(self, message, widget):
        self.message.setText(message)
        self.message.show()
        widget.setFocus()


class SettingsDialog(Form):
    def __init__(self, parent, wrap):
        super().__init__(parent, "Settings", "Save")
        self.wrap = QCheckBox("Wrap long output lines")
        self.wrap.setChecked(wrap)
        self.form.addRow("Output", self.wrap)
        self.adjustSize()


class CommandDialog(Form):
    def __init__(self, parent, categories, command=None, initial_category=None):
        super().__init__(parent, "Edit command" if command else "New command", "Save command")
        c = command or {}
        self.name = QLineEdit(c.get("name", ""))
        self.category = combo([g["name"] for g in categories])
        self.category.setEditable(True)
        self.category.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.category.setToolTip("Select a category or type a new name.")
        self.category.setCurrentText(next((g["name"] for g in categories
                                           if g["id"] == c.get("category", initial_category)),
                                          self.category.currentText()))
        self.system = combo((*SYSTEMS, UNIX, ALL_SYSTEMS), c.get("system", current_system()))
        self.shell = combo(SHELLS[self.system.currentText()], c.get("shell"))
        self.system.currentTextChanged.connect(self.refresh_shells)
        self.shell.setToolTip("Automatic uses PowerShell on Windows and sh on Linux and macOS.")
        self.script = QPlainTextEdit()
        self.script.setPlainText(c.get("script", ""))
        self.script.setFont(monospace())
        self.script.setMinimumHeight(94)
        self.script.setTabChangesFocus(True)
        self.cwd = QLineEdit(c.get("cwd", ""))
        self.cwd.setPlaceholderText("Home directory")
        self.form.addRow("&Name", self.name)
        self.form.addRow("&Category", self.category)
        self.form.addRow("Operating &systems", self.system)
        self.form.addRow("&Shell", self.shell)
        self.form.addRow("C&ommand", self.script)
        self.form.addRow("Working &directory", self.cwd)
        self.name.setFocus()

    def refresh_shells(self, system):
        previous = self.shell.currentText()
        self.shell.clear()
        self.shell.addItems(SHELLS[system])
        if previous in SHELLS[system]:
            self.shell.setCurrentText(previous)

    def accept(self):
        for value, widget, message in [(self.name.text(), self.name, "Enter a command name."),
                                       (self.category.currentText(), self.category, "Enter a category name."),
                                       (self.script.toPlainText(), self.script, "Enter the command to run.")]:
            if not value.strip():
                return self.invalid(message, widget)
        super().accept()

    def values(self):
        return dict(name=self.name.text().strip(), system=self.system.currentText(), script=self.script.toPlainText(),
                    shell=self.shell.currentText(), cwd=self.cwd.text().strip())


class ConnectionDialog(Form):
    def __init__(self, parent, test_connection, machine=None):
        super().__init__(parent, "Edit SSH connection" if machine else "New SSH connection", "Save connection")
        self.test_connection = test_connection
        m = machine or {}
        self.machine_id = m.get("id", -1)
        self.name = QLineEdit(m.get("name", ""))
        self.name.setPlaceholderText("Build server")
        self.host = QLineEdit(m.get("host", ""))
        self.host.setPlaceholderText("Hostname or IP address")
        self.user = QLineEdit(m.get("username", getpass.getuser()))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(m.get("port", 22))
        self.system = combo(SYSTEMS, m.get("os", "Linux"))
        self.auth = combo(["Automatic", "Key file", "Password"], m.get("auth"))
        self.auth.setToolTip("Automatic uses your SSH agent and standard keys in ~/.ssh.")
        self.keyfile = QLineEdit(m.get("keyfile", ""))
        key_row = QWidget()
        line = QHBoxLayout(key_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.keyfile)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse_key)
        line.addWidget(browse)
        for label, widget in [("&Name", self.name), ("&Host", self.host), ("&User", self.user),
                              ("&Port", self.port), ("Operating &system", self.system),
                              ("&Authentication", self.auth), ("Private &key", key_row)]:
            self.form.addRow(label, widget)
        self.auth.currentTextChanged.connect(lambda mode: self.form.setRowVisible(key_row, mode == "Key file"))
        self.form.setRowVisible(key_row, self.auth.currentText() == "Key file")
        test = QPushButton("Test connection")
        test.clicked.connect(self.test)
        self.footer.insertWidget(0, test)
        self.name.setFocus()

    def browse_key(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a private key", str(Path.home() / ".ssh"))
        if path:
            self.keyfile.setText(path)

    def valid(self, saving):
        for field, message in [(self.host, "Enter a hostname or IP address."), (self.user, "Enter an SSH user.")]:
            if not field.text().strip():
                self.invalid(message, field)
                return False
        if saving and not self.name.text().strip():
            self.name.setText(self.host.text().strip())
        if self.auth.currentText() == "Key file" and not Path(self.keyfile.text()).expanduser().is_file():
            self.invalid("Choose an existing private key file.", self.keyfile)
            return False
        self.message.hide()
        return True

    def test(self):
        if self.valid(False):
            self.test_connection(self.values(), self)

    def accept(self):
        if self.valid(True):
            super().accept()

    def values(self):
        return dict(id=self.machine_id, name=self.name.text().strip() or self.host.text().strip(),
                    host=self.host.text().strip(), username=self.user.text().strip(), port=self.port.value(),
                    os=self.system.currentText(), auth=self.auth.currentText(), keyfile=self.keyfile.text().strip())
