"""
Ações do computador no Windows, só com a biblioteca padrão (ctypes, winreg) e o
PowerShell que vem no sistema. Mesmos nomes de funções do mac.py.

O que vem do modelo de IA nunca entra no texto de um script: vai por variável de
ambiente. E as saídas lidas são sempre JSON ou código de saída, porque o texto do
Windows é traduzido.
"""

import ctypes
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

from . import system
from .config import clean_env

POWERSHELL = "powershell.exe"
# Sem BOM: o PowerShell 5.1 o poria no começo da saída, e o JSON não abriria
UTF8 = "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false; "
NO_WINDOW = 0x08000000


def hidden():
    """O assistente roda sem console: sem isto cada programa auxiliar pisca uma janela preta."""
    return {"creationflags": NO_WINDOW} if system.WINDOWS else {}


def powershell(script, env=None, timeout=20):
    """(código, saída, erro) de um script nosso."""
    try:
        result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", UTF8 + script],
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=timeout, env={**clean_env(), **(env or {})}, **hidden())
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"[windows] PowerShell: {type(error).__name__}", flush=True)
        return -1, "", str(error)
    if result.returncode not in (0, 3):     # 3: "não achei", nos nossos scripts
        print(f"[windows] PowerShell saiu com {result.returncode}: {result.stderr.strip()[:500]}", flush=True)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def powershell_json(script, **options):
    """Lista de objetos de um `... | ConvertTo-Json`, ou [] se falhar."""
    code, out, _ = powershell(script, **options)
    if code != 0 or not out:
        return []
    try:
        data = json.loads(out.lstrip("\ufeff"))
    except ValueError:
        print(f"[windows] resposta do PowerShell não é JSON: {out[:200]!r}", flush=True)
        return []
    return data if isinstance(data, list) else [data]


def notify(title, body):
    """Balão do próprio sistema: não exige registrar o app, como as notificações novas."""
    script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
              "$i = New-Object System.Windows.Forms.NotifyIcon; "
              "$i.Icon = [System.Drawing.SystemIcons]::Information; $i.Visible = $true; "
              "$i.ShowBalloonTip(8000, $env:NOTCHLY_TITLE, $env:NOTCHLY_BODY, 'Info'); "
              "Start-Sleep 9; $i.Dispose()")
    try:
        subprocess.Popen([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**clean_env(), "NOTCHLY_TITLE": title, "NOTCHLY_BODY": body}, **hidden())
    except OSError:
        pass


# ==========================================
# PASTAS DO USUÁRIO
# ==========================================

KNOWN_FOLDERS = {
    "DOCUMENTS": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "DOWNLOAD": "374DE290-123F-4565-9164-39C4925E467B",
    "DESKTOP": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "PICTURES": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "MUSIC": "4BD8D571-6D19-48D3-BE97-422220080E43", "VIDEOS": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}


def _guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def known_folder(kind):
    """O caminho real: no Windows 11, Documentos e Área de Trabalho costumam estar no OneDrive."""
    if kind not in KNOWN_FOLDERS:
        return None
    try:
        path = ctypes.c_wchar_p()
        result = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(_guid(KNOWN_FOLDERS[kind])), 0, None, ctypes.byref(path))
        value = path.value
        ctypes.windll.ole32.CoTaskMemFree(path)
    except (OSError, AttributeError):
        return None
    return Path(value) if result == 0 and value else None


# ==========================================
# APLICATIVOS
# ==========================================

BROWSERS = {"msedge": "msedge.exe", "chrome": "chrome.exe", "firefox": "firefox.exe", "brave": "brave.exe",
            "vivaldi": "vivaldi.exe", "opera": "opera.exe"}
# O que no Linux vem do campo Categories do .desktop (procurado no identificador do app)
CATEGORIES = (("windowscalculator", "Calculator"), ("notepad", "TextEditor"),
              ("windowsterminal", "TerminalEmulator"), ("\\cmd.exe", "TerminalEmulator"),
              ("powershell.exe", "TerminalEmulator"), ("microsoft.windows.explorer", "FileManager"),
              ("immersivecontrolpanel", "Settings"))
# Programa da "ProgId" que o usuário escolheu para abrir https
PROG_IDS = {"msedge": "msedge", "chrome": "chrome", "firefox": "firefox", "brave": "brave",
            "vivaldi": "vivaldi", "opera": "opera"}


def _browser_key(app_id, name):
    text = f"{app_id} {name}".lower()
    return next((key for key in BROWSERS if key in text), None)


def list_apps(normalize):
    """Os apps do menu Iniciar, da Microsoft Store e comuns, com os nomes no idioma do Windows."""
    apps = {}
    entries = powershell_json("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress", timeout=30)
    for entry in entries:
        name, app_id = str(entry.get("Name") or ""), str(entry.get("AppID") or "")
        if not name or not app_id or app_id.lower().startswith(("http:", "https:")) or app_id in apps:
            continue
        category = next((c for key, c in CATEGORIES if key in app_id.lower()), "")
        if not category and _browser_key(app_id, name):
            category = "WebBrowser"
        executable = Path(app_id.replace("\\", "/")).stem if app_id.lower().endswith(".exe") else ""
        apps[app_id] = {"id": app_id, "path": app_id, "name": name, "title": normalize(name),
                        "words": normalize(f"{name} {executable}"), "categories": [category],
                        "executable": executable}
    return apps


def _registry(hive, key, value=""):
    try:
        import winreg
        with winreg.OpenKey(getattr(winreg, hive), key) as handle:
            return str(winreg.QueryValueEx(handle, value)[0])
    except (ImportError, OSError):
        return ""


def default_browser(apps=None):
    prog_id = _registry("HKEY_CURRENT_USER", r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations"
                                             r"\https\UserChoice", "ProgId").lower()
    wanted = next((key for part, key in PROG_IDS.items() if part in prog_id), "msedge")
    return next((app["id"] for app in (apps or {}).values()
                 if _browser_key(app["id"], app["name"]) == wanted), "")


def browser_executable(app_id, name=""):
    key = _browser_key(app_id, name)
    if not key:
        return None
    path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{BROWSERS[key]}"
    found = _registry("HKEY_CURRENT_USER", path) or _registry("HKEY_LOCAL_MACHINE", path)
    found = found.strip('"')
    return found if found and os.path.isfile(found) else None


def open_application(app_id, target=None, name=""):
    """`app_id` vem da lista do sistema. Com `target` (um site), só navegadores conhecidos."""
    if target:
        executable = browser_executable(app_id, name)    # o do Firefox é um código: só o nome diz
        if not executable:
            return False, "that browser's program was not found"
        command = [executable, target]
    else:
        command = ["explorer.exe", "shell:AppsFolder\\" + app_id]
    try:
        # o explorer sai com 1 mesmo quando abre: só dá para saber se ele não existe
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=clean_env())
    except OSError as error:
        return False, str(error)
    return True, ""


CLOSE_SCRIPT = (
    "$names = @($env:NOTCHLY_APP, $env:NOTCHLY_EXE) | Where-Object { $_ } | ForEach-Object { $_.ToLower() }; "
    "$found = Get-Process | Where-Object { $p = $_; $_.MainWindowHandle -ne 0 -and $_.Id -ne $PID -and "
    "$_.ProcessName -notlike 'python*' -and @($names | Where-Object { "
    "\"$($p.ProcessName)\".ToLower() -eq $_ -or \"$($p.Description)\".ToLower() -eq $_ -or "
    "\"$($p.Product)\".ToLower() -eq $_ -or \"$($p.MainWindowTitle)\".ToLower() -eq $_ -or "
    "\"$($p.MainWindowTitle)\".ToLower().EndsWith(\" - $_\") }).Count -gt 0 }; "
    "if (-not $found) { exit 3 }; $found | ForEach-Object { [void]$_.CloseMainWindow() }")


def close_application(app):
    """Como clicar no X: o programa ainda pode perguntar se quer salvar."""
    code, _, _ = powershell(CLOSE_SCRIPT, env={"NOTCHLY_APP": app["name"],
                                               "NOTCHLY_EXE": app.get("executable", "")})
    return code == 0


def code_editor():
    """O .exe do editor: o `code` do PATH é um .cmd, e o cmd.exe interpretaria o caminho do projeto."""
    folders = [os.environ.get("LOCALAPPDATA", "") and os.path.join(os.environ["LOCALAPPDATA"], "Programs"),
               os.environ.get("ProgramFiles", "")]
    for folder in filter(None, folders):
        for name in (r"Microsoft VS Code\Code.exe", r"VSCodium\VSCodium.exe", r"Sublime Text\sublime_text.exe"):
            path = os.path.join(folder, *name.split("\\"))
            if os.path.isfile(path):
                return path
    return None


# ==========================================
# SOM E MÍDIA
# ==========================================

def _com(pointer, index, *types):
    """Método número `index` da interface COM (a ordem é a do cabeçalho do Windows)."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)
    method = prototype(table[index])

    def call(*args):
        result = method(pointer, *args)
        if result < 0:
            raise OSError(f"COM {result & 0xFFFFFFFF:#010x}")
        return result
    return call


class _Volume:
    """IAudioEndpointVolume da saída de som padrão."""

    def __enter__(self):
        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)
        enumerator, device, self.endpoint = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        result = ole32.CoCreateInstance(
            ctypes.byref(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
            ctypes.byref(_guid("A95664D2-9614-4F35-A746-DE8DB63617E6")), ctypes.byref(enumerator))
        if result < 0:
            raise OSError("no audio device enumerator")
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint(eRender, eMultimedia)
        _com(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(0, 1, ctypes.byref(device))
        # IMMDevice::Activate(IID_IAudioEndpointVolume)
        _com(device, 3, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(
            ctypes.byref(_guid("5CDF2C82-841E-4546-9722-0CF74078229A")), 23, None, ctypes.byref(self.endpoint))
        _com(device, 2)()
        _com(enumerator, 2)()
        return self

    def __exit__(self, *_error):
        _com(self.endpoint, 2)()
        ctypes.windll.ole32.CoUninitialize()

    def level(self):
        value = ctypes.c_float()
        _com(self.endpoint, 9, ctypes.c_void_p)(ctypes.byref(value))
        return round(value.value * 100)

    def set_level(self, percent):
        _com(self.endpoint, 7, ctypes.c_float, ctypes.c_void_p)(percent / 100, None)

    def muted(self):
        value = ctypes.c_int()
        _com(self.endpoint, 15, ctypes.c_void_p)(ctypes.byref(value))
        return bool(value.value)

    def set_muted(self, muted):
        _com(self.endpoint, 14, ctypes.c_int, ctypes.c_void_p)(int(muted), None)


def set_volume(percent=None, change=None, mute=None):
    try:
        with _Volume() as volume:
            if mute is not None:
                volume.set_muted(mute)
            elif percent is not None or change is not None:
                wanted = int(percent) if percent is not None else volume.level() + int(change)
                volume.set_level(max(0, min(wanted, 100)))
            return f"Done. Volume {volume.level()}%" + (" (muted)" if volume.muted() else "") + "."
    except (OSError, AttributeError) as error:
        print(f"[windows] volume: {error}", flush=True)
        return f"Failed: could not control the volume ({error})."


MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def media_control(action):
    if action not in MEDIA_KEYS:
        return f"Unknown media action: {action}"
    user32 = ctypes.windll.user32
    user32.keybd_event(MEDIA_KEYS[action], 0, 0, 0)
    user32.keybd_event(MEDIA_KEYS[action], 0, 2, 0)    # KEYEVENTF_KEYUP
    return "Done."


# ==========================================
# TELA
# ==========================================

SCREENSHOT_CODE = (
    "import sys\n"
    "from PySide6.QtGui import QGuiApplication\n"
    "app = QGuiApplication([])\n"
    "ok = app.primaryScreen().grabWindow(0).save(sys.argv[1], 'PNG')\n"
    "sys.exit(0 if ok else 1)\n")


def screenshot(path):
    """None se deu certo, ou o motivo. Pelo Qt, que respeita a escala da tela."""
    try:
        result = subprocess.run([sys.executable, "-s", "-c", SCREENSHOT_CODE, str(path)], capture_output=True,
                                text=True, errors="replace", timeout=30, env=clean_env(), **hidden())
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"Failed: {error}"
    if result.returncode != 0 or not Path(path).exists():
        print(f"[windows] captura de tela: {result.stderr.strip()[:500]}", flush=True)
        return "Failed to capture the screen."
    return None


def lock_screen():
    return "Screen locked." if ctypes.windll.user32.LockWorkStation() else "Failed to lock the screen."


# ==========================================
# USO DO SISTEMA
# ==========================================

class _Memory(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (name, ctypes.c_ulonglong) for name in
        ("total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "extended")]


def _cpu_times():
    """(total, parado) desde o início, em unidades de 100 ns."""
    idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    return kernel.value + user.value, idle.value      # o tempo de kernel já inclui o parado


def _memory():
    status = _Memory(length=ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    used = status.total - status.available
    swap_total = max(0, status.total_page - status.total)
    swap_used = max(0, min(swap_total, status.total_page - status.available_page - used))
    return {"used": used, "total": status.total}, {"used": swap_used, "total": swap_total}


def _disks():
    kernel32 = ctypes.windll.kernel32
    mask = kernel32.GetLogicalDrives()
    disks = []
    for index in range(26):
        drive = f"{chr(65 + index)}:\\"
        if not mask & (1 << index) or kernel32.GetDriveTypeW(drive) != 3:    # só discos fixos
            continue
        total, free = ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if kernel32.GetDiskFreeSpaceExW(drive, None, ctypes.byref(total), ctypes.byref(free)) and total.value:
            disks.append({"mount": drive[:2], "used": total.value - free.value, "total": total.value})
    return disks


def parse_processes(entries, cores, limit):
    """Do Win32_PerfFormattedData_PerfProc_Process (os nomes dos campos não são traduzidos)."""
    processes = []
    for entry in entries:
        name = str(entry.get("Name") or "")
        if name in ("", "_Total", "Idle"):
            continue
        processes.append({"name": name.split("#")[0], "cpu": float(entry.get("PercentProcessorTime") or 0) / cores,
                          "rss": int(entry.get("WorkingSetPrivate") or 0)})
    processes.sort(key=lambda p: (p["cpu"], p["rss"]), reverse=True)
    return processes[:limit]


def _uptime():
    kernel32 = ctypes.windll.kernel32
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    days, rest = divmod(kernel32.GetTickCount64() // 1000, 86400)
    hours, rest = divmod(rest, 3600)
    return (f"{days}d " if days else "") + f"{hours}h{rest // 60:02d}"


def snapshot(top_processes=5, gpus=lambda: []):
    """Mesmo formato do sysinfo.snapshot (sem temperatura nem carga, que o Windows não informa)."""
    cores = os.cpu_count() or 1
    total1, idle1 = _cpu_times()
    entries = powershell_json(
        "Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | "
        "Select-Object Name, PercentProcessorTime, WorkingSetPrivate | ConvertTo-Json -Compress", timeout=30)
    total2, idle2 = _cpu_times()       # a consulta acima leva o bastante para medir
    memory, swap = _memory()
    return {
        "cpu": {"percent": max(0.0, min(100.0 * (1 - (idle2 - idle1) / max(total2 - total1, 1)), 100.0)),
                "cores": cores, "temp": None,
                "model": " ".join(_registry("HKEY_LOCAL_MACHINE",
                                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
                                            "ProcessorNameString").split())},
        "memory": memory,
        "swap": swap,
        "gpus": gpus(),
        "disks": _disks(),
        "top": parse_processes(entries, cores, top_processes),
        "uptime": _uptime(),
        "load": "",
    }
