#!/usr/bin/python3
"""Janela de rotinas e agendas em Qt (par do manage_gtk.py). A lógica está em manage_core.py."""

import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLineEdit, QMainWindow,  # noqa: E402
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from notchly import cloudcal, config, manage_core as core, system  # noqa: E402
from notchly.catalog import APP_ID  # noqa: E402
from notchly.wizard_core import logo_path  # noqa: E402
from qt_common import mac_activate, mac_hide_from_dock  # noqa: E402
from wizard_qt import Background, Dispatcher, apply_theme, frame, label, pill, restyle  # noqa: E402


def entry(text="", placeholder="", secret=False):
    widget = QLineEdit(str(text))
    widget.setPlaceholderText(placeholder)
    if secret:
        widget.setEchoMode(QLineEdit.EchoMode.Password)
    return widget


def combo(items, current):
    """items: [(dado, texto)]."""
    widget = QComboBox()
    for data, text in items:
        widget.addItem(text, data)
    widget.setCurrentIndex(max(widget.findData(current), 0))
    return widget


def scrolled():
    body = QWidget()
    column = QVBoxLayout(body)
    column.setContentsMargins(4, 4, 12, 12)
    column.setSpacing(10)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(body)
    return area, column


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


class Window(QMainWindow):

    def __init__(self, language, model=None, connector=None):
        super().__init__()
        self.T = core.texts(language)
        self.model = model or core.Routines(language=language)
        self.connector = connector or core.Connector()
        self.ui = Dispatcher()
        self.selected = 0
        self.discard = False
        self.errors = {}          # provedor -> último erro de login
        self.typed = {}           # (provedor, campo) -> texto, para sobreviver ao redesenho
        self.setWindowTitle(self.T["title"])
        self.resize(920, 660)

        root = Background()
        column = QVBoxLayout(root)
        column.setContentsMargins(28, 22, 28, 18)
        column.setSpacing(12)
        tabs = QHBoxLayout()
        tabs.setSpacing(8)
        self.tab_buttons = []
        for number, key in enumerate(("routines", "calendars")):
            button = pill(self.T[key], small=True)
            button.clicked.connect(lambda _=False, n=number: self.show_tab(n))
            self.tab_buttons.append(button)
            tabs.addWidget(button)
        tabs.addStretch(1)
        column.addLayout(tabs)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.routines_page())
        self.stack.addWidget(self.calendars_page())
        column.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.show_tab(0)

    def show_tab(self, number):
        self.stack.setCurrentIndex(number)
        for index, button in enumerate(self.tab_buttons):
            restyle(button, "primary", index == number)

    # ---------- rotinas ----------

    def routines_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(label(self.T["routines_lead"], "hint"))
        columns = QHBoxLayout()
        columns.setSpacing(16)
        outer.addLayout(columns, 1)

        side = QWidget()
        side.setFixedWidth(230)
        side_column = QVBoxLayout(side)
        side_column.setContentsMargins(0, 0, 0, 0)
        area, self.list_column = scrolled()
        side_column.addWidget(area, 1)
        new = pill(self.T["new_routine"], small=True)
        new.clicked.connect(self.add_routine)
        side_column.addWidget(new)
        columns.addWidget(side)

        area, self.editor = scrolled()
        columns.addWidget(area, 1)

        bottom = QHBoxLayout()
        self.status = label("", "hint")
        bottom.addWidget(self.status, 1)
        self.save_button = pill(self.T["save"], primary=True)
        self.save_button.clicked.connect(self.save)
        bottom.addWidget(self.save_button)
        outer.addLayout(bottom)
        self.draw_routines()
        return page

    def say(self, text, ok=True):
        self.status.setText(text)
        restyle(self.status, "tone", "ok" if ok else "bad")

    def draw_routines(self):
        self.selected = min(self.selected, len(self.model.items) - 1)
        self.draw_list()
        self.draw_editor()

    def draw_list(self):
        clear(self.list_column)
        self.list_buttons = []
        for number, item in enumerate(self.model.items):
            button = pill(item["name"] or "—", primary=number == self.selected, small=True)
            button.clicked.connect(lambda _=False, n=number: self.select(n))
            self.list_column.addWidget(button)
            self.list_buttons.append(button)
        self.list_column.addStretch(1)

    def select(self, number):
        self.selected = number
        self.draw_routines()

    def add_routine(self):
        self.selected = self.model.add(self.T["routine"])
        self.draw_routines()

    def draw_editor(self):
        clear(self.editor)
        if self.selected < 0:
            self.editor.addWidget(label(self.T["no_routines"], "hint"))
            self.editor.addStretch(1)
            return
        item = self.model.items[self.selected]
        self.editor.addWidget(label(self.T["name"], "field"))
        name = entry(item["name"])
        name.textEdited.connect(lambda text: self.rename(item, text))
        self.editor.addWidget(name)
        self.editor.addWidget(label(self.T["steps"], "field"))
        for number, step in enumerate(item["steps"]):
            self.editor.addWidget(self.step_row(item, number, step))

        add = combo([("", "＋ " + self.T["add_step"])] + [(kind, self.T[kind]) for kind in core.KINDS], "")
        add.activated.connect(lambda index, box=add: self.add_step(item, box.itemData(index)))
        add.setEnabled(len(item["steps"]) < core.routines.MAX_STEPS)
        self.editor.addWidget(add)
        self.editor.addSpacing(8)
        delete = pill(self.T["delete"], small=True)

        def confirm():
            if delete.text() != self.T["delete_confirm"]:
                delete.setText(self.T["delete_confirm"])
                return
            self.model.items.remove(item)
            self.draw_routines()

        delete.clicked.connect(confirm)
        self.editor.addWidget(delete, 0, Qt.AlignmentFlag.AlignLeft)
        self.editor.addStretch(1)

    def rename(self, item, text):
        item["name"] = text
        self.list_buttons[self.selected].setText((text or "—").replace("&", "&&"))

    def add_step(self, item, kind):
        if kind:
            item["steps"].append(core.new_step(kind))
            self.draw_editor()

    def move(self, item, number, offset):
        steps = item["steps"]
        steps[number + offset], steps[number] = steps[number], steps[number + offset]
        self.draw_editor()

    def remove_step(self, item, number):
        del item["steps"][number]
        self.draw_editor()

    def step_row(self, item, number, step):
        kind = core.kind_of(step)
        row = frame("card", QHBoxLayout, margins=(14, 8, 10, 8), spacing=10)
        title = label(f"{number + 1}. {self.T[kind]}", "setting", wrap=False)
        title.setFixedWidth(190)
        row.layout().addWidget(title)
        field = core.KINDS.get(kind)
        value = core.value_of(step, kind) if field else None
        if kind == "custom":
            row.layout().addWidget(label(core.describe(step), "hint"), 1)
        elif field is None:
            row.layout().addStretch(1)
        elif field[1] == "media":
            box = combo([(key, self.T[key]) for key in core.MEDIA], value)
            box.currentIndexChanged.connect(lambda _, b=box: core.set_value(step, kind, b.currentData()))
            row.layout().addWidget(box, 1)
        else:
            numeric = field[1] in ("percent", "seconds")
            widget = entry(value, self.T[field[2]] if field[2] else "")
            top = 100 if field[1] == "percent" else core.routines.MAX_WAIT

            def changed(text, numeric=numeric, top=top):
                if numeric:
                    text = min(int(text), top) if text.isdigit() else ""
                core.set_value(step, kind, text)

            widget.textEdited.connect(changed)
            row.layout().addWidget(widget, 1)
        for symbol, enabled, action in (
                ("↑", number > 0, lambda: self.move(item, number, -1)),
                ("↓", number < len(item["steps"]) - 1, lambda: self.move(item, number, 1)),
                ("✕", True, lambda: self.remove_step(item, number))):
            button = pill(symbol, small=True)
            button.setFixedWidth(44)
            button.setEnabled(enabled)
            button.clicked.connect(lambda _=False, run=action: run())
            row.layout().addWidget(button)
        return row

    def save(self):
        ok, message = self.model.save(self.T)
        self.say(message, ok)
        if ok:
            self.draw_routines()

    def closeEvent(self, event):
        if self.model.dirty and not self.discard:
            self.discard = True
            self.show_tab(0)
            self.say(self.T["unsaved"], False)
            event.ignore()
            return
        for provider in cloudcal.PROVIDERS:
            self.connector.cancel(provider)
        event.accept()

    # ---------- agendas ----------

    def calendars_page(self):
        area, self.accounts_column = scrolled()
        self.draw_accounts()
        return area

    def draw_accounts(self):
        column = self.accounts_column
        clear(column)
        column.addWidget(label(self.T["calendars_lead"], "hint"))
        connected = self.connector.store.all()
        column.addWidget(label(self.T["new_events"], "field"))
        target = combo([("local", self.T["local"])] + [(p, cloudcal.NAMES[p]) for p in connected],
                       self.connector.store.write_target())
        target.activated.connect(lambda index, box=target: self.connector.store.set_write_target(box.itemData(index)))
        column.addWidget(target)
        for provider in cloudcal.PROVIDERS:
            column.addWidget(self.account_card(provider, connected.get(provider)))
        column.addStretch(1)

    def account_card(self, provider, account):
        card = frame("card", margins=(18, 14, 18, 16), spacing=8)
        inner = card.layout()
        head = QHBoxLayout()
        head.addWidget(label(cloudcal.NAMES[provider], "brand", wrap=False))
        head.addStretch(1)
        busy = self.connector.busy(provider)
        if account:
            state = label(self.T["connected"].format(n=len(account.get("calendars", []))), "hint", wrap=False)
            restyle(state, "tone", "ok")
        else:
            state = label(self.T["not_connected"], "hint", wrap=False)
        head.addWidget(state)
        inner.addLayout(head)

        if account:
            if self.errors.get(provider):      # login vencido: desconectar e conectar de novo
                problem = label(self.T["failed"].format(error=self.errors[provider]), "hint")
                restyle(problem, "tone", "bad")
                inner.addWidget(problem)
            writable = [(c["id"], c["name"]) for c in account.get("calendars", []) if c["writable"]]
            if writable:
                inner.addWidget(label(self.T["write_calendar"], "hint"))
                box = combo(writable, account.get("write_calendar"))
                box.activated.connect(lambda index, b=box: self.connector.set_write_calendar(provider, b.itemData(index)))
                inner.addWidget(box)
            button = pill(self.T["disconnect"], small=True)
            button.clicked.connect(lambda: self.disconnect(provider))
            inner.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
            return card

        inner.addWidget(label(self.T[f"help_{provider}"], "hint"))
        fields = {}
        for key, text, secret in core.FIELDS[provider]:
            widget = entry(self.typed.get((provider, key), ""), self.T[text], secret)
            widget.setEnabled(not busy)
            widget.textEdited.connect(lambda value, k=key: self.typed.__setitem__((provider, k), value))
            fields[key] = widget
            inner.addWidget(widget)
        if busy:
            inner.addWidget(label(self.T["connecting" if provider == "icloud" else "waiting"], "hint"))
        elif self.errors.get(provider):
            problem = label(self.T["failed"].format(error=self.errors[provider]), "hint")
            restyle(problem, "tone", "bad")
            inner.addWidget(problem)
        buttons = QHBoxLayout()
        if busy:
            cancel = pill(self.T["cancel"], small=True)
            cancel.setEnabled(provider != "icloud")
            cancel.clicked.connect(lambda: self.connector.cancel(provider))
            buttons.addWidget(cancel)
        else:
            connect = pill(self.T["connect"], primary=True, small=True)
            connect.clicked.connect(lambda: self.connect_account(
                provider, {key: widget.text() for key, widget in fields.items()}))
            buttons.addWidget(connect)
        page = pill(self.T["open_page"], small=True)
        page.clicked.connect(lambda: core.open_browser(core.HELP_PAGES[provider]))
        buttons.addWidget(page)
        buttons.addStretch(1)
        inner.addLayout(buttons)
        return card

    def refresh_accounts(self):
        self.connector.refresh(lambda provider, error: self.ui.post(self.connected, provider, error))

    def connect_account(self, provider, values):
        self.errors.pop(provider, None)
        self.connector.connect(provider, values, lambda error: self.ui.post(self.connected, provider, error))
        self.draw_accounts()

    def connected(self, provider, error):
        if error:
            self.errors[provider] = error
        elif self.connector.store.get(provider):
            for key, _, _ in core.FIELDS[provider]:
                self.typed.pop((provider, key), None)
        self.draw_accounts()

    def disconnect(self, provider):
        self.errors.pop(provider, None)
        self.connector.disconnect(provider)
        self.draw_accounts()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setDesktopFileName(APP_ID)
    if system.MAC:
        mac_hide_from_dock()
    apply_theme(app)
    logo = logo_path()
    if logo:
        app.setWindowIcon(QIcon(str(logo)))
    window = Window(config.load().get("language", "en-US"))
    window.show()
    window.refresh_accounts()
    if system.MAC:      # aberto pelo app sem ícone no Dock: sem isto a janela fica atrás
        window.raise_()
        window.activateWindow()
        mac_activate(app)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
