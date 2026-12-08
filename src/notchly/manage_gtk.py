#!/usr/bin/python3
"""Janela de rotinas e agendas em GTK4 (par do manage_qt.py). A lógica está em manage_core.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

# O setup_wizard carrega as fontes e escolhe a versão do GTK antes de qualquer texto
from setup_wizard import CSS, card, label, pill  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from notchly import cloudcal, config, manage_core as core  # noqa: E402

EXTRA_CSS = """
.wizard .account-name { font-family: "Bricolage Grotesque", Onest, sans-serif; font-size: 20px;
    font-weight: 700; color: #eef2f8; }
"""


def vbox(spacing=10, **kwargs):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **kwargs)


def padded(box, around=14):
    for side in ("top", "bottom", "start", "end"):
        getattr(box, f"set_margin_{side}")(around)
    return box


def scrolled(child):
    area = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
    area.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    area.set_child(child)
    return area


def clear(box):
    child = box.get_first_child()
    while child is not None:
        box.remove(child)
        child = box.get_first_child()


def combo(items, current, changed):
    """items: [(dado, texto)]; `changed(dado)` quando o usuário troca."""
    widget = Gtk.DropDown.new_from_strings([text for _, text in items])
    keys = [key for key, _ in items]
    widget.set_selected(keys.index(current) if current in keys else 0)
    widget.connect("notify::selected", lambda w, _: changed(keys[w.get_selected()]))
    return widget


def entry(text, placeholder="", secret=False, changed=None):
    widget = Gtk.Entry(text=str(text), placeholder_text=placeholder, hexpand=True)
    widget.set_visibility(not secret)
    if changed:
        widget.connect("changed", lambda w: changed(w.get_text()))
    return widget


class Window(Gtk.ApplicationWindow):

    def __init__(self, app, language, model=None, connector=None):
        super().__init__(application=app)
        self.T = core.texts(language)
        self.model = model or core.Routines(language=language)
        self.connector = connector or core.Connector()
        self.selected = 0
        self.discard = False
        self.errors = {}
        self.typed = {}
        self.add_css_class("wizard")
        self.set_title(self.T["title"])
        self.set_default_size(920, 660)

        root = padded(vbox(12), 22)
        tabs = Gtk.Box(spacing=8)
        self.tab_buttons = []
        for name in ("routines", "calendars"):
            button = pill(self.T[name], small=True)
            button.connect("clicked", lambda _, n=name: self.show_tab(n))
            self.tab_buttons.append((name, button))
            tabs.append(button)
        root.append(tabs)
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_named(self.routines_page(), "routines")
        self.accounts_box = padded(vbox(10), 4)
        self.accounts_box.set_margin_end(18)
        self.stack.add_named(scrolled(self.accounts_box), "calendars")
        root.append(self.stack)
        self.set_child(root)
        self.draw_accounts()
        self.show_tab("routines")
        self.connect("close-request", self.on_close)

    def show_tab(self, name):
        self.stack.set_visible_child_name(name)
        for other, button in self.tab_buttons:
            (button.add_css_class if other == name else button.remove_css_class)("primary")

    # ---------- rotinas ----------

    def routines_page(self):
        page = vbox(10)
        page.append(label(self.T["routines_lead"], "hint"))
        columns = Gtk.Box(spacing=16, vexpand=True)
        side = vbox(8)
        side.set_size_request(230, -1)
        side.set_hexpand(False)
        self.list_box = vbox(6)
        area = scrolled(self.list_box)
        area.set_hexpand(False)
        side.append(area)
        new = pill(self.T["new_routine"], small=True)
        new.connect("clicked", lambda _: self.add_routine())
        side.append(new)
        columns.append(side)
        self.editor = padded(vbox(10), 4)
        columns.append(scrolled(self.editor))
        page.append(columns)
        bottom = Gtk.Box(spacing=12)
        self.status = label("", "hint")
        self.status.set_hexpand(True)
        bottom.append(self.status)
        save = pill(self.T["save"], primary=True)
        save.connect("clicked", lambda _: self.save())
        bottom.append(save)
        page.append(bottom)
        self.draw_routines()
        return page

    def say(self, text, ok=True):
        self.status.set_text(text)
        self.status.remove_css_class("bad" if ok else "ok")
        self.status.add_css_class("ok" if ok else "bad")

    def draw_routines(self):
        self.selected = min(self.selected, len(self.model.items) - 1)
        clear(self.list_box)
        self.list_buttons = []
        for number, item in enumerate(self.model.items):
            button = pill(item["name"] or "—", primary=number == self.selected, small=True)
            button.connect("clicked", lambda _, n=number: self.select(n))
            self.list_box.append(button)
            self.list_buttons.append(button)
        self.draw_editor()

    def select(self, number):
        self.selected = number
        self.draw_routines()

    def add_routine(self):
        self.selected = self.model.add(self.T["routine"])
        self.draw_routines()

    def draw_editor(self):
        clear(self.editor)
        if self.selected < 0:
            self.editor.append(label(self.T["no_routines"], "hint"))
            return
        item = self.model.items[self.selected]
        self.editor.append(label(self.T["name"], "field-label"))
        self.editor.append(entry(item["name"], changed=lambda text: self.rename(item, text)))
        self.editor.append(label(self.T["steps"], "field-label"))
        for number, step in enumerate(item["steps"]):
            self.editor.append(self.step_row(item, number, step))
        kinds = [("", "＋ " + self.T["add_step"])] + [(kind, self.T[kind]) for kind in core.KINDS]
        # depois do sinal: refazer o editor destrói o próprio seletor
        add = combo(kinds, "", lambda kind: GLib.idle_add(self.add_step, item, kind))
        add.set_sensitive(len(item["steps"]) < core.routines.MAX_STEPS)
        self.editor.append(add)
        delete = pill(self.T["delete"], small=True)
        delete.set_halign(Gtk.Align.START)

        def confirm(button):
            if button.get_label() != self.T["delete_confirm"]:
                button.set_label(self.T["delete_confirm"])
                return
            self.model.items.remove(item)
            self.draw_routines()

        delete.connect("clicked", confirm)
        self.editor.append(delete)

    def rename(self, item, text):
        item["name"] = text
        self.list_buttons[self.selected].set_label(text or "—")

    def add_step(self, item, kind):
        if kind:
            item["steps"].append(core.new_step(kind))
            self.draw_editor()
        return False

    def move(self, item, number, offset):
        steps = item["steps"]
        steps[number + offset], steps[number] = steps[number], steps[number + offset]
        self.draw_editor()

    def remove_step(self, item, number):
        del item["steps"][number]
        self.draw_editor()

    def step_row(self, item, number, step):
        kind = core.kind_of(step)
        box = card()
        row = padded(Gtk.Box(spacing=10), 8)
        box.append(row)
        title = label(f"{number + 1}. {self.T[kind]}", "setting-title", wrap=False)
        title.set_size_request(190, -1)
        row.append(title)
        field = core.KINDS.get(kind)
        value = core.value_of(step, kind) if field else None
        if kind == "custom":
            text = label(core.describe(step), "hint")
            text.set_hexpand(True)
            row.append(text)
        elif field is None:
            row.append(Gtk.Box(hexpand=True))
        elif field[1] == "media":
            box_ = combo([(key, self.T[key]) for key in core.MEDIA], value,
                         lambda chosen: core.set_value(step, kind, chosen))
            box_.set_hexpand(True)
            row.append(box_)
        else:
            numeric = field[1] in ("percent", "seconds")
            top = 100 if field[1] == "percent" else core.routines.MAX_WAIT

            def changed(text, numeric=numeric, top=top):
                if numeric:
                    text = min(int(text), top) if text.isdigit() else ""
                core.set_value(step, kind, text)

            row.append(entry(value, self.T[field[2]] if field[2] else "", changed=changed))
        for symbol, enabled, action in (
                ("↑", number > 0, lambda: self.move(item, number, -1)),
                ("↓", number < len(item["steps"]) - 1, lambda: self.move(item, number, 1)),
                ("✕", True, lambda: self.remove_step(item, number))):
            button = pill(symbol, small=True)
            button.set_sensitive(enabled)
            button.connect("clicked", lambda _, run=action: run())
            row.append(button)
        return box

    def save(self):
        ok, message = self.model.save(self.T)
        self.say(message, ok)
        if ok:
            self.draw_routines()

    def on_close(self, _window):
        if self.model.dirty and not self.discard:
            self.discard = True
            self.show_tab("routines")
            self.say(self.T["unsaved"], False)
            return True       # não fecha desta vez
        for provider in cloudcal.PROVIDERS:
            self.connector.cancel(provider)
        return False

    # ---------- agendas ----------

    def draw_accounts(self):
        box = self.accounts_box
        clear(box)
        box.append(label(self.T["calendars_lead"], "hint"))
        connected = self.connector.store.all()
        box.append(label(self.T["new_events"], "field-label"))
        box.append(combo([("local", self.T["local"])] + [(p, cloudcal.NAMES[p]) for p in connected],
                         self.connector.store.write_target(), self.connector.store.set_write_target))
        for provider in cloudcal.PROVIDERS:
            box.append(self.account_card(provider, connected.get(provider)))
        return False

    def account_card(self, provider, account):
        outer = card()
        inner = padded(vbox(8), 16)
        outer.append(inner)
        head = Gtk.Box(spacing=12)
        name = label(cloudcal.NAMES[provider], "account-name", wrap=False)
        name.set_hexpand(True)
        head.append(name)
        busy = self.connector.busy(provider)
        if account:
            head.append(label(self.T["connected"].format(n=len(account.get("calendars", []))), "hint ok", wrap=False))
        else:
            head.append(label(self.T["not_connected"], "hint", wrap=False))
        inner.append(head)

        if account:
            if self.errors.get(provider):      # login vencido: desconectar e conectar de novo
                inner.append(label(self.T["failed"].format(error=self.errors[provider]), "hint bad"))
            writable = [(c["id"], c["name"]) for c in account.get("calendars", []) if c["writable"]]
            if writable:
                inner.append(label(self.T["write_calendar"], "hint"))
                inner.append(combo(writable, account.get("write_calendar"),
                                   lambda chosen: self.connector.set_write_calendar(provider, chosen)))
            button = pill(self.T["disconnect"], small=True)
            button.set_halign(Gtk.Align.START)
            button.connect("clicked", lambda _: self.disconnect(provider))
            inner.append(button)
            return outer

        inner.append(label(self.T[f"help_{provider}"], "hint"))
        fields = {}
        for key, text, secret in core.FIELDS[provider]:
            widget = entry(self.typed.get((provider, key), ""), self.T[text], secret,
                           lambda value, k=key: self.typed.__setitem__((provider, k), value))
            widget.set_sensitive(not busy)
            fields[key] = widget
            inner.append(widget)
        if busy:
            inner.append(label(self.T["connecting" if provider == "icloud" else "waiting"], "hint"))
        elif self.errors.get(provider):
            inner.append(label(self.T["failed"].format(error=self.errors[provider]), "hint bad"))
        buttons = Gtk.Box(spacing=8)
        if busy:
            cancel = pill(self.T["cancel"], small=True)
            cancel.set_sensitive(provider != "icloud")
            cancel.connect("clicked", lambda _: self.connector.cancel(provider))
            buttons.append(cancel)
        else:
            connect = pill(self.T["connect"], primary=True, small=True)
            connect.connect("clicked", lambda _: self.connect_account(
                provider, {key: widget.get_text() for key, widget in fields.items()}))
            buttons.append(connect)
        page = pill(self.T["open_page"], small=True)
        page.connect("clicked", lambda _: core.open_browser(core.HELP_PAGES[provider]))
        buttons.append(page)
        inner.append(buttons)
        return outer

    def refresh_accounts(self):
        self.connector.refresh(lambda provider, error: GLib.idle_add(self.connected, provider, error))

    def connect_account(self, provider, values):
        self.errors.pop(provider, None)
        self.connector.connect(provider, values, lambda error: GLib.idle_add(self.connected, provider, error))
        self.draw_accounts()

    def connected(self, provider, error):
        if error:
            self.errors[provider] = error
        elif self.connector.store.get(provider):
            for key, _, _ in core.FIELDS[provider]:
                self.typed.pop((provider, key), None)
        self.draw_accounts()
        return False

    def disconnect(self, provider):
        self.errors.pop(provider, None)
        self.connector.disconnect(provider)
        self.draw_accounts()


def apply_css():
    css = Gtk.CssProvider()
    css.load_from_string(CSS + EXTRA_CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    settings = Gtk.Settings.get_default()
    if settings:
        settings.set_property("gtk-application-prefer-dark-theme", True)


class ManageApp(Gtk.Application):

    def __init__(self):
        super().__init__(application_id="local.notchly.manage", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def do_activate(self):
        apply_css()
        window = Window(self, config.load().get("language", "en-US"))
        window.present()
        window.refresh_accounts()


if __name__ == "__main__":
    sys.exit(ManageApp().run([sys.argv[0]]))
