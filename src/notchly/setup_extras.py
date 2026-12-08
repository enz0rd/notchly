"""
O que no Linux é do AppImage e do AppRun, para Windows e macOS: o whisper-cli e os
modelos do openWakeWord (que o .msi e o .pkg já trazem) e o início com o sistema.
"""

import hashlib
import plistlib
import shutil
from pathlib import Path

from . import config, launcher, system

WHISPER_URL = "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip"
WHISPER_SHA256 = "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b"
WHISPER_DIR = config.DATA_DIR / "whisper-bin"                      # baixado pela instalação do .zip
BUNDLED_WHISPER = Path(__file__).resolve().parents[2] / "whisper"   # o que vem no .msi e no .pkg
LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / "com.enz0rd.notchly.plist"
# Os mesmos arquivos e somas do build.sh
OWW_URL = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
OWW_SHA256 = {
    "melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    "silero_vad.onnx": "a35ebf52fd3ce5f1469b2a36158dba761bc47b973ea3382b3186ca15b1f5af28",
    "hey_jarvis_v0.1.onnx": "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Notchly"


def check(path, expected):
    """Apaga o arquivo e falha se a soma não bater."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != expected:
        Path(path).unlink()
        raise RuntimeError(f"Arquivo corrompido ou alterado: {Path(path).name}. Tente de novo.")


def ensure_whisper(download, extract_zip, progress=None, target=None):
    target = Path(target or WHISPER_DIR)
    if (target / "whisper-cli.exe").exists():
        return
    archive = target.with_name("whisper-bin.zip")
    download(WHISPER_URL, archive, progress)
    check(archive, WHISPER_SHA256)
    unpacked = target.with_name("whisper-unpack")
    shutil.rmtree(unpacked, ignore_errors=True)
    extract_zip(archive, unpacked)
    found = next(unpacked.rglob("whisper-cli.exe"), None)
    if found is None:
        raise RuntimeError("O pacote do whisper.cpp não tem o whisper-cli.exe.")
    # O programa e as DLLs ficam juntos, numa pasta só
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(found.parent, target)
    shutil.rmtree(unpacked, ignore_errors=True)
    archive.unlink(missing_ok=True)


def ensure_wake_models(download, folder=None):
    if folder is None:
        import openwakeword
        folder = Path(openwakeword.__file__).parent / "resources" / "models"
    for name, expected in OWW_SHA256.items():
        path = download(f"{OWW_URL}/{name}", Path(folder) / name)
        check(path, expected)


def ensure_runtime(download, extract_zip, progress=None):
    if system.WINDOWS:
        if not (BUNDLED_WHISPER / "whisper-cli.exe").exists():
            ensure_whisper(download, extract_zip, progress)
    elif not (BUNDLED_WHISPER / "whisper-cli").exists():
        raise RuntimeError("Falta o whisper-cli: instale o Notchly pelo pacote .pkg.")
    ensure_wake_models(download)


def autostart_enabled():
    if system.MAC:
        return LAUNCH_AGENT.exists()
    if not system.WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
        return True
    except OSError:
        return False


def set_autostart(enabled):
    if system.MAC:
        if not enabled:
            LAUNCH_AGENT.unlink(missing_ok=True)
            return
        LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
        LAUNCH_AGENT.write_bytes(plistlib.dumps({
            "Label": LAUNCH_AGENT.stem, "ProgramArguments": launcher.run_command(), "RunAtLoad": True}))
        return
    if not system.WINDOWS:
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            command = f'"{launcher.python(windowless=True)}" -s "{launcher.RUN_PY}" run'
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
