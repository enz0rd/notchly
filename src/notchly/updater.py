"""
Atualização automática pelas releases do GitHub.

- AppImage: baixa a nova AppImage, confere o SHA-256 informado pelo GitHub e
  troca o arquivo de uma vez (o assistente reinicia quando estiver parado).
- Pacote .deb/.rpm (em /opt/notchly): baixa e confere o pacote e pede a senha
  pelo diálogo do sistema (pkexec) para instalar. Se o usuário recusar, essa
  versão não é oferecida de novo.
- macOS (/Applications/Notchly.app): o mesmo com o .pkg, com a senha pedida
  pelo diálogo do macOS.
- Windows (instalado pelo .msi): baixa o .msi; quando o assistente fica livre, ele
  sai e deixa um processo à parte instalando e abrindo o Notchly de novo.
- Rodando do código-fonte (sem arquivo VERSION): não faz nada.
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import threading
from pathlib import Path
from urllib.request import Request, urlopen

from . import config, system, windows

REPO = "enz0rd/notchly"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
FIRST_CHECK = 120            # s depois de iniciar
CHECK_EVERY = 6 * 3600       # s entre verificações
MAX_BYTES = 1_000_000_000
APPIMAGE_ASSET = "Notchly-x86_64.AppImage"
PACKAGE_DIR = Path("/opt/notchly")
MAC_APP = Path("/Applications/Notchly.app")
UPDATING = config.STATE_DIR / "updating"   # o instalador do macOS reabre o app: não é para configurar
STATE = config.STATE_DIR / "update.json"   # {"declined": "0.3.0", "installed": "0.3.0"}


class UpdateError(RuntimeError):
    pass


def current_version():
    try:
        return (Path(__file__).with_name("VERSION").read_text().strip()) or None
    except OSError:
        return None


def parse(version):
    """'v0.2.10' -> (0, 2, 10); usado só para comparar."""
    return tuple(int(n) for n in re.findall(r"\d+", str(version or ""))[:4])


def install_kind():
    """("appimage", caminho) | ("deb"|"rpm"|"pkg"|"msi", None) | (None, None)."""
    if system.WINDOWS:
        return ("msi", None) if installed_by_msi() else (None, None)
    if system.MAC:
        return ("pkg", None) if system.app_bundle() == MAC_APP else (None, None)
    appimage = os.environ.get("APPIMAGE")
    if appimage and appimage.endswith(".AppImage"):
        path = Path(appimage)
        if path.is_file() and os.access(path.parent, os.W_OK):
            return "appimage", path
        return None, None
    here = Path(__file__).resolve()
    if PACKAGE_DIR in here.parents:
        if Path("/var/lib/dpkg/info/notchly.list").exists():
            return "deb", None
        if shutil.which("rpm") and subprocess.run(["rpm", "-q", "notchly"], capture_output=True,
                                                  env=config.clean_env()).returncode == 0:
            return "rpm", None
    return None, None


def installed_by_msi():
    """O .msi instala em Arquivos de Programas\\Notchly\\app\\notchly."""
    folder = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles")
    return bool(folder) and Path(__file__).resolve().parents[2] == Path(folder).resolve() / "Notchly"


def latest_release():
    request = Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "Notchly-updater"})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def mac_arch():
    """O pacote certo para este Mac. No Rosetta o programa se vê como x86_64: quem instalou
    o de Intel num Apple Silicon passa para o nativo na atualização."""
    if platform.machine() == "arm64":
        return "arm64"
    try:
        translated = subprocess.run(["/usr/sbin/sysctl", "-n", "sysctl.proc_translated"],
                                    capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        translated = ""
    return "arm64" if translated == "1" else "intel"


def pick_asset(release, kind):
    for asset in release.get("assets", []):
        name = asset.get("name", "")
        if (kind == "appimage" and name == APPIMAGE_ASSET
                or kind == "deb" and name.startswith("notchly_") and name.endswith("_amd64.deb")
                or kind == "rpm" and name.startswith("notchly-") and name.endswith(".x86_64.rpm")
                or kind == "pkg" and name.startswith("Notchly-") and name.endswith(f"-macos-{mac_arch()}.pkg")
                or kind == "msi" and name.startswith("Notchly-") and name.endswith("-x64.msi")):
            return asset
    return None


def download(asset, dest):
    """Baixa um arquivo da release conferindo origem, tamanho e SHA-256."""
    url = asset.get("browser_download_url", "")
    digest = asset.get("digest") or ""
    size = int(asset.get("size") or 0)
    if not url.startswith(DOWNLOADS):
        raise UpdateError(f"unexpected download address: {url}")
    if not digest.startswith("sha256:"):
        raise UpdateError("the release does not publish a SHA-256 for this file")
    if not 0 < size <= MAX_BYTES:
        raise UpdateError(f"unexpected size: {size}")
    expected = digest.split(":", 1)[1].lower()
    sha = hashlib.sha256()
    got = 0
    tmp = dest.with_name(dest.name + ".part")
    try:
        request = Request(url, headers={"User-Agent": "Notchly-updater"})
        with urlopen(request, timeout=60) as response, open(tmp, "wb") as out:
            while chunk := response.read(1 << 20):
                got += len(chunk)
                if got > size:
                    raise UpdateError("the download is larger than announced")
                sha.update(chunk)
                out.write(chunk)
        if got != size or sha.hexdigest() != expected:
            raise UpdateError("the downloaded file does not match the release checksum")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def load_state():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(**values):
    state = load_state()
    state.update(values)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state))


def install_appimage(asset, target):
    staged = download(asset, target.with_name(target.name + ".update"))
    try:
        with open(staged, "rb") as file:
            if file.read(4) != b"\x7fELF":
                raise UpdateError("the downloaded AppImage is not an executable")
        staged.chmod(0o755)
        # Troca atômica: a AppImage em uso continua montada até o reinício
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def install_package(asset, kind):
    folder = config.STATE_DIR / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    package = download(asset, folder / asset["name"])
    if kind == "deb":
        command = ["pkexec", "apt-get", "install", "-y", str(package)]
    elif shutil.which("dnf"):
        command = ["pkexec", "dnf", "install", "-y", str(package)]
    elif shutil.which("zypper"):
        command = ["pkexec", "zypper", "--non-interactive", "install", "--allow-unsigned-rpm", str(package)]
    else:
        raise UpdateError("no package manager found to install the update")
    if not shutil.which("pkexec"):
        raise UpdateError("pkexec is not available to install the update")
    try:
        return subprocess.run(command, env=config.clean_env()).returncode == 0
    finally:
        package.unlink(missing_ok=True)


def install_mac_package(asset):
    folder = config.STATE_DIR / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    package = download(asset, folder / asset["name"])
    UPDATING.touch()
    try:
        # O caminho vai como argumento, nunca dentro do texto do script
        return subprocess.run(
            ["/usr/bin/osascript", "-e", "on run argv",
             "-e", 'do shell script "/usr/sbin/installer -pkg " & quoted form of (item 1 of argv) '
                   '& " -target /" with administrator privileges',
             "-e", "end run", str(package)], capture_output=True, env=config.clean_env()).returncode == 0
    finally:
        package.unlink(missing_ok=True)


MSI_SCRIPT = ("Start-Process msiexec.exe -ArgumentList ('/i \"' + $env:NOTCHLY_MSI + '\" /passive /norestart') "
              "-Wait; Start-Process $env:NOTCHLY_PYTHON -ArgumentList ('-s -E \"' + $env:NOTCHLY_RUN + '\" start')")


def download_msi(asset):
    folder = config.STATE_DIR / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.msi"):
        old.unlink(missing_ok=True)
    return download(asset, folder / asset["name"])


def start_msi_update():
    """Chamado pelo motor na saída: instala o .msi baixado, num processo que continua sozinho."""
    from . import launcher
    package = next((config.STATE_DIR / "updates").glob("*.msi"), None)
    if package is None:
        return
    subprocess.Popen(
        [windows.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", MSI_SCRIPT],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**config.clean_env(), "NOTCHLY_MSI": str(package), "NOTCHLY_RUN": str(launcher.RUN_PY),
             "NOTCHLY_PYTHON": launcher.python(windowless=True)},
        creationflags=windows.NO_WINDOW | 0x200)      # CREATE_NEW_PROCESS_GROUP


def check_and_install(log=print):
    """Uma verificação. Devolve a versão instalada (no Windows, pronta para instalar) ou None."""
    current = current_version()
    kind, target = install_kind()
    if not current or not kind:
        return None
    release = latest_release()
    latest = str(release.get("tag_name", "")).lstrip("v")
    if release.get("draft") or release.get("prerelease") or parse(latest) <= parse(current):
        return None
    asset = pick_asset(release, kind)
    if asset is None:
        log(f"Atualização {latest} não tem arquivo para esta instalação ({kind}).")
        return None
    if kind == "msi":
        if load_state().get("declined") == latest:
            return None
        log(f"Atualização: baixando o instalador da versão {latest}…")
        # Se a instalação for recusada, esta versão não é oferecida de novo
        download_msi(asset)
        save_state(declined=latest, installed=latest)
        return latest
    if kind == "appimage":
        log(f"Atualização: baixando a versão {latest}…")
        install_appimage(asset, target)
    else:
        if load_state().get("declined") == latest:
            return None
        log(f"Atualização: baixando o pacote da versão {latest}…")
        if not (install_mac_package(asset) if kind == "pkg" else install_package(asset, kind)):
            save_state(declined=latest)
            log(f"Atualização {latest} não foi instalada (senha recusada ou erro do gerenciador de pacotes).")
            return None
    save_state(installed=latest)
    log(f"Atualização {latest} instalada; o assistente reinicia quando estiver livre.")
    return latest


class Updater:
    """Verifica em segundo plano e avisa (on_ready) quando há uma versão nova instalada."""

    def __init__(self, on_ready, log=print):
        self.on_ready = on_ready
        self.log = log
        self.stop_event = threading.Event()

    def start(self):
        threading.Thread(target=self.loop, daemon=True).start()

    def stop(self):
        self.stop_event.set()

    def loop(self):
        wait = FIRST_CHECK
        while not self.stop_event.wait(wait):
            wait = CHECK_EVERY
            try:
                version = check_and_install(self.log)
            except Exception as error:   # rede fora, GitHub indisponível etc.: tenta depois
                self.log(f"Atualização: não foi possível verificar ({error}).")
                continue
            if version:
                self.on_ready(version)
                return


def just_updated():
    """Versão para a qual acabou de atualizar (para avisar o usuário uma vez)."""
    state = load_state()
    version = current_version()
    if version and state.get("installed") == version and not state.get("announced") == version:
        save_state(announced=version)
        return version
    return None
