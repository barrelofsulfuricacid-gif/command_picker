import platform
import sqlite3

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QInputDialog, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from .dialogs import CommandDialog, ConnectionDialog, SettingsDialog
from .library import LOCAL, SORTS, compatible
from .output import Output, test_connection
from .style import icon
from .widgets import (CategoryButton, CommandButton, Elided, MachineButton, clear, glyph,
                      label, rule, tool)


def box(widget, margins=(0, 0, 0, 0), horizontal=False, spacing=0):
    layout = QHBoxLayout(widget) if horizontal else QVBoxLayout(widget)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def scroller(name):
    scroll = QScrollArea()
    scroll.setObjectName(name)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content = QWidget()
    content.setObjectName(name + "Content")
    scroll.setWidget(content)
    return scroll, box(content)


def context(button, callback):
    button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    button.customContextMenuRequested.connect(lambda point: callback(button.mapToGlobal(point)))


class Window(QMainWindow):
    def __init__(self, library):
        super().__init__()
        self.lib = library
        self.selected = int(library.pref("machine", LOCAL))
        self.sort = library.pref("sort", "Recent")
        if self.sort not in SORTS:
            self.sort = "Recent"
        self.folded = set()
        self.output_height = int(library.pref("outputHeight", "190"))
        self.closing = False
        self.setWindowTitle("Command Picker")
        self.setWindowIcon(icon("terminal", size=64))
        self.setMinimumSize(680, 430)
        self.resize(1024, 682)
        root = QWidget()
        root.setObjectName("main")
        self.setCentralWidget(root)
        page = box(root)
        notice = self.statusBar()
        notice.setSizeGripEnabled(False)
        notice.hide()
        notice.messageChanged.connect(lambda message: notice.setVisible(bool(message)))
        brand = QFrame()
        brand.setObjectName("brand")
        brand.setFixedHeight(41)
        brand_line = box(brand, (23, 0, 16, 0), True, 13)
        brand_line.addWidget(glyph("terminal", 28))
        brand_line.addWidget(label("Command Picker", "brandName"))
        brand_line.addStretch()
        brand_line.addWidget(tool("Settings", self.settings))
        page.addWidget(brand)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        page.addLayout(body, 1)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        side = box(self.sidebar, (6, 0, 6, 7))
        title = label("Machines", "machinesTitle")
        title.setContentsMargins(11, 1, 0, 0)
        title.setFixedHeight(51)
        side.addWidget(title)
        scroll, self.machine_list = scroller("machineScroll")
        side.addWidget(scroll, 1)
        side.addWidget(rule())
        add_ssh = tool("  SSH connection", lambda: self.connection(), "plus", "ssh")
        add_ssh.setFixedHeight(50)
        add_ssh.setStyleSheet("padding-left: 12px;")
        side.addWidget(add_ssh)
        body.addWidget(self.sidebar)
        pane = QWidget()
        pane.setObjectName("main")
        main = box(pane)
        body.addWidget(pane, 1)
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(85)
        head = box(header, (26, 9, 18, 10))
        self.heading = Elided("", "heading")
        self.subtitle = Elided("", "subTitle")
        head.addWidget(self.heading)
        head.addWidget(self.subtitle)
        main.addWidget(header)
        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        toolbar.setFixedHeight(55)
        controls = box(toolbar, (17, 0, 8, 0), True, 10)
        controls.addWidget(tool(" New command", lambda: self.command(), "plus"))
        controls.addWidget(tool(" New category", lambda: self.category(), "folder"))
        controls.addWidget(rule(vertical=True))
        self.sort_button = tool("", self.sort_menu, name="sort")
        controls.addWidget(self.sort_button)
        controls.addStretch()
        main.addWidget(toolbar)
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(2)
        table = QWidget()
        table.setObjectName("main")
        table_layout = box(table)
        columns = QWidget()
        columns.setFixedHeight(43)
        line = box(columns, (22, 0, 24, 0), True)
        line.addWidget(label("Command", "columns"))
        line.addStretch()
        line.addWidget(label("Last used", "columns"))
        table_layout.addWidget(columns)
        self.scroll, self.rows = scroller("rows")
        table_layout.addWidget(self.scroll, 1)
        self.splitter.addWidget(table)
        self.output = Output(library)
        self.splitter.addWidget(self.output)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.output.usageChanged.connect(self.render_rows)
        self.output.expandedChanged.connect(self.output_size)
        self.splitter.splitterMoved.connect(self.remember_output_size)
        main.addWidget(self.splitter, 1)
        self.reload()
        geo = library.pref("geometry", "")
        if geo:
            self.restoreGeometry(QByteArray.fromHex(geo.encode()))
        self.output.set_open(library.pref("outputOpen", "0") == "1")

    def output_size(self, opened):
        height = self.splitter.height()
        size = min(self.output_height, max(110, height - 70)) if opened else 38
        self.splitter.setSizes([max(1, height - size), size])

    def remember_output_size(self, *_):
        if self.output.open:
            self.output_height = self.splitter.sizes()[1]

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self.sidebar.setFixedWidth(max(176, min(260, round(event.size().width() * .212))))
        if hasattr(self, "output") and self.output.open and event.size().height() < 510:
            QTimer.singleShot(0, self.fit_compact_output)

    def fit_compact_output(self):
        if self.output.open and self.height() < 510:
            height = self.splitter.height()
            size = min(max(110, height // 3), self.output.height())
            self.splitter.setSizes([max(1, height - size), size])

    def reload(self):
        machines = self.lib.machines()
        self.machine = next((m for m in machines if m["id"] == self.selected), machines[0])
        self.selected = self.machine["id"]
        clear(self.machine_list)
        for machine in machines:
            button = MachineButton(machine, machine["id"] == self.selected)
            button.clicked.connect(lambda _, key=machine["id"]: self.select(key))
            if machine["id"] != LOCAL:
                context(button, lambda point, m=machine: self.machine_menu(m, point))
            self.machine_list.addWidget(button)
        self.machine_list.addStretch()
        m = self.machine
        host = platform.node() if self.selected == LOCAL else f'{m["username"]}@{m["host"]}'
        if self.selected != LOCAL and m["port"] != 22:
            host += f':{m["port"]}'
        for widget, value in [(self.heading, m["name"]), (self.subtitle, f'{host} · {m["os"]}')]:
            widget.full_text = value
            widget.setToolTip(value)
            widget.update_text()
        self.render_rows()

    def select(self, identifier):
        self.selected = identifier
        self.lib.set_pref("machine", identifier)
        self.reload()
        self.scroll.verticalScrollBar().setValue(0)

    def render_rows(self):
        position = self.scroll.verticalScrollBar().value()
        clear(self.rows)
        self.sort_button.setText(f"  Sort: {self.sort}  ⌄  ")
        for category, commands in self.lib.groups(self.machine, self.sort):
            group = category["id"]
            expanded = (self.selected, group) not in self.folded
            heading = CategoryButton(category["name"], expanded)
            heading.clicked.connect(lambda _, g=group: self.fold(g))
            context(heading, lambda point, c=category: self.category_menu(c, point))
            self.rows.addWidget(heading)
            if not expanded:
                continue
            for command in commands:
                row = CommandButton(command, self.machine)
                row.clicked.connect(lambda _, c=command: self.output.launch(self.machine, c))
                context(row, lambda point, c=command: self.command_menu(c, point))
                self.rows.addWidget(row)
                divider = rule()
                self.rows.addWidget(divider)
            if not commands:
                add = tool("   Add a command…", lambda _, g=group: self.command(initial=g))
                self.rows.addWidget(add)
        self.rows.addStretch()
        self.scroll.verticalScrollBar().setValue(position)

    def fold(self, group):
        self.folded.symmetric_difference_update({(self.selected, group)})
        self.render_rows()

    def sort_menu(self):
        menu = QMenu(self)
        for choice in SORTS:
            action = menu.addAction(choice)
            action.setCheckable(True)
            action.setChecked(self.sort == choice)
            action.triggered.connect(lambda _, s=choice: self.change_sort(s))
        menu.exec(self.sort_button.mapToGlobal(self.sort_button.rect().bottomLeft()))

    def change_sort(self, sort):
        self.sort = sort
        self.lib.set_pref("sort", sort)
        self.render_rows()

    def settings(self):
        dlg = SettingsDialog(self, self.lib.pref("wrapOutput", "0") == "1")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            wrap = dlg.wrap.isChecked()
            self.lib.set_pref("wrapOutput", int(wrap))
            self.output.set_wrap(wrap)

    def command(self, command=None, initial=None):
        dlg = CommandDialog(self, self.lib.categories(), command, initial)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        name = dlg.category.currentText().strip()
        category = next((x["id"] for x in self.lib.categories() if x["name"].casefold() == name.casefold()), None)
        try:
            category = category or self.lib.category(name)
            values = dict(dlg.values(), category=category)
            self.lib.save_command(values, command["id"] if command else None)
            self.folded.discard((self.selected, category))
            if not compatible(values, self.machine):
                self.statusBar().showMessage(f'Saved “{values["name"]}” for {values["system"]} machines.', 5500)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Save command", str(error))
        self.render_rows()

    def command_menu(self, cmd, point):
        menu = QMenu(self)
        menu.addAction(icon("play"), "Run", lambda: self.output.launch(self.machine, cmd))
        menu.addSeparator()
        menu.addAction(icon("edit"), "Edit command…", lambda: self.command(cmd))
        move = menu.addMenu(icon("folder"), "Move to category")
        for group in self.lib.categories():
            action = move.addAction(group["name"])
            action.setEnabled(group["id"] != cmd["category"])
            action.triggered.connect(lambda _, g=group["id"]: self.move(cmd, g))
        menu.addAction(icon("copy"), "Duplicate", lambda: self.duplicate(cmd))
        menu.addSeparator()
        menu.addAction(icon("delete"), "Delete…", lambda: self.remove("commands", cmd, "command"))
        menu.exec(point)

    def move(self, cmd, category):
        self.lib.save_command(dict(cmd, category=category), cmd["id"])
        self.folded.discard((self.selected, category))
        self.render_rows()

    def duplicate(self, cmd):
        self.lib.save_command(dict(cmd, name=cmd["name"] + " (copy)"))
        self.render_rows()

    def category(self, category=None):
        title = "Rename category" if category else "New category"
        name, ok = QInputDialog.getText(self, title, "Category name", text=category["name"] if category else "")
        if ok:
            try:
                self.lib.category(name, category["id"] if category else None)
            except (ValueError, sqlite3.IntegrityError) as error:
                QMessageBox.warning(self, title, "That category already exists." if isinstance(error, sqlite3.IntegrityError) else str(error))
            self.render_rows()

    def category_menu(self, group, point):
        menu = QMenu(self)
        menu.addAction("New command…", lambda: self.command(initial=group["id"]))
        menu.addAction("Rename category…", lambda: self.category(group))
        menu.addAction("Delete empty category…", lambda: self.remove("categories", group, "category"))
        menu.exec(point)

    def connection(self, m=None):
        dlg = ConnectionDialog(self, lambda machine, parent: test_connection(self.lib, machine, parent), m)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            key = self.lib.save_machine(dlg.values(), m["id"] if m else None)
            self.select(key)

    def machine_menu(self, m, point):
        menu = QMenu(self)
        menu.addAction("Edit connection…", lambda: self.connection(m))
        menu.addAction("Test connection", lambda: test_connection(self.lib, m, self))
        menu.addAction("Remove connection…", lambda: self.remove("machines", m, "connection"))
        menu.exec(point)

    def remove(self, table, item, kind):
        detail = f'Remove the {kind} “{item["name"]}”?'
        if QMessageBox.question(self, "Remove " + kind, detail, QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            try:
                self.lib.remove(table, item["id"])
            except sqlite3.IntegrityError:
                QMessageBox.information(self, "Category in use", "Move or delete its commands before removing this category.")
            self.reload()

    def closeEvent(self, event):
        active = [r for r in self.output.runs if not r.task.done.is_set()]
        if active:
            event.ignore()
            if not self.closing and QMessageBox.question(self, "Commands running",
                    "Stop local commands, disconnect remote runs and close Command Picker?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self.closing = True
            for run in active:
                run.task.stop.set()
            QTimer.singleShot(150, self.close)
            return
        self.lib.set_pref("geometry", bytes(self.saveGeometry().toHex()).decode())
        self.lib.set_pref("outputOpen", int(self.output.open))
        self.lib.set_pref("outputHeight", self.output_height)
        super().closeEvent(event)
