"""
Iniciar, parar e manter o assistente de pé no Windows e no macOS (no Linux isso é o AppRun).
"""

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import config, system

RUN_PY = Path(__file__).resolve().parents[1] / "run.py"
STOP_FILE = config.STATE_DIR / "stop"      # no Windows não há como mandar SIGTERM de fora
NORMAL_EXITS = (0, 2, 3, 130, 143)         # saiu, sem config, já rodando, Ctrl+C, SIGTERM
NO_WINDOW = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)} if system.WINDOWS else {}


def python(windowless=False):
    """python.exe, ou pythonw.exe para não abrir uma janela de terminal."""
    current = Path(sys.executable)
    if not system.WINDOWS:
        return str(current)
    wanted = current.with_name("pythonw.exe" if windowless else "python.exe")
    return str(wanted if wanted.exists() else current)


def _held(name):
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    handle = system.lock_instance(config.STATE_DIR / name)
    if handle is None:
        return True
    handle.close()
    return False


def running():
    return _held("engine.lock") or _held("launcher.lock")


def run_command():
    """O comando que deixa o assistente rodando em segundo plano."""
    bundle = system.app_bundle() if system.MAC else None
    if bundle:
        # Pelo próprio app: é a ele que o macOS dá a permissão do microfone
        return ["/usr/bin/open", "-n", "-g", "-a", str(bundle), "--args", "run"]
    return [python(windowless=True), "-s", str(RUN_PY), "run"]


def start():
    subprocess.Popen(run_command(), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.new_group())


def stop(timeout=20):
    """Pede para o assistente sair e espera; se não sair, encerra à força. True se parou."""
    if not running():
        return True
    STOP_FILE.touch()
    deadline = time.monotonic() + timeout
    while running() and time.monotonic() < deadline:
        time.sleep(0.2)
    if running() and system.WINDOWS:
        try:
            pid = int((config.STATE_DIR / "engine.pid").read_text())
        except (OSError, ValueError):
            pid = None
        if pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, **NO_WINDOW)
            time.sleep(1)
    stopped = not running()
    if stopped:
        STOP_FILE.unlink(missing_ok=True)
    return stopped


def restart():
    stop()
    start()


def supervise(command=None, pause=5):
    """Roda o motor, grava o log e o reinicia se ele cair."""
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock = system.lock_instance(config.STATE_DIR / "launcher.lock")
    if lock is None:
        return 3
    STOP_FILE.unlink(missing_ok=True)
    log = config.LOG_FILE
    if log.exists() and log.stat().st_size > 5_000_000:
        log.replace(log.with_name(log.name + ".1"))
    command = command or [python(), "-s", str(RUN_PY), "engine"]
    crashes = 0
    code = 0
    with lock, open(log, "ab") as out:
        def note(text):
            out.write(f"=== {datetime.now():%F %T} {text} ===\n".encode())
            out.flush()

        while not STOP_FILE.exists():
            started = time.monotonic()
            note("iniciando")
            code = subprocess.call(command, stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.STDOUT, **NO_WINDOW)
            note(f"saiu (código {code})")
            if code in NORMAL_EXITS:
                break
            # Desiste se cair 5 vezes seguidas logo no início
            crashes = crashes + 1 if time.monotonic() - started < 30 else 0
            if crashes >= 5:
                note("o assistente parou de funcionar")
                break
            time.sleep(pause)
    return code
