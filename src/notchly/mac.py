"""
Ações do computador no macOS, só com a biblioteca padrão e os programas do sistema.

Os programas são chamados pelo caminho completo: um app aberto pelo `open` recebe
um PATH mínimo do launchd.
"""

import ctypes
import os
import plistlib
import re
import subprocess
import time
from pathlib import Path

from . import system
from .config import clean_env

OPEN = "/usr/bin/open"
OSASCRIPT = "/usr/bin/osascript"
FRAMEWORKS = "/System/Library/Frameworks"

APP_DIRS = ("/Applications", "/System/Applications", "~/Applications")
EXTRA_APPS = ("/System/Library/CoreServices/Finder.app",)
LANGUAGE_FOLDERS = ("en", "pt", "pt_BR", "pt-BR", "pt_PT", "es", "fr", "de", "it")
BROWSERS = ("com.apple.Safari", "com.google.Chrome", "org.chromium.Chromium", "com.brave.Browser",
            "com.microsoft.edgemac", "org.mozilla.firefox", "com.vivaldi.Vivaldi", "com.operasoftware.Opera",
            "company.thebrowser.Browser", "app.zen-browser.zen")
# O que no Linux vem do campo Categories do .desktop
CATEGORIES = {
    **{bundle: "WebBrowser" for bundle in BROWSERS},
    "com.apple.Terminal": "TerminalEmulator", "com.googlecode.iterm2": "TerminalEmulator",
    "com.apple.finder": "FileManager", "com.apple.systempreferences": "Settings",
    "com.apple.calculator": "Calculator", "com.apple.TextEdit": "TextEditor",
}
EDITORS = ("com.microsoft.VSCode", "com.vscodium", "dev.zed.Zed", "com.sublimetext.4", "com.sublimetext.3")
# Nomes de executável que vários apps compartilham: encerrar por eles fecharia outros
SHARED_EXECUTABLES = {"Electron", "applet", "droplet", "python", "Python", "java", "sh", "bash", "zsh"}


def _run(argv, timeout=10):
    result = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout,
                            env=clean_env())
    return result.returncode, (result.stdout + result.stderr).strip()


def _out(argv, timeout=10):
    """Só a saída, ou "" se o programa falhar."""
    try:
        code, out = _run(argv, timeout)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out if code == 0 else ""


def applescript(*lines, args=(), timeout=10):
    """Roda o AppleScript; o que vem de fora entra por `args` (argv), nunca no texto do script."""
    script = ["on run argv", *lines, "end run"] if args else list(lines)
    command = [OSASCRIPT]
    for line in script:
        command += ["-e", line]
    return _run(command + [str(a) for a in args], timeout)


def notify(title, body):
    try:
        applescript("display notification (item 2 of argv) with title (item 1 of argv)", args=(title, body))
    except (OSError, subprocess.TimeoutExpired):
        pass


# ==========================================
# APLICATIVOS
# ==========================================

def _plist(path):
    try:
        with open(path, "rb") as file:
            data = plistlib.load(file)
    except Exception:    # arquivo ausente, ou .strings em texto, que o plistlib não lê
        return {}
    return data if isinstance(data, dict) else {}


def _localized_names(resources):
    """Nomes traduzidos ("Calculadora" para o Calculator.app)."""
    tables = list(_plist(resources / "InfoPlist.loctable").items())
    tables = [table for language, table in tables if language in LANGUAGE_FOLDERS]
    tables += [_plist(resources / f"{language}.lproj" / "InfoPlist.strings") for language in LANGUAGE_FOLDERS]
    names = []
    for table in tables:
        if isinstance(table, dict):
            names += [table[k] for k in ("CFBundleDisplayName", "CFBundleName") if isinstance(table.get(k), str)]
    return list(dict.fromkeys(names))


def _app_paths():
    for folder in APP_DIRS:
        root = Path(os.path.expanduser(folder))
        # um nível de subpasta: /Applications/Utilities, pastas de pacotes da Adobe etc.
        yield from sorted(root.glob("*.app"))
        yield from sorted(p for p in root.glob("*/*.app") if p.parent.suffix != ".app")
    yield from (Path(p) for p in EXTRA_APPS if Path(p).exists())


def list_apps(normalize):
    apps = {}
    for path in _app_paths():
        contents = path / "Contents"
        info = _plist(contents / "Info.plist")
        bundle = str(info.get("CFBundleIdentifier") or path.stem)
        if bundle in apps or info.get("LSBackgroundOnly") in (True, "1", "YES"):
            continue
        name = str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or path.stem)
        words = [name, path.stem, str(info.get("CFBundleName") or ""),
                 *_localized_names(contents / "Resources")]
        apps[bundle] = {
            "id": bundle,
            "path": str(path),
            "name": name,
            "title": normalize(name),
            "words": normalize(" ".join(words)),
            "categories": [CATEGORIES.get(bundle, "")],
            "executable": str(info.get("CFBundleExecutable") or ""),
        }
    return apps


def default_browser():
    """Identificador do app que abre https (Safari quando o usuário nunca trocou)."""
    data = _plist(Path.home() / "Library/Preferences/com.apple.LaunchServices/"
                                "com.apple.launchservices.secure.plist")
    for handler in data.get("LSHandlers", []):
        if handler.get("LSHandlerURLScheme") == "https" and handler.get("LSHandlerRoleAll"):
            wanted = handler["LSHandlerRoleAll"].lower()    # o sistema grava em minúsculas
            return next((b for b in BROWSERS if b.lower() == wanted), handler["LSHandlerRoleAll"])
    return "com.apple.Safari"


def open_application(path, target=None):
    command = [OPEN, "-a", path, target] if target else [OPEN, path]
    code, out = _run(command, timeout=20)
    return (True, "") if code == 0 else (False, out[:200])


def _regex_escape(text):
    return re.sub(r"([.^$*+?{}\[\]()|\\])", r"\\\1", text)


def close_application(app):
    """Encerra (SIGTERM) o app pelo caminho do executável dele; não precisa de permissão."""
    own = system.app_bundle()
    if own is not None and Path(app["path"]) == own:
        return False
    code, _ = _run(["/usr/bin/pkill", "-f", "^" + _regex_escape(app["path"] + "/Contents/MacOS/")])
    executable = app.get("executable")
    if code != 0 and executable and executable not in SHARED_EXECUTABLES:
        # O Safari, por exemplo, roda de um volume do sistema, e não de /Applications
        code, _ = _run(["/usr/bin/pkill", "-x", _regex_escape(executable)])
    return code == 0


# ==========================================
# SOM E MÍDIA
# ==========================================

def set_volume(percent=None, change=None, mute=None):
    if mute is not None:
        code, out = applescript(f"set volume output muted {'true' if mute else 'false'}")
    elif percent is not None or change is not None:
        if percent is None:
            current = _out([OSASCRIPT, "-e", "output volume of (get volume settings)"])
            if not current.isdigit():
                return "This sound output does not let the system change its volume."
            percent = int(current) + int(change)
        code, out = applescript(f"set volume output volume {max(0, min(int(percent), 100))}")
    else:
        code, out = 0, ""
    if code != 0:
        return f"Failed: {out[:200]}"
    return f"Done. {_out([OSASCRIPT, '-e', 'get volume settings'])}".strip()


# Teclas de mídia do teclado (NX_KEYTYPE_*): valem para qualquer player, inclusive no navegador
MEDIA_KEYS = {"play_pause": 16, "stop": None, "next": 17, "previous": 18}
PLAYER_COMMANDS = {"play_pause": "playpause", "next": "next track", "previous": "previous track",
                   "stop": "pause"}
MEDIA_KEY_SCRIPT = """ObjC.import('Cocoa');
function run(argv) {
  const key = parseInt(argv[0], 10);
  for (const state of [0xa, 0xb]) {
    const event = $.NSEvent.otherEventWithTypeLocationModifierFlagsTimestampWindowNumberContextSubtypeData1Data2(
      14, $.NSZeroPoint, state << 8, 0, 0, $(), 8, (key << 16) | (state << 8), -1);
    $.CGEventPost(0, event.CGEvent);
  }
}"""


def _framework_check(framework, function):
    """True/False de uma pergunta de permissão do sistema; None se não der para perguntar."""
    try:
        library = ctypes.CDLL(f"{FRAMEWORKS}/{framework}.framework/{framework}")
        check = getattr(library, function)
        check.restype = ctypes.c_bool
        check.argtypes = []
        return bool(check())
    except (OSError, AttributeError):
        return None


def open_privacy_settings(pane):
    subprocess.run([OPEN, f"x-apple.systempreferences:com.apple.preference.security?Privacy_{pane}"],
                   capture_output=True)


def media_control(action):
    if action not in MEDIA_KEYS:
        return f"Unknown media action: {action}"
    for player in ("Spotify", "Music"):
        if _run(["/usr/bin/pgrep", "-x", player])[0] != 0:
            continue
        code, _ = applescript(f'tell application "{player}" to {PLAYER_COMMANDS[action]}')
        if code == 0:
            return f"Done ({player})."
    if action == "stop":    # a tecla só alterna: poderia voltar a tocar o que está parado
        return "Stop is not available for this player; ask for play/pause instead."
    if _framework_check("ApplicationServices", "AXIsProcessTrusted") is False:
        open_privacy_settings("Accessibility")
        return ("macOS blocked the media key: the user must allow Notchly in System Settings > Privacy & "
                "Security > Accessibility (that page was just opened), then ask again.")
    code, out = _run([OSASCRIPT, "-l", "JavaScript", "-e", MEDIA_KEY_SCRIPT, str(MEDIA_KEYS[action])])
    return "Done." if code == 0 else f"Failed: {out[:200]}"


# ==========================================
# TELA
# ==========================================

def screenshot(path):
    """None se deu certo, ou o motivo."""
    if _framework_check("CoreGraphics", "CGPreflightScreenCaptureAccess") is False:
        # Sem a permissão o screencapture "funciona", mas só mostra o papel de parede
        _framework_check("CoreGraphics", "CGRequestScreenCaptureAccess")
        open_privacy_settings("ScreenCapture")
        return ("macOS blocked the screen capture: the user must allow Notchly in System Settings > Privacy & "
                "Security > Screen Recording (that page was just opened), then restart Notchly.")
    code, out = _run(["/usr/sbin/screencapture", "-x", str(path)], timeout=20)
    return None if code == 0 and Path(path).exists() else f"Failed: {out[:200]}"


def lock_screen():
    try:
        login = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login")
        if login.SACLockScreenImmediate() == 0:
            return "Screen locked."
    except (OSError, AttributeError):
        pass
    # Reserva: apaga a tela (trava se o Mac pede a senha logo ao acordar)
    if _run(["/usr/bin/pmset", "displaysleepnow"])[0] != 0:
        return "Failed to lock the screen."
    return ("The display was turned off, but the screen only locks if this Mac asks for the password right "
            "away on wake; tell the user that.")


# ==========================================
# USO DO SISTEMA
# ==========================================

def parse_cpu(top_output):
    """% de uso pela última linha "CPU usage: ... 87.80% idle" do top."""
    idle = re.findall(r"CPU usage:.*?([\d.]+)% idle", top_output)
    return max(0.0, min(100.0 - float(idle[-1]), 100.0)) if idle else 0.0


def parse_vm_stat(output):
    """Bytes em uso (ativa + fixa + comprimida), como o Monitor de Atividade."""
    page = re.search(r"page size of (\d+) bytes", output)
    pages = dict(re.findall(r"^(.+?):\s+(\d+)\.", output, re.M))
    used = sum(int(pages.get(key, 0)) for key in
               ("Pages active", "Pages wired down", "Pages occupied by compressor"))
    return used * (int(page.group(1)) if page else 4096)


def parse_swap(output):
    """(usado, total) de "total = 2048.00M  used = 512.25M  free = ..."."""
    units = {"K": 2**10, "M": 2**20, "G": 2**30}
    found = {key: float(value) * units[unit]
             for key, value, unit in re.findall(r"(total|used) = ([\d.]+)([KMG])", output)}
    return found.get("used", 0), found.get("total", 0)


def parse_processes(output, cores, limit):
    processes = []
    for line in output.splitlines():
        parts = line.split(None, 2)
        if len(parts) != 3:
            continue
        try:
            cpu, rss = float(parts[0].replace(",", ".")), int(parts[1]) * 1024
        except ValueError:
            continue
        # o ps conta 100% por núcleo; aqui é % do processador inteiro
        processes.append({"name": parts[2].rsplit("/", 1)[-1], "cpu": cpu / cores, "rss": rss})
    processes.sort(key=lambda p: (p["cpu"], p["rss"]), reverse=True)
    return processes[:limit]


def _uptime(boottime):
    match = re.search(r"sec = (\d+)", boottime)
    if not match:
        return ""
    days, rest = divmod(max(0, int(time.time()) - int(match.group(1))), 86400)
    hours, rest = divmod(rest, 3600)
    return (f"{days}d " if days else "") + f"{hours}h{rest // 60:02d}"


def _disk():
    for mount in ("/System/Volumes/Data", "/"):    # o "/" é o volume selado do sistema
        try:
            st = os.statvfs(mount)
        except OSError:
            continue
        total = st.f_blocks * st.f_frsize
        if total:
            return [{"mount": "/", "used": total - st.f_bavail * st.f_frsize, "total": total}]
    return []


def snapshot(top_processes=5):
    """Mesmo formato do sysinfo.snapshot (sem GPU nem temperatura, que o macOS não informa)."""
    cores = os.cpu_count() or 1
    sysctl = lambda name: _out(["/usr/sbin/sysctl", "-n", name])    # noqa: E731
    total = sysctl("hw.memsize")
    swap_used, swap_total = parse_swap(sysctl("vm.swapusage"))
    load = os.getloadavg()
    return {
        "cpu": {"percent": parse_cpu(_out(["/usr/bin/top", "-l", "2", "-n", "0", "-s", "1"], timeout=20)),
                "cores": cores, "model": sysctl("machdep.cpu.brand_string"), "temp": None},
        "memory": {"used": parse_vm_stat(_out(["/usr/bin/vm_stat"])), "total": int(total) if total.isdigit() else 0},
        "swap": {"used": swap_used, "total": swap_total},
        "gpus": [],
        "disks": _disk(),
        "top": parse_processes(_out(["/bin/ps", "-A", "-o", "pcpu=,rss=,comm="]), cores, top_processes),
        "uptime": _uptime(sysctl("kern.boottime")),
        "load": f"{load[0]:.2f} {load[1]:.2f} {load[2]:.2f}",
    }
