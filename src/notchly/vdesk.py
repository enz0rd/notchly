"""
Área de trabalho virtual da IA: um servidor X aninhado (Xephyr) aberto numa
janela comum, que o usuário põe em qualquer monitor.

A IA tem mouse, teclado e cursor próprios lá dentro (XTEST só nesse servidor),
então o mouse e o teclado do usuário nunca são usados e ele pode continuar
trabalhando ao mesmo tempo. Os apps abertos pela IA rodam nessa sessão, com
perfis separados (ex.: um navegador sem as contas do usuário).

Só usa ctypes + libX11/libXtst (presentes em qualquer desktop Linux) e numpy.
"""

import configparser
import json
import ctypes
import ctypes.util
import os
import secrets
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import zlib
from html import escape
from pathlib import Path

import numpy as np

from . import config

WIDTH, HEIGHT = 1600, 900
TITLE = "Notchly — área de trabalho da IA"
PROFILE_DIR = config.DATA_DIR / "virtual-desktop"
BUS_DIR = config.DATA_DIR / "virtual-desktop-bus"
APP_CLOSE_TIMEOUT = 5   # segundos para os apps da IA saírem sozinhos antes do SIGKILL
SESSION_CONFS = ("/usr/share/dbus-1/session.conf", "/etc/dbus-1/session.conf")
# Serviços que não podem ser ativados no D-Bus privado da área da IA: daemons de
# notificação (swaync, mako, plasmashell…) só funcionam no compositor do usuário e,
# ativados lá dentro (sem Wayland), abortam e geram core dump.
BLOCKED_SERVICES = ("org.freedesktop.Notifications",)

XC_LEFT_PTR = 68
CURSOR_RGB = (0x22, 0xd3, 0xee)      # mesma cor do cursor do notch
KEYSYMS = {
    "ctrl": 0xffe3, "control": 0xffe3, "shift": 0xffe1, "alt": 0xffe9, "altgr": 0xfe03,
    "super": 0xffeb, "meta": 0xffeb, "win": 0xffeb,
    "enter": 0xff0d, "return": 0xff0d, "tab": 0xff09, "esc": 0xff1b, "escape": 0xff1b,
    "backspace": 0xff08, "delete": 0xffff, "del": 0xffff, "insert": 0xff63,
    "up": 0xff52, "down": 0xff54, "left": 0xff51, "right": 0xff53,
    "home": 0xff50, "end": 0xff57, "pageup": 0xff55, "pagedown": 0xff56,
    "space": 0x20, "menu": 0xff67,
    **{f"f{n}": 0xffbe + n - 1 for n in range(1, 13)},
}
BUTTONS = {"left": 1, "middle": 2, "right": 3}


def _die_with_parent():
    """Fecha o Xephyr se o processo do Notchly morrer sem chance de limpar (kill -9 etc.)."""
    try:
        ctypes.CDLL(None).prctl(1, signal.SIGTERM)   # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass


class VirtualDesktopError(RuntimeError):
    pass


class XImage(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int),
        ("format", ctypes.c_int), ("data", ctypes.c_void_p), ("byte_order", ctypes.c_int),
        ("bitmap_unit", ctypes.c_int), ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int),
        ("depth", ctypes.c_int), ("bytes_per_line", ctypes.c_int), ("bits_per_pixel", ctypes.c_int),
        ("red_mask", ctypes.c_ulong), ("green_mask", ctypes.c_ulong), ("blue_mask", ctypes.c_ulong),
        ("obdata", ctypes.c_void_p),
        ("create_image", ctypes.c_void_p), ("destroy_image", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)),
        ("get_pixel", ctypes.c_void_p), ("put_pixel", ctypes.c_void_p),
        ("sub_image", ctypes.c_void_p), ("add_pixel", ctypes.c_void_p),
    ]


class XWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
        ("border_width", ctypes.c_int), ("depth", ctypes.c_int), ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong), ("klass", ctypes.c_int), ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong), ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int), ("colormap", ctypes.c_ulong), ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int), ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int), ("screen", ctypes.c_void_p),
    ]


class XColor(ctypes.Structure):
    _fields_ = [("pixel", ctypes.c_ulong), ("red", ctypes.c_ushort), ("green", ctypes.c_ushort),
                ("blue", ctypes.c_ushort), ("flags", ctypes.c_char), ("pad", ctypes.c_char)]


def _load(name):
    path = ctypes.util.find_library(name) or f"lib{name}.so.6"
    try:
        return ctypes.CDLL(path)
    except OSError as error:
        raise VirtualDesktopError(f"lib{name} is not installed") from error


def char_keysym(ch):
    if ch == "\n":
        return KEYSYMS["enter"]
    if ch == "\t":
        return KEYSYMS["tab"]
    code = ord(ch)
    return code if code <= 0xff else 0x01000000 + code


def key_keysym(name):
    lower = name.strip().lower()
    if lower in KEYSYMS:
        return KEYSYMS[lower]
    if len(lower) == 1:
        return char_keysym(lower)
    raise VirtualDesktopError(f"unknown key: {name}")


def write_png(path, rgb):
    """PNG RGB de 8 bits só com zlib (sem Pillow)."""
    height, width, _ = rgb.shape
    raw = np.concatenate([np.zeros((height, 1), dtype=np.uint8), rgb.reshape(height, width * 3)], axis=1)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6))
           + chunk(b"IEND", b""))
    Path(path).write_bytes(png)


def write_xauthority(path, display_number, cookie):
    """Arquivo Xauthority com uma entrada FamilyWild para :N."""
    def field(data):
        return struct.pack(">H", len(data)) + data
    entry = (struct.pack(">H", 0xFFFF) + field(b"") + field(str(display_number).encode())
             + field(b"MIT-MAGIC-COOKIE-1") + field(cookie))
    Path(path).write_bytes(entry)
    os.chmod(path, 0o600)


def private_bus_config():
    """Configuração do D-Bus privado: igual à sessão padrão, mas com uma pasta de
    serviços nossa na frente (a primeira pasta vence) que troca os serviços
    bloqueados por um que falha na hora. Os apps recebem "serviço indisponível"."""
    services = BUS_DIR / "services"
    services.mkdir(parents=True, exist_ok=True)
    for name in BLOCKED_SERVICES:
        (services / f"{name}.service").write_text(
            f"[D-BUS Service]\nName={name}\nExec=/bin/false\n")
    base = next((c for c in SESSION_CONFS if Path(c).is_file()), None)
    if base:
        body = f"  <include>{escape(base)}</include>"
    else:
        body = ("  <type>session</type>\n  <listen>unix:tmpdir=/tmp</listen>\n  <auth>EXTERNAL</auth>\n"
                "  <standard_session_servicedirs/>\n  <policy context=\"default\">\n"
                "    <allow send_destination=\"*\" eavesdrop=\"true\"/>\n    <allow eavesdrop=\"true\"/>\n"
                "    <allow own=\"*\"/>\n  </policy>")
    conf = BUS_DIR / "session.conf"
    conf.write_text(
        '<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"\n'
        ' "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">\n'
        f"<busconfig>\n  <servicedir>{escape(str(services))}</servicedir>\n{body}\n</busconfig>\n")
    return conf


def _signal_group(proc, sig):
    """Sinal para o grupo inteiro do app (dbus-run-session, navegador e os filhos dele)."""
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _wait_all(procs, timeout):
    """Espera os processos saírem (até `timeout` no total); devolve os que continuam vivos."""
    deadline = time.monotonic() + timeout
    for proc in procs:
        try:
            proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            pass
    return [proc for proc in procs if proc.poll() is None]


def forget_tabs(profile_dir=None):
    """Apaga as sessões salvas dos navegadores da IA: a próxima abertura começa sem abas antigas."""
    root = Path(profile_dir or PROFILE_DIR)
    if not root.is_dir():
        return
    for pattern in ("*/*/Sessions", "*/*/Current Session", "*/*/Current Tabs", "*/*/Last Session",
                    "*/*/Last Tabs", "*/sessionstore.jsonlz4", "*/sessionstore-backups"):
        for path in root.glob(pattern):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
    # Se o navegador teve de ser morto, não deixa o aviso de "fechou inesperadamente"
    for prefs in root.glob("*/*/Preferences"):
        try:
            data = json.loads(prefs.read_text(encoding="utf-8"))
            profile = data.get("profile")
            if isinstance(profile, dict) and profile.get("exit_type") not in (None, "Normal"):
                profile.update(exit_type="Normal", exited_cleanly=True)
                prefs.write_text(json.dumps(data), encoding="utf-8")
        except (OSError, ValueError):
            continue


class VirtualDesktop:
    def __init__(self, width=WIDTH, height=HEIGHT, runtime_dir=None):
        self.width, self.height = width, height
        self.runtime_dir = Path(runtime_dir or os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
        self.lock = threading.RLock()
        self.server = None
        self.display = None
        self.number = None
        self.auth = None
        self.scratch_keycode = None
        self.x11 = self.xtst = None
        self.apps = []          # processos abertos pela IA (cada um no seu grupo)

    # ---------- ciclo de vida ----------

    @property
    def running(self):
        return self.server is not None and self.server.poll() is None and self.display is not None

    def start(self):
        with self.lock:
            if self.running:
                return
            self.stop()
            if not shutil.which("Xephyr"):
                raise VirtualDesktopError(
                    "Xephyr is not installed (Fedora: xorg-x11-server-Xephyr, Ubuntu/Debian: xserver-xephyr)")
            self.x11, self.xtst = _load("X11"), _load("Xtst")
            self._prototypes()
            self.number = next(n for n in range(70, 200) if not Path(f"/tmp/.X11-unix/X{n}").exists()
                               and not Path(f"/tmp/.X{n}-lock").exists())
            self.auth = self.runtime_dir / f"notchly-xauth-{self.number}"
            write_xauthority(self.auth, self.number, secrets.token_bytes(16))
            env = config.clean_env()
            self.server = subprocess.Popen(
                ["Xephyr", f":{self.number}", "-screen", f"{self.width}x{self.height}", "-auth", str(self.auth),
                 "-title", TITLE, "-sw-cursor", "-nolisten", "tcp", "-br", "-noreset", "-dpi", "96"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True, env=env, preexec_fn=_die_with_parent)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if self.server.poll() is not None:
                    raise VirtualDesktopError("Xephyr exited while starting")
                self.display = self._open()
                if self.display:
                    break
                time.sleep(0.1)
            else:
                self.stop()
                raise VirtualDesktopError("the virtual desktop did not start")
            self.root = self.x11.XDefaultRootWindow(self.display)
            self._style()

    def _open(self):
        previous = os.environ.get("XAUTHORITY")
        os.environ["XAUTHORITY"] = str(self.auth)
        try:
            return self.x11.XOpenDisplay(f":{self.number}".encode()) or None
        finally:
            if previous is None:
                os.environ.pop("XAUTHORITY", None)
            else:
                os.environ["XAUTHORITY"] = previous

    def _prototypes(self):
        x, t = self.x11, self.xtst
        x.XInitThreads()
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        for name in ("XCloseDisplay", "XFlush", "XDefaultRootWindow", "XDefaultScreen"):
            getattr(x, name).argtypes = [ctypes.c_void_p]
        x.XDefaultRootWindow.restype = ctypes.c_ulong
        x.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x.XGetImage.restype = ctypes.POINTER(XImage)
        x.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
        x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XGetKeyboardMapping.restype = ctypes.POINTER(ctypes.c_ulong)
        x.XGetKeyboardMapping.argtypes = [ctypes.c_void_p, ctypes.c_ubyte, ctypes.c_int,
                                          ctypes.POINTER(ctypes.c_int)]
        x.XChangeKeyboardMapping.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                             ctypes.POINTER(ctypes.c_ulong), ctypes.c_int]
        x.XDisplayKeycodes.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        x.XFree.argtypes = [ctypes.c_void_p]
        x.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                 ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
                                 ctypes.POINTER(ctypes.c_uint)]
        x.XGetWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XWindowAttributes)]
        x.XGetTransientForHint.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
        x.XMoveResizeWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_uint, ctypes.c_uint]
        x.XCreateFontCursor.restype = ctypes.c_ulong
        x.XCreateFontCursor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        x.XRecolorCursor.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XColor), ctypes.POINTER(XColor)]
        x.XDefineCursor.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
        x.XSetErrorHandler.restype = ctypes.c_void_p
        t.XTestFakeMotionEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        t.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        t.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        # Erros X (ex.: janela que fechou no meio) não podem derrubar o processo
        self._error_handler = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *_: 0)
        x.XSetErrorHandler(self._error_handler)

    def _style(self):
        """Fundo e cursor próprio (seta na cor do Notchly) no servidor aninhado."""
        cursor = self.x11.XCreateFontCursor(self.display, XC_LEFT_PTR)
        fg = XColor(0, *(c * 257 for c in CURSOR_RGB), b"\x07", b"\x00")
        bg = XColor(0, 0x0505, 0x0a0a, 0x1010, b"\x07", b"\x00")
        self.x11.XRecolorCursor(self.display, cursor, ctypes.byref(fg), ctypes.byref(bg))
        self.x11.XDefineCursor(self.display, self.root, cursor)
        self.xtst.XTestFakeMotionEvent(self.display, -1, self.width // 2, self.height // 2, 0)
        self.x11.XSync(self.display, 0)

    def close_apps(self, timeout=APP_CLOSE_TIMEOUT):
        """Fecha os apps da IA (navegador incluído) e esquece as abas abertas.

        O navegador sai pelo DevTools (Browser.close), como se o usuário o fechasse:
        com SIGTERM o Chromium/Brave grava "Crashed" e abre com o aviso de falha.
        Quem não sair a tempo leva SIGTERM e, por último, SIGKILL."""
        apps, self.apps = self.apps, []
        alive = [proc for proc in apps if proc.poll() is None]
        if alive:
            from . import web
            try:
                web.close_browsers(PROFILE_DIR)
            except Exception:
                pass
            alive = _wait_all(alive, timeout)
        for sig, wait in ((signal.SIGTERM, 2), (signal.SIGKILL, 2)):
            if not alive:
                break
            for proc in alive:
                _signal_group(proc, sig)
            alive = _wait_all(alive, wait)
        if apps:
            forget_tabs()

    def stop(self):
        with self.lock:
            self.close_apps()
            if self.display and self.x11:
                try:
                    self.x11.XCloseDisplay(self.display)
                except Exception:
                    pass
            self.display = None
            if self.server is not None and self.server.poll() is None:
                self.server.terminate()
                try:
                    self.server.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.server.kill()
            self.server = None
            if self.auth is not None:
                Path(self.auth).unlink(missing_ok=True)

    def env(self):
        """Ambiente para apps rodarem dentro da área virtual (como apps X11)."""
        env = config.clean_env()
        for key in ("WAYLAND_DISPLAY", "WAYLAND_SOCKET"):
            env.pop(key, None)
        env.update(DISPLAY=f":{self.number}", XAUTHORITY=str(self.auth), XDG_SESSION_TYPE="x11",
                   GDK_BACKEND="x11", QT_QPA_PLATFORM="xcb", MOZ_ENABLE_WAYLAND="0",
                   ELECTRON_OZONE_PLATFORM_HINT="x11", SDL_VIDEODRIVER="x11")
        return env

    # ---------- janelas ----------

    def arrange(self):
        """Gerenciador mínimo: janelas principais ocupam a tela inteira."""
        with self.lock:
            self.start()
            root_ret, parent_ret = ctypes.c_ulong(), ctypes.c_ulong()
            children, count = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
            if not self.x11.XQueryTree(self.display, self.root, ctypes.byref(root_ret), ctypes.byref(parent_ret),
                                       ctypes.byref(children), ctypes.byref(count)):
                return
            windows = [children[i] for i in range(count.value)]
            if children:
                self.x11.XFree(children)
            for window in windows:
                attrs = XWindowAttributes()
                if not self.x11.XGetWindowAttributes(self.display, window, ctypes.byref(attrs)):
                    continue
                if attrs.map_state != 2 or attrs.override_redirect or attrs.klass != 1:
                    continue
                transient = ctypes.c_ulong()
                if self.x11.XGetTransientForHint(self.display, window, ctypes.byref(transient)) and transient.value:
                    # Diálogos: centralizados
                    x = max(0, (self.width - attrs.width) // 2)
                    y = max(0, (self.height - attrs.height) // 2)
                    if (attrs.x, attrs.y) != (x, y):
                        self.x11.XMoveResizeWindow(self.display, window, x, y, attrs.width, attrs.height)
                    continue
                if (attrs.x, attrs.y, attrs.width, attrs.height) != (0, 0, self.width, self.height):
                    self.x11.XMoveResizeWindow(self.display, window, 0, 0, self.width, self.height)
            self.x11.XSync(self.display, 0)

    def launch(self, argv):
        """Abre um app na área da IA. O D-Bus próprio impede que apps de instância única
        (Kate, Dolphin, apps GTK) mandem a janela para a sessão do usuário."""
        self.start()
        argv = list(argv)
        if shutil.which("dbus-run-session"):
            try:
                argv = ["dbus-run-session", f"--config-file={private_bus_config()}", "--"] + argv
            except OSError:
                argv = ["dbus-run-session", "--"] + argv
        self.apps = [proc for proc in self.apps if proc.poll() is None]
        self.apps.append(subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, start_new_session=True, env=self.env()))

    # ---------- captura ----------

    def screenshot(self, path):
        with self.lock:
            self.start()
            self.arrange()
            image = self.x11.XGetImage(self.display, self.root, 0, 0, self.width, self.height,
                                       0xFFFFFFFF, 2)  # ZPixmap
            if not image:
                raise VirtualDesktopError("could not capture the virtual desktop")
            try:
                img = image.contents
                if img.bits_per_pixel != 32:
                    raise VirtualDesktopError(f"unsupported pixel format ({img.bits_per_pixel} bpp)")
                size = img.bytes_per_line * img.height
                buffer = np.ctypeslib.as_array((ctypes.c_ubyte * size).from_address(img.data))
                pixels = buffer.reshape(img.height, img.bytes_per_line)[:, :img.width * 4]
                pixels = pixels.reshape(img.height, img.width, 4)
                rgb = pixels[:, :, [2, 1, 0]].copy()   # BGRX -> RGB
            finally:
                image.contents.destroy_image(image)
        write_png(path, rgb)
        return self.width, self.height

    # ---------- entrada (só neste servidor) ----------

    def _sync(self):
        self.x11.XSync(self.display, 0)

    def move(self, x, y):
        with self.lock:
            self.start()
            x = int(min(max(x, 0), self.width - 1))
            y = int(min(max(y, 0), self.height - 1))
            self.xtst.XTestFakeMotionEvent(self.display, -1, x, y, 0)
            self._sync()

    def button(self, button, pressed):
        self.xtst.XTestFakeButtonEvent(self.display, button, 1 if pressed else 0, 0)
        self._sync()

    def click(self, x, y, button="left", count=1):
        with self.lock:
            self.move(x, y)
            time.sleep(0.04)
            for i in range(count):
                self.button(BUTTONS[button], True)
                time.sleep(0.03)
                self.button(BUTTONS[button], False)
                if i + 1 < count:
                    time.sleep(0.08)

    def drag(self, x, y, to_x, to_y):
        with self.lock:
            self.move(x, y)
            self.button(1, True)
            for step in range(1, 11):
                time.sleep(0.03)
                self.move(x + (to_x - x) * step / 10, y + (to_y - y) * step / 10)
            self.button(1, False)

    def scroll(self, x, y, dx=0, dy=0):
        with self.lock:
            self.move(x, y)
            for button, steps in ((5 if dy > 0 else 4, abs(dy)), (7 if dx > 0 else 6, abs(dx))):
                for _ in range(steps):
                    self.button(button, True)
                    self.button(button, False)
                    time.sleep(0.02)

    def _keycode(self, keysym):
        """(keycode, precisa de shift). Teclas fora do mapa vão para um keycode livre."""
        keycode = self.x11.XKeysymToKeycode(self.display, keysym)
        if keycode:
            count = ctypes.c_int()
            mapping = self.x11.XGetKeyboardMapping(self.display, keycode, 1, ctypes.byref(count))
            syms = [mapping[i] for i in range(count.value)]
            self.x11.XFree(mapping)
            if syms and syms[0] == keysym:
                return keycode, False
            if len(syms) > 1 and syms[1] == keysym:
                return keycode, True
        if self.scratch_keycode is None:
            low, high = ctypes.c_int(), ctypes.c_int()
            self.x11.XDisplayKeycodes(self.display, ctypes.byref(low), ctypes.byref(high))
            count = ctypes.c_int()
            span = high.value - low.value + 1
            mapping = self.x11.XGetKeyboardMapping(self.display, low.value, span, ctypes.byref(count))
            per = count.value
            free = [low.value + i for i in range(span)
                    if all(mapping[i * per + j] == 0 for j in range(per))]
            self.x11.XFree(mapping)
            if not free:
                raise VirtualDesktopError("no free keycode to type this character")
            self.scratch_keycode = free[-1]
        syms = (ctypes.c_ulong * 1)(keysym)
        self.x11.XChangeKeyboardMapping(self.display, self.scratch_keycode, 1, syms, 1)
        self._sync()
        time.sleep(0.03)   # os apps precisam receber o MappingNotify
        return self.scratch_keycode, False

    def _tap(self, keysym):
        keycode, shift = self._keycode(keysym)
        shift_code = self.x11.XKeysymToKeycode(self.display, KEYSYMS["shift"]) if shift else 0
        if shift:
            self.xtst.XTestFakeKeyEvent(self.display, shift_code, 1, 0)
        self.xtst.XTestFakeKeyEvent(self.display, keycode, 1, 0)
        self.xtst.XTestFakeKeyEvent(self.display, keycode, 0, 0)
        if shift:
            self.xtst.XTestFakeKeyEvent(self.display, shift_code, 0, 0)
        self._sync()

    def type(self, text):
        with self.lock:
            self.start()
            for ch in text:
                self._tap(char_keysym(ch))
                time.sleep(0.008)

    def key(self, combo):
        with self.lock:
            self.start()
            keysyms = [key_keysym(part) for part in combo.replace(" ", "").split("+") if part]
            if not keysyms:
                raise VirtualDesktopError("empty key combination")
            codes = [self._keycode(keysym)[0] for keysym in keysyms]
            for code in codes:
                self.xtst.XTestFakeKeyEvent(self.display, code, 1, 0)
                self._sync()
                time.sleep(0.02)
            for code in reversed(codes):
                self.xtst.XTestFakeKeyEvent(self.display, code, 0, 0)
                self._sync()
                time.sleep(0.02)


# ==========================================
# APPS DENTRO DA ÁREA VIRTUAL
# ==========================================

CHROMIUM_FAMILY = ("chrom", "brave", "vivaldi", "opera", "edge", "thorium")
ELECTRON_APPS = ("electron", "code", "codium", "discord", "slack", "obsidian", "signal-desktop", "element",
                 "teams", "notion", "postman", "bitwarden", "whatsapp")


def desktop_exec(desktop_file):
    """Linha Exec do .desktop sem os códigos %u/%F."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(desktop_file, encoding="utf-8")
        line = parser.get("Desktop Entry", "Exec")
    except (configparser.Error, OSError):
        return None
    return [part for part in shlex.split(line) if not (part.startswith("%") and len(part) == 2)]


def isolated_args(argv, name):
    """Perfil próprio da IA para navegadores (não mexe nas contas do usuário)."""
    joined = " ".join(argv).lower()
    profile = PROFILE_DIR / name
    profile.mkdir(parents=True, exist_ok=True)
    if "flatpak" in joined:
        return argv
    program = Path(argv[0]).name.lower() if argv else ""
    chromium_args = [f"--user-data-dir={profile}", "--ozone-platform=x11", "--no-first-run",
                     "--no-default-browser-check", "--password-store=basic"]
    if any(program.startswith(a) for a in ELECTRON_APPS):
        return argv + chromium_args
    if any(word in joined for word in CHROMIUM_FAMILY):
        # DevTools só em 127.0.0.1, porta aleatória (gravada em <perfil>/DevToolsActivePort):
        # a IA lê o texto da página sem precisar de capturas de tela (web.read_browser_page)
        return argv + chromium_args + ["--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1"]
    if "firefox" in joined or "librewolf" in joined or "zen" in joined:
        return argv + ["--profile", str(profile), "--no-remote"]
    return argv


# ==========================================
# PROCESSO SEPARADO
# ==========================================
# Se o usuário fecha a janela, a Xlib encerra o processo inteiro (erro de E/S
# não pode ser capturado). Por isso a área virtual roda num processo filho e o
# motor só recebe o aviso de que ela foi fechada.

def serve():
    desktop = VirtualDesktop()
    for line in sys.stdin:
        try:
            request = json.loads(line)
            result = getattr(desktop, request["method"])(*request.get("args", []))
            response = {"ok": True, "result": result}
        except Exception as error:
            response = {"ok": False, "error": str(error)}
        print(json.dumps(response), flush=True)
    desktop.stop()


class VirtualDesktopClient:
    """Mesma interface do VirtualDesktop, executada no processo filho."""

    METHODS = {"start", "screenshot", "move", "click", "drag", "scroll", "type", "key", "launch", "arrange"}

    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.last_used = time.monotonic()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def touch(self):
        """Marca uso (inclusive leituras pelo DevTools, que não passam pelo processo filho)."""
        self.last_used = time.monotonic()

    def idle_for(self):
        return time.monotonic() - self.last_used

    def _spawn(self):
        root = str(Path(__file__).resolve().parent.parent)
        self.proc = subprocess.Popen(
            [sys.executable, "-s", "-c",
             f"import sys; sys.path.insert(0, {root!r}); from notchly.vdesk import serve; serve()"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def call(self, method, *args):
        self.touch()
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._spawn()
            try:
                self.proc.stdin.write(json.dumps({"method": method, "args": list(args)}, default=str) + "\n")
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
            except (BrokenPipeError, OSError):
                line = ""
            if not line:
                self._discard()
                raise VirtualDesktopError("your desktop window was closed (it reopens on the next action)")
            response = json.loads(line)
        if not response["ok"]:
            raise VirtualDesktopError(response["error"])
        return response["result"]

    def __getattr__(self, name):
        if name in self.METHODS:
            return lambda *args: self.call(name, *args)
        raise AttributeError(name)

    def _discard(self):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()
            # o filho fecha os apps (até APP_CLOSE_TIMEOUT + SIGKILL) e o Xephyr antes de sair
            proc.wait(timeout=APP_CLOSE_TIMEOUT + 10)
        except Exception:
            proc.kill()
            proc.wait()
        proc.stdout.close()

    def stop(self):
        with self.lock:
            self._discard()
