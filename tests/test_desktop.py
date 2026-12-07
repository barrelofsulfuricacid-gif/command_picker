import os
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QPlainTextEdit, QPushButton

from command_picker.__main__ import application
from command_picker.dialogs import CommandDialog, ConnectionDialog, SettingsDialog
from command_picker.library import ALL_SYSTEMS, Library
from command_picker.output import Attempt, Output
from command_picker.widgets import CommandButton
from command_picker.window import Window


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.lib = Library(Path(self.temp.name) / "db")
        self.window = Window(self.lib)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self.lib.db.close()
        self.temp.cleanup()

    def button(self, text):
        return next(b for b in self.window.findChildren(QPushButton) if b.isVisible() and b.text().strip() == text)

    def test_create_run_collapse_expand(self):
        def fill():
            form = QApplication.activeModalWidget()
            assert isinstance(form, CommandDialog)
            form.name.setText("Panel test")
            form.category.setCurrentText("Checks")
            script = ("Write-Output 'before'\nStart-Sleep -Milliseconds 400\nWrite-Output 'after'"
                      if os.name == "nt" else "echo before; sleep .4; echo after")
            form.script.setPlainText(script)
            form.accept()
        QTimer.singleShot(15, fill)
        self.button("New command").click()
        self.app.processEvents()
        cmd = next(b for b in self.window.findChildren(CommandButton) if b.isVisible()
                   and "Panel test" in b.accessibleName())
        self.assertFalse(self.window.output.open)
        QTest.mouseClick(cmd, Qt.MouseButton.LeftButton)
        panel = self.window.output
        self.assertTrue(panel.open)
        QTest.mouseClick(panel.toggle, Qt.MouseButton.LeftButton)
        self.assertFalse(panel.console.isVisible())
        deadline = time.monotonic() + 12
        while not panel.runs[0].complete and time.monotonic() < deadline:
            QTest.qWait(35)
        QTest.mouseClick(panel.toggle, Qt.MouseButton.LeftButton)
        self.assertTrue(panel.console.isVisible())
        self.assertEqual(panel.status.text(), "Exit 0", panel.console.toPlainText())
        self.assertIn("before", panel.console.toPlainText())
        self.assertIn("after", panel.console.toPlainText())
        self.assertEqual(self.lib.all("SELECT times FROM usage")[0]["times"], 1)

    def test_connection_form_and_command_context_menu(self):
        def fill():
            form = QApplication.activeModalWidget()
            assert isinstance(form, ConnectionDialog)
            form.name.setText("Lab")
            form.host.setText("lab.example")
            form.user.setText("alex")
            form.accept()
        QTimer.singleShot(15, fill)
        self.button("SSH connection").click()
        self.app.processEvents()
        self.assertEqual(self.window.machine["name"], "Lab")
        self.assertEqual(self.window.machine["os"], "Linux")
        row = next(b for b in self.window.findChildren(CommandButton) if b.isVisible())
        found = []
        def inspect():
            menu = QApplication.activePopupWidget()
            if isinstance(menu, QMenu):
                found.extend(a.text() for a in menu.actions())
                menu.close()
        QTimer.singleShot(20, inspect)
        row.customContextMenuRequested.emit(row.rect().center())
        self.assertIn("Edit command…", found)
        self.assertIn("Move to category", found)
        self.assertFalse(self.window.output.runs)

    def test_new_command_can_target_any_platform_from_any_machine(self):
        machines = [self.lib.save_machine(dict(name=name, os="Linux", host=name, username="alex",
                                                port=22, auth="Automatic", keyfile=""))
                    for name in ("lab-a", "lab-b")]
        self.window.select(machines[0])
        def fill():
            form = QApplication.activeModalWidget()
            form.system.setCurrentText("Windows")
            assert form.shell.currentText() == "PowerShell"
            form.system.setCurrentText(ALL_SYSTEMS)
            form.name.setText("Portable Git")
            form.script.setPlainText("git --version")
            form.accept()
        QTimer.singleShot(15, fill)
        self.button("New command").click()
        for m in self.lib.machines():
            self.window.select(m["id"])
            self.app.processEvents()
            self.assertTrue(any(b.isVisible() and "Portable Git" in b.accessibleName()
                                for b in self.window.findChildren(CommandButton)))

    def test_horizontal_anchor_wrap_and_history(self):
        panel = self.window.output
        machine = self.window.machine
        command = self.lib.groups(machine, "Name")[0][1][0]
        long_line = "abcdef1234567890" * 160
        def begin_run():
            with patch.object(Attempt, "start", return_value=True):
                panel.launch(machine, command)
            task = panel.runs[-1].task
            task.done.set()
            task.write(long_line)
            panel.poll()
            self.app.processEvents()
            return task
        first = begin_run()
        h = panel.console.horizontalScrollBar()
        self.assertGreater(h.maximum(), 0)
        self.assertEqual(h.value(), 0)
        h.setValue(40)
        first.write("\n" + long_line)
        panel.render()
        self.app.processEvents()
        self.assertEqual(h.value(), 40)
        begin_run()
        self.assertEqual(h.value(), 0)
        h.setValue(60)
        panel.history.setCurrentIndex(0)
        self.app.processEvents()
        self.assertEqual(h.value(), 0)
        def enable_wrap():
            dlg = QApplication.activeModalWidget()
            assert isinstance(dlg, SettingsDialog)
            dlg.wrap.setChecked(True)
            dlg.accept()
        QTimer.singleShot(15, enable_wrap)
        self.button("Settings").click()
        self.app.processEvents()
        self.assertEqual(h.maximum(), 0)
        self.assertEqual(panel.console.toPlainText(), long_line + "\n" + long_line)
        reopened = Library(Path(self.temp.name) / "db")
        try:
            restored = Output(reopened)
            self.assertEqual(restored.console.lineWrapMode(), QPlainTextEdit.LineWrapMode.WidgetWidth)
            restored.deleteLater()
        finally:
            reopened.db.close()
