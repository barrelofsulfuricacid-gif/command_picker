import os
import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton

from command_picker.__main__ import application
from command_picker.dialogs import CommandDialog, ConnectionDialog
from command_picker.library import Library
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
