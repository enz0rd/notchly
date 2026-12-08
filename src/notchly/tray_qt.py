#!/usr/bin/python3
"""
Ícone do Notchly na bandeja em Qt (par do tray.py). O QSystemTrayIcon usa o
StatusNotifierItem no Linux e a bandeja nativa no Windows e no macOS.

Mesmo protocolo do tray.py: estado em JSON pela entrada, ações pela saída.
"""

import json
import os
import signal
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from qt_common import mac_hide_from_dock
from tray_core import DEFAULT_STATE, action_for, menu, status_line, title, update_state

HERE = Path(__file__).resolve()


def app_icon():
    """O SVG instalado (AppImage/pacotes) ou o da árvore do código."""
    folder = os.environ.get("NOTCHLY_ICON_DIR")
    candidates = [Path(folder) / "hicolor/scalable/apps/notchly.svg"] if folder else []
    candidates.append(HERE.parent.parent / "notchly.svg")
    for path in candidates:
        if path.is_file():
            return QIcon(str(path))
    return QIcon.fromTheme("notchly")


def send(action):
    print(json.dumps({"action": action}), flush=True)


class Tray(QObject):
    message = Signal(object)
    finished = Signal()

    def __init__(self, app):
        super().__init__()
        self.state = dict(DEFAULT_STATE)
        self.menu = QMenu()
        self.actions = {}
        for item in menu(self.state):
            if item is None:
                self.menu.addSeparator()
                continue
            action = QAction(self.menu)
            action.setCheckable("checked" in item)
            if "icon" in item:
                action.setIcon(QIcon.fromTheme(item["icon"]))
            action.triggered.connect(lambda _checked=False, key=item["key"]: self.clicked(key))
            self.menu.addAction(action)
            self.actions[item["key"]] = action

        self.icon = QSystemTrayIcon(app_icon(), self)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self.activated)
        self.refresh()

        # No autostart a bandeja pode demorar a existir; mostrar antes disso não registra o ícone
        self.waiting = QTimer(self)
        self.waiting.setInterval(2000)
        self.waiting.timeout.connect(self.show_when_available)
        self.show_when_available()

        self.message.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.finished.connect(app.quit, Qt.ConnectionType.QueuedConnection)

    def show_when_available(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.waiting.stop()
            self.icon.show()
        elif not self.waiting.isActive():
            print("[tray] sem bandeja no sistema por enquanto", file=sys.stderr, flush=True)
            self.waiting.start()

    def activated(self, reason):
        # No macOS o clique já abre o menu
        if reason == QSystemTrayIcon.ActivationReason.Trigger and sys.platform != "darwin":
            send("quick_settings")

    def clicked(self, key):
        action = action_for(key, self.state)
        self.refresh()   # quem decide a marca do modo automático é o motor
        if action:
            send(action)

    def update(self, message):
        if isinstance(message, dict):
            update_state(self.state, message)
            self.refresh()

    def refresh(self):
        for item in menu(self.state):
            if item is None:
                continue
            action = self.actions[item["key"]]
            action.setText(item["label"].replace("&", "&&"))   # "&" não vira atalho
            action.setEnabled(item.get("enabled", True))
            if "checked" in item:
                action.setChecked(item["checked"])
            if "icon" in item:
                action.setIcon(QIcon.fromTheme(item["icon"]))
        self.icon.setToolTip(f"{title(self.state)}\n{status_line(self.state)}")

    def read_stdin(self):
        sys.stdin.reconfigure(encoding="utf-8")
        for line in sys.stdin:
            try:
                self.message.emit(json.loads(line))
            except ValueError:
                continue
        self.finished.emit()   # motor encerrou


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication([sys.argv[0]])
    mac_hide_from_dock(app)
    app.setApplicationName("notchly")
    app.setApplicationDisplayName("Notchly")
    app.setDesktopFileName("notchly")
    app.setQuitOnLastWindowClosed(False)
    tray = Tray(app)
    threading.Thread(target=tray.read_stdin, daemon=True).start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
