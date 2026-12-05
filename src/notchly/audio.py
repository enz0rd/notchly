"""
Entrada e saída de áudio pelos utilitários do PipeWire (pw-record / pw-play),
com alternativa no PulseAudio (parec / paplay). Assim a AppImage não precisa
embutir PortAudio nem bibliotecas de áudio.
"""

import json
import queue
import shutil
import subprocess
import threading

import numpy as np

from .config import clean_env

RATE = 16000
FRAME = 1280  # 80 ms: o tamanho que o openWakeWord espera


def list_microphones():
    """[(node.name, descrição)] das fontes de áudio do PipeWire."""
    if not shutil.which("pw-dump"):
        return []
    try:
        out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5,
                             env=clean_env()).stdout
        nodes = json.loads(out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    mics = []
    for node in nodes:
        props = node.get("info", {}).get("props", {}) or {}
        if props.get("media.class") == "Audio/Source":
            mics.append((props.get("node.name", ""), props.get("node.description", "")))
    return mics


class Microphone:
    """Captura contínua em 16 kHz mono int16, entregue em quadros de 80 ms."""

    def __init__(self, target=""):
        self.target = target
        self.queue = queue.Queue(maxsize=200)
        self.proc = None
        self.thread = None

    def command(self):
        if shutil.which("pw-record"):
            cmd = ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16"]
            if self.target:
                cmd += ["--target", self.target]
            return cmd + ["-"]
        if shutil.which("parec"):
            cmd = ["parec", f"--rate={RATE}", "--channels=1", "--format=s16le", "--raw"]
            if self.target:
                cmd += [f"--device={self.target}"]
            return cmd
        raise RuntimeError("Nem pw-record nem parec encontrados (PipeWire/PulseAudio).")

    def start(self):
        self.proc = subprocess.Popen(
            self.command(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=clean_env(),
        )
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()

    def _reader(self):
        size = FRAME * 2
        stream = self.proc.stdout
        while True:
            data = stream.read(size)
            if not data or len(data) < size:
                break
            frame = np.frombuffer(data, dtype=np.int16).copy()
            try:
                self.queue.put_nowait(frame)
            except queue.Full:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    pass
        self.queue.put(None)  # sinaliza fim da captura

    def get(self, timeout=0.5):
        """Próximo quadro, ou None em timeout. Levanta erro se a captura morrer."""
        try:
            frame = self.queue.get(timeout=timeout)
        except queue.Empty:
            return None
        if frame is None:
            raise RuntimeError("A captura do microfone terminou inesperadamente.")
        return frame

    def clear(self):
        while True:
            try:
                if self.queue.get_nowait() is None:
                    self.queue.put(None)
                    return
            except queue.Empty:
                return

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None


def rms(frame):
    return float(np.sqrt(np.mean((frame.astype(np.float32) / 32768.0) ** 2)))


def play(audio, rate):
    """Toca áudio float32 mono e só retorna quando terminar."""
    audio = np.clip(np.asarray(audio, dtype=np.float32), -1.0, 1.0)
    if shutil.which("pw-play"):
        cmd = ["pw-play", "--raw", "--rate", str(rate), "--channels", "1", "--format", "f32", "-"]
    elif shutil.which("paplay"):
        cmd = ["paplay", "--raw", f"--rate={rate}", "--channels=1", "--format=float32le"]
    else:
        raise RuntimeError("Nem pw-play nem paplay encontrados.")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=clean_env())
    try:
        proc.stdin.write(audio.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()


def beep(frequency=880.0, duration=0.13, volume=0.18):
    t = np.arange(int(RATE * duration)) / RATE
    tone = volume * np.sin(2 * np.pi * frequency * t)
    fade = int(RATE * 0.015)
    tone[:fade] *= np.linspace(0, 1, fade)
    tone[-fade:] *= np.linspace(1, 0, fade)
    play(tone.astype(np.float32), RATE)
