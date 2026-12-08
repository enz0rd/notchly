#!/usr/bin/python3
"""
Ícone do Notchly na bandeja do sistema (StatusNotifierItem + DBusMenu).

Implementado direto sobre D-Bus com Gio, sem GTK nem libappindicator, para
funcionar em KDE, Cinnamon, XFCE, Waybar e GNOME (com a extensão AppIndicator).

Protocolo com o motor (JSON, uma mensagem por linha):
  entrada  {"name": "Sofia", "phrase": "ei sofia", "paused": false, "lang": "pt-BR"}
  saída    {"action": "pause" | "resume" | "auto_mode_on" | "auto_mode_off" | "quick_settings" | "settings" | "quit"}
"""

import json
import os
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

ICON_NAME = "notchly"
ICON_DIR = os.environ.get("NOTCHLY_ICON_DIR",
                          str(Path(__file__).resolve().parents[3] / "usr" / "share" / "icons"))

TEXT = {
    "pt": {"listening": "{name} está ouvindo — diga “{phrase}”", "paused": "{name} está pausado",
           "pause": "Pausar escuta", "resume": "Retomar escuta",
           "quick": "Alterar nome e idioma…", "settings": "Todas as configurações…", "quit": "Sair",
           "auto": "Modo automático (comandos seguros sem perguntar)"},
    "en": {"listening": "{name} is listening — say “{phrase}”", "paused": "{name} is paused",
           "pause": "Pause listening", "resume": "Resume listening",
           "quick": "Change name and language…", "settings": "All settings…", "quit": "Quit",
           "auto": "Automatic mode (safe commands without asking)"},
    "es": {"listening": "{name} está escuchando — di “{phrase}”", "paused": "{name} está en pausa",
           "pause": "Pausar", "resume": "Reanudar",
           "quick": "Cambiar nombre e idioma…", "settings": "Todos los ajustes…", "quit": "Salir",
           "auto": "Modo automático (comandos seguros sin preguntar)"},
}

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <method name="ContextMenu"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="Activate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="Scroll"><arg name="delta" type="i" direction="in"/><arg name="orientation" type="s" direction="in"/></method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus"><arg name="status" type="s"/></signal>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="updatesNeeded" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <signal name="LayoutUpdated"><arg type="u" name="revision"/><arg type="i" name="parent"/></signal>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ia{sas})" name="removedProps"/>
    </signal>
  </interface>
</node>
"""

ID_STATUS, ID_SEP1, ID_TOGGLE, ID_QUICK, ID_SETTINGS, ID_SEP2, ID_QUIT, ID_AUTO = range(1, 9)


def send(action):
    print(json.dumps({"action": action}), flush=True)


class Tray:

    def __init__(self):
        self.state = {"name": "Notchly", "phrase": "", "paused": False, "lang": "pt-BR", "auto": False}
        self.revision = 1
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.service = f"org.kde.StatusNotifierItem-{os.getpid()}-1"

        sni = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
        menu = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        self.bus.register_object("/StatusNotifierItem", sni, self.on_sni_call, self.on_sni_prop, None)
        self.bus.register_object("/MenuBar", menu, self.on_menu_call, self.on_menu_prop, None)
        Gio.bus_own_name_on_connection(self.bus, self.service, Gio.BusNameOwnerFlags.NONE, None, None)

        # Registra no "watcher" da bandeja; se ele reiniciar (ex.: plasmashell), registra de novo
        Gio.bus_watch_name_on_connection(self.bus, "org.kde.StatusNotifierWatcher",
                                         Gio.BusNameWatcherFlags.NONE, self.register, None)

    # ---------- textos ----------

    def text(self):
        return TEXT.get(self.state["lang"].split("-")[0], TEXT["en"])

    def status_line(self):
        key = "paused" if self.state["paused"] else "listening"
        return self.text()[key].format(name=self.state["name"], phrase=self.state["phrase"])

    # ---------- StatusNotifierItem ----------

    def register(self, *_):
        try:
            self.bus.call_sync("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                               "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                               GLib.Variant("(s)", (self.service,)), None,
                               Gio.DBusCallFlags.NONE, 3000, None)
        except GLib.Error as error:
            print(f"[tray] não consegui registrar na bandeja: {error.message}", file=sys.stderr, flush=True)

    def on_sni_prop(self, conn, sender, path, iface, prop):
        values = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "notchly"),
            "Title": GLib.Variant("s", f"Notchly — {self.state['name']}"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", ICON_NAME),
            "IconThemePath": GLib.Variant("s", ICON_DIR),
            "AttentionIconName": GLib.Variant("s", ICON_NAME),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", (ICON_NAME, [], f"Notchly — {self.state['name']}",
                                                     self.status_line())),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/MenuBar"),
        }
        return values.get(prop)

    def on_sni_call(self, conn, sender, path, iface, method, params, invocation):
        if method == "Activate":
            send("quick_settings")
        invocation.return_value(None)

    # ---------- DBusMenu ----------

    def items(self):
        t = self.text()
        return [
            (ID_STATUS, {"label": GLib.Variant("s", self.status_line()), "enabled": GLib.Variant("b", False)}),
            (ID_SEP1, {"type": GLib.Variant("s", "separator")}),
            (ID_TOGGLE, {"label": GLib.Variant("s", t["resume"] if self.state["paused"] else t["pause"]),
                         "icon-name": GLib.Variant("s", "media-playback-start" if self.state["paused"]
                                                   else "media-playback-pause")}),
            (ID_AUTO, {"label": GLib.Variant("s", t.get("auto", TEXT["en"]["auto"])),
                       "toggle-type": GLib.Variant("s", "checkmark"),
                       "toggle-state": GLib.Variant("i", 1 if self.state["auto"] else 0)}),
            (ID_QUICK, {"label": GLib.Variant("s", t["quick"]),
                        "icon-name": GLib.Variant("s", "preferences-desktop-locale")}),
            (ID_SETTINGS, {"label": GLib.Variant("s", t["settings"]),
                           "icon-name": GLib.Variant("s", "configure")}),
            (ID_SEP2, {"type": GLib.Variant("s", "separator")}),
            (ID_QUIT, {"label": GLib.Variant("s", t["quit"]),
                       "icon-name": GLib.Variant("s", "application-exit")}),
        ]

    def layout(self):
        children = [GLib.Variant("(ia{sv}av)", (item_id, props, [])) for item_id, props in self.items()]
        root = (0, {"children-display": GLib.Variant("s", "submenu")}, children)
        return GLib.Variant("(u(ia{sv}av))", (self.revision, root))

    def on_menu_prop(self, conn, sender, path, iface, prop):
        return {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", [ICON_DIR]),
        }.get(prop)

    def on_menu_call(self, conn, sender, path, iface, method, params, invocation):
        if method == "GetLayout":
            invocation.return_value(self.layout())
        elif method == "GetGroupProperties":
            ids = params.unpack()[0]
            props = [(i, p) for i, p in self.items() if not ids or i in ids]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (props,)))
        elif method == "GetProperty":
            item_id, name = params.unpack()
            value = dict(self.items()).get(item_id, {}).get(name, GLib.Variant("s", ""))
            invocation.return_value(GLib.Variant("(v)", (value,)))
        elif method == "Event":
            item_id, event = params.unpack()[:2]
            if event == "clicked":
                self.clicked(item_id)
            invocation.return_value(None)
        elif method == "EventGroup":
            for item_id, event, _data, _ts in params.unpack()[0]:
                if event == "clicked":
                    self.clicked(item_id)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            invocation.return_value(None)

    def clicked(self, item_id):
        if item_id == ID_TOGGLE:
            send("resume" if self.state["paused"] else "pause")
        elif item_id == ID_AUTO:
            # Ligar pede confirmação no painel do notch; desligar é imediato
            send("auto_mode_off" if self.state["auto"] else "auto_mode_on")
        elif item_id == ID_QUICK:
            send("quick_settings")
        elif item_id == ID_SETTINGS:
            send("settings")
        elif item_id == ID_QUIT:
            send("quit")

    # ---------- atualização vinda do motor ----------

    def update(self, message):
        self.state.update({k: v for k, v in message.items() if k in self.state})
        self.revision += 1
        self.bus.emit_signal(None, "/MenuBar", "com.canonical.dbusmenu", "LayoutUpdated",
                             GLib.Variant("(ui)", (self.revision, 0)))
        for signal in ("NewToolTip", "NewTitle"):
            self.bus.emit_signal(None, "/StatusNotifierItem", "org.kde.StatusNotifierItem", signal, None)
        return False


def main():
    loop = GLib.MainLoop()
    tray = Tray()

    def read_stdin():
        for line in sys.stdin:
            try:
                GLib.idle_add(tray.update, json.loads(line))
            except ValueError:
                continue
        GLib.idle_add(loop.quit)   # motor encerrou

    threading.Thread(target=read_stdin, daemon=True).start()
    loop.run()


if __name__ == "__main__":
    main()
