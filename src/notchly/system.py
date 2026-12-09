"""
Diferenças entre Linux, Windows e macOS num lugar só (só biblioteca padrão).

O Linux continua como sempre foi; Windows e macOS são experimentais. O nome do
módulo não é platform.py de propósito: os scripts Qt rodam de dentro desta pasta.
"""

import os
import signal
import ssl
import subprocess
import sys
from pathlib import Path

LINUX = sys.platform.startswith("linux")
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
NAME = "Windows" if WINDOWS else "macOS" if MAC else "Linux"
LAYER_SHELL_LIBS = ("/usr/lib64/libgtk4-layer-shell.so.0", "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0",
                    "/usr/lib/libgtk4-layer-shell.so.0")


def missing_qt_libs(pyside_dir):
    """Bibliotecas do sistema que faltam ao plugin xcb do Qt embutido ([] = ele carrega).
    O PySide6 do pacote traz o Qt, mas o plugin xcb usa as libs X11 do sistema."""
    plugin = Path(pyside_dir) / "Qt" / "plugins" / "platforms" / "libqxcb.so"
    if not plugin.exists():
        return ["libqxcb.so"]
    try:
        out = subprocess.run(["ldd", str(plugin)], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []       # sem ldd não dá para saber: tenta abrir mesmo assim
    return sorted({line.split()[0] for line in out.splitlines() if "not found" in line})


def find_layer_shell_lib():
    """Caminho do gtk4-layer-shell, ou None. No Debian o ldconfig (/usr/sbin) fica fora
    do PATH do usuário, então os lugares conhecidos também são conferidos."""
    try:
        out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
    except OSError:
        out = ""
    for line in out.splitlines():
        if "libgtk4-layer-shell.so" in line and "x86-64" in line and "=>" in line:
            return line.split("=>")[-1].strip()
    return next((path for path in LAYER_SHELL_LIBS if os.path.exists(path)), None)


def gtk_notch_possible(env=None):
    """O notch GTK precisa de um Wayland com layer-shell: o GNOME não tem, nem o X11.
    Nesses casos vale o notch Qt, que abre uma janela no X/XWayland."""
    env = os.environ if env is None else env
    return bool(env.get("WAYLAND_DISPLAY")) and "GNOME" not in env.get("XDG_CURRENT_DESKTOP", "").upper()


def trust_certificates():
    """Soma os certificados raiz do certifi aos do sistema, no HTTPS do urllib.

    O Windows só guarda uma raiz depois que um programa dele precisa dela (num Windows novo
    faltam muitas), e o Python embutido no macOS não lê o Keychain: sem isto os downloads
    falham com CERTIFICATE_VERIFY_FAILED. No Linux, os do sistema bastam.
    """
    if LINUX:
        return
    try:
        import certifi
    except ImportError:
        return

    def context(*args, **kwargs):
        created = ssl.create_default_context(*args, **kwargs)    # continua conferindo tudo
        created.load_verify_locations(certifi.where())
        return created

    ssl._create_default_https_context = context


def app_bundle():
    """O Notchly.app em que este código está (macOS), ou None."""
    for parent in Path(__file__).resolve().parents:
        if parent.suffix == ".app":
            return parent
    return None


WINDOWS_DEVICES = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)}


def _windows_private(part):
    # AppData: pasta Inicializar (execução no logon), senhas e perfis de navegador.
    # PowerShell em Documentos: o perfil roda a cada terminal aberto.
    # "~", ":" e ponto/espaço no fim: formas de escrever o mesmo nome (APPDAT~1) ou fluxos ocultos
    return (part in ("appdata", "windowspowershell", "powershell") or "~" in part or ":" in part
            or part != part.rstrip(". ") or part.split(".")[0] in WINDOWS_DEVICES)


def private_parts(parts):
    """True se o caminho (relativo à pasta pessoal) passa por uma pasta fora do alcance da IA."""
    if any(part.startswith(".") for part in parts):
        return True
    if WINDOWS:
        return any(_windows_private(part.lower()) for part in parts)
    # ~/Library: LaunchAgents (execução no login), chaveiros e dados de navegador
    return MAC and bool(parts) and parts[0].lower() == "library"


def base_dirs(home=None):
    """(configuração, dados, estado): pastas onde entra a subpasta do app."""
    home = Path(home) if home else Path.home()
    if WINDOWS:
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return roaming, local, local
    if MAC:
        support = home / "Library" / "Application Support"
        return support, support, home / "Library" / "Logs"

    def xdg(var, default):
        value = os.environ.get(var)
        return Path(value) if value else home / default

    return (xdg("XDG_CONFIG_HOME", ".config"), xdg("XDG_DATA_HOME", ".local/share"),
            xdg("XDG_STATE_HOME", ".local/state"))


def lock_instance(path):
    """Arquivo travado enquanto o processo viver, ou None se outro já o travou."""
    handle = open(path, "a+")
    try:
        if WINDOWS:
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def new_group():
    """Argumentos do Popen para o filho ter um grupo próprio (e poder ser encerrado inteiro)."""
    if WINDOWS:
        # getattr: a constante só existe no Python do Windows
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)}
    return {"start_new_session": True}


def stop_tree(proc, timeout=3):
    """Encerra um processo aberto com new_group() e os filhos dele."""
    if proc.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.wait(timeout=timeout)
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=timeout)
    except ProcessLookupError:
        return
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=timeout)
