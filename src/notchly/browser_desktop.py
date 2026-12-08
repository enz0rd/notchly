"""
A área de trabalho da IA no macOS e no Windows: um navegador Chromium com perfil
próprio, controlado pelo DevTools. Nesses sistemas não há como criar uma segunda
tela com mouse e teclado separados (o que o Xephyr faz no Linux), então aqui é só
navegador; em compensação, o mouse e o teclado do usuário nunca são tocados.

Mesma interface do vdesk.VirtualDesktopClient.
"""

import base64
import json
import os
import struct
import subprocess
import threading
import time
from pathlib import Path
from urllib.request import urlopen

from . import config, system, web

PROFILE_DIR = config.DATA_DIR / "virtual-desktop"
PROFILE = PROFILE_DIR / "browser"
WIDTH, HEIGHT = 1280, 860
BROWSERS = (("Google Chrome", "Google Chrome"), ("Chromium", "Chromium"), ("Brave Browser", "Brave Browser"),
            ("Microsoft Edge", "Microsoft Edge"), ("Vivaldi", "Vivaldi"))
START_TIMEOUT = 20

MODIFIERS = {"alt": 1, "option": 1, "ctrl": 2, "control": 2, "cmd": 4, "command": 4, "meta": 4,
             "super": 4, "win": 4, "shift": 8}
# nome -> (key, code, código virtual do Windows, texto)
KEYS = {
    "enter": ("Enter", "Enter", 13, "\r"), "return": ("Enter", "Enter", 13, "\r"),
    "tab": ("Tab", "Tab", 9, ""), "esc": ("Escape", "Escape", 27, ""), "escape": ("Escape", "Escape", 27, ""),
    "backspace": ("Backspace", "Backspace", 8, ""), "delete": ("Delete", "Delete", 46, ""),
    "del": ("Delete", "Delete", 46, ""), "space": (" ", "Space", 32, " "),
    "up": ("ArrowUp", "ArrowUp", 38, ""), "down": ("ArrowDown", "ArrowDown", 40, ""),
    "left": ("ArrowLeft", "ArrowLeft", 37, ""), "right": ("ArrowRight", "ArrowRight", 39, ""),
    "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""),
    "pageup": ("PageUp", "PageUp", 33, ""), "pagedown": ("PageDown", "PageDown", 34, ""),
}
EDIT_COMMANDS = {"a": "selectAll", "c": "copy", "x": "cut", "v": "paste", "z": "undo"}


class DesktopUnavailable(RuntimeError):
    pass


WINDOWS_BROWSERS = (("Google Chrome", r"Google\Chrome\Application\chrome.exe"),
                    ("Microsoft Edge", r"Microsoft\Edge\Application\msedge.exe"),
                    ("Brave", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
                    ("Chromium", r"Chromium\Application\chrome.exe"),
                    ("Vivaldi", r"Vivaldi\Application\vivaldi.exe"))


def _candidates():
    if system.WINDOWS:
        roots = [os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        for app, relative in WINDOWS_BROWSERS:
            for root in filter(None, roots):
                yield app, Path(root, *relative.split("\\"))
    else:
        for folder in (Path("/Applications"), Path.home() / "Applications"):
            for app, executable in BROWSERS:
                yield app, folder / f"{app}.app" / "Contents" / "MacOS" / executable


def find_browser():
    """(nome, executável) de um navegador baseado em Chromium, ou None."""
    return next(((app, str(path)) for app, path in _candidates() if path.exists()), None)


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise DesktopUnavailable("the browser returned an invalid screenshot")
    return struct.unpack(">II", data[16:24])


def key_events(combo):
    """Parâmetros do Input.dispatchKeyEvent para "ctrl+a", "enter", "shift+tab"..."""
    *names, last = [part for part in combo.lower().split("+") if part]
    modifiers = 0
    for name in names:
        if name not in MODIFIERS:
            raise DesktopUnavailable(f"unknown modifier: {name}")
        modifiers |= MODIFIERS[name]
    if last in KEYS:
        key, code, number, text = KEYS[last]
    elif len(last) == 1:
        key = last.upper() if modifiers & 8 else last
        code = f"Key{last.upper()}" if last.isalpha() else ""
        number, text = ord(last.upper()), key
    else:
        raise DesktopUnavailable(f"unknown key: {last}")
    shortcut = modifiers & (2 | 4)
    down = {"type": "keyDown", "modifiers": modifiers, "key": key, "code": code,
            "windowsVirtualKeyCode": number, "text": "" if shortcut else text}
    if shortcut and last in EDIT_COMMANDS:
        # Pelo DevTools os atalhos de edição não acontecem sozinhos (no macOS, são do menu do app)
        down["commands"] = [EDIT_COMMANDS[last]]
    up = {k: v for k, v in down.items() if k not in ("text", "commands")}
    up["type"] = "keyUp"
    return down, up


class BrowserDesktop:
    browser_only = True

    def __init__(self):
        self.proc = None
        self.lock = threading.RLock()
        self.last_used = time.monotonic()
        self.socket = None
        self.target = None
        self.counter = 0

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def touch(self):
        self.last_used = time.monotonic()

    def idle_for(self):
        return time.monotonic() - self.last_used

    # ---------- navegador ----------

    def _command(self, executable):
        return [executable, f"--user-data-dir={PROFILE}", "--remote-debugging-port=0",
                "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check",
                "--disable-sync", "--force-device-scale-factor=1",
                # a janela continua desenhando mesmo atrás das do usuário
                "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling", f"--window-size={WIDTH},{HEIGHT}", "about:blank"]

    def _port(self):
        try:
            return int((PROFILE / "DevToolsActivePort").read_text().split()[0])
        except (OSError, ValueError, IndexError):
            return None

    def _tabs(self):
        port = self._port()
        if port is None:
            return []
        try:
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
                targets = json.load(response)
        except (OSError, ValueError):
            return []
        return [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")
                and not str(t.get("url", "")).startswith(("devtools://", "chrome-extension://"))]

    def start(self):
        if self.running and self._tabs():
            return
        browser = find_browser()
        if browser is None:
            raise DesktopUnavailable("your desktop needs Google Chrome, Chromium, Brave or Edge installed")
        self.stop()
        PROFILE.mkdir(parents=True, exist_ok=True, mode=0o700)
        (PROFILE / "DevToolsActivePort").unlink(missing_ok=True)
        self.proc = subprocess.Popen(self._command(browser[1]), stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     env=config.clean_env(), **system.new_group())
        deadline = time.monotonic() + START_TIMEOUT
        while not self._tabs():
            if time.monotonic() > deadline or self.proc.poll() is not None:
                self.stop()
                raise DesktopUnavailable("the browser of your desktop did not start")
            time.sleep(0.2)

    def _disconnect(self):
        if self.socket is not None:
            self.socket.close()
        self.socket, self.target = None, None

    def _send(self, method, params=None):
        """Um comando DevTools na aba mais recente (links podem abrir abas novas)."""
        tabs = self._tabs()
        if not self.running or not tabs:
            raise DesktopUnavailable("your desktop window was closed (open a page again with open_url)")
        if self.socket is None or self.target != tabs[0].get("id"):
            self._disconnect()
            self.socket = web._WebSocket(tabs[0]["webSocketDebuggerUrl"], timeout=20)
            self.target = tabs[0].get("id")
        self.counter += 1
        try:
            self.socket.send(json.dumps({"id": self.counter, "method": method, "params": params or {}}))
            while True:
                reply = json.loads(self.socket.recv())
                if reply.get("id") == self.counter:
                    break
        except (OSError, ValueError, web.PageError) as error:
            self._disconnect()
            raise DesktopUnavailable(f"lost the connection to your browser: {error}") from None
        if "error" in reply:
            raise DesktopUnavailable(reply["error"].get("message", "browser error"))
        return reply.get("result", {})

    # ---------- ações ----------

    def open_url(self, url):
        if not url.lower().startswith(("http://", "https://")):
            raise DesktopUnavailable("only web addresses (http or https) can be opened on your desktop")
        with self.lock:
            self.touch()
            self.start()
            self._send("Page.navigate", {"url": url})

    def screenshot(self, path):
        with self.lock:
            self.touch()
            self.start()
            data = base64.b64decode(self._send("Page.captureScreenshot", {"format": "png"})["data"])
            Path(path).write_bytes(data)
            os.chmod(path, 0o600)
            return png_size(data)

    def _mouse(self, kind, x, y, **extra):
        self._send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, **extra})

    def move(self, x, y):
        with self.lock:
            self.touch()
            self._mouse("mouseMoved", x, y)

    def click(self, x, y, button="left", count=1):
        with self.lock:
            self.touch()
            for number in range(1, count + 1):
                self._mouse("mousePressed", x, y, button=button, clickCount=number)
                self._mouse("mouseReleased", x, y, button=button, clickCount=number)

    def drag(self, x, y, to_x, to_y):
        with self.lock:
            self.touch()
            self._mouse("mouseMoved", x, y)
            self._mouse("mousePressed", x, y, button="left", clickCount=1)
            for step in range(1, 11):
                self._mouse("mouseMoved", x + (to_x - x) * step / 10, y + (to_y - y) * step / 10,
                            button="left", buttons=1)
            self._mouse("mouseReleased", to_x, to_y, button="left", clickCount=1)

    def scroll(self, x, y, dx, dy):
        with self.lock:
            self.touch()
            self._mouse("mouseWheel", x, y, deltaX=dx * 100, deltaY=dy * 100)

    def type(self, text):
        with self.lock:
            self.touch()
            self._send("Input.insertText", {"text": text})

    def key(self, combo):
        with self.lock:
            self.touch()
            # Atalhos do navegador não passam pelo DevTools: os úteis são feitos direto
            if combo in ("ctrl+r", "cmd+r", "f5"):
                self._send("Page.reload")
            elif combo in ("alt+left", "cmd+left", "cmd+["):
                self._send("Runtime.evaluate", {"expression": "history.back()"})
            elif combo in ("ctrl+w", "cmd+w"):
                self._send("Page.close")
                self._disconnect()
            elif combo in ("ctrl+l", "cmd+l", "ctrl+t", "cmd+t"):
                raise DesktopUnavailable("there is no address bar to type in: use action=open_url")
            else:
                for event in key_events(combo):
                    self._send("Input.dispatchKeyEvent", event)

    def stop(self):
        with self.lock:
            self._disconnect()
            proc, self.proc = self.proc, None
            if proc is None:
                return
            web.close_browsers(PROFILE_DIR)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                system.stop_tree(proc)
