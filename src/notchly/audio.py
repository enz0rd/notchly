"""
Entrada e saída de áudio pelos utilitários do PipeWire (pw-record / pw-play),
com alternativa no PulseAudio (parec / paplay). Assim a AppImage não precisa
embutir PortAudio nem bibliotecas de áudio.

Fora do Linux o áudio passa pelo PortAudio (ver audio_portable.py).
"""

import functools
import json
import queue
import shutil
import subprocess
import threading
import time

import numpy as np

from . import system
from .config import clean_env

RATE = 16000
FRAME = 1280  # 80 ms: o tamanho que o openWakeWord espera
STALL_SECONDS = 4      # PortAudio: sem nenhum quadro por tanto tempo, reabre o microfone
SILENCE_SECONDS = 20   # só zeros por tanto tempo: sem permissão ou no mudo


def list_microphones():
    """[(node.name, descrição)] das fontes de áudio do PipeWire."""
    if not system.LINUX:
        from . import audio_portable
        return audio_portable.list_microphones()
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
        self.last_frame = self.last_sound = 0.0
        self.reopened = self.warned = False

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
        if not system.LINUX:
            from . import audio_portable
            self.last_frame = self.last_sound = time.monotonic()
            self.proc = audio_portable.capture(self.target, RATE, FRAME, self._put)
            return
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
            self._put(np.frombuffer(data, dtype=np.int16).copy())
        self.queue.put(None)  # sinaliza fim da captura

    def _put(self, frame):
        """Guarda o quadro; com a fila cheia, abre espaço. None = captura acabou."""
        if frame is not None:
            self.last_frame = time.monotonic()
            self.reopened = False
            if frame.any():
                self.last_sound, self.warned = self.last_frame, False
        try:
            self.queue.put_nowait(frame)
        except queue.Full:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                pass
            if frame is None:
                self.queue.put(None)

    def get(self, timeout=0.5):
        """Próximo quadro, ou None em timeout. Levanta erro se a captura morrer."""
        if not system.LINUX and self.proc:
            self._watch()
        try:
            frame = self.queue.get(timeout=timeout)
        except queue.Empty:
            return None
        if frame is None:
            raise RuntimeError("A captura do microfone terminou inesperadamente.")
        return frame

    def _watch(self):
        """PortAudio pode parar de entregar áudio sem avisar (visto com microfone USB numa VM):
        sem isto, quem espera o fim da fala fica esperando para sempre."""
        now = time.monotonic()
        if now - self.last_frame > STALL_SECONDS:
            if self.reopened:
                raise RuntimeError("O microfone parou de enviar áudio.")
            print("[microfone] sem áudio; reabrindo.", flush=True)
            self.stop()
            self.queue = queue.Queue(maxsize=200)    # a antiga recebeu o aviso de fim
            self.start()
            self.reopened = True
        elif now - self.last_sound > SILENCE_SECONDS and not self.warned:
            self.warned = True
            print("[microfone] só chega silêncio absoluto: confira a permissão do microfone nos ajustes "
                  "do sistema e se o aparelho não está no mudo.", flush=True)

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


PLAY_LEAD = 0.15  # quanto o áudio enviado pode ficar à frente do que já tocou (s)


def play(audio, rate, stop_event=None, on_chunk=None, volume=1.0):
    """Toca áudio float32 mono em blocos e permite interromper a reprodução."""
    return play_stream([audio], rate, stop_event=stop_event, on_chunk=on_chunk, volume=volume)


def voice_gain(cfg):
    """voice_volume (0–150 %) da configuração como fator de ganho."""
    try:
        return min(max(float(cfg.get("voice_volume", 100)), 0.0), 150.0) / 100
    except (TypeError, ValueError):
        return 1.0


@functools.lru_cache(maxsize=None)
def pw_play_help():
    """O --help do pw-play: as opções mudam entre versões do PipeWire ("" se não deu para ler)."""
    try:
        result = subprocess.run(["pw-play", "--help"], capture_output=True, text=True,
                                timeout=5, env=clean_env())
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout + result.stderr


def pw_play_command(rate):
    """pw-play só com as opções que esta versão conhece: uma opção desconhecida faz ele sair
    sem tocar nada. O --raw só existe a partir do PipeWire 1.2 (o 1.0, do Ubuntu 24.04, já lê
    o stdin como áudio cru quando recebe --rate/--channels/--format)."""
    help_text = pw_play_help()

    def known(option):
        return not help_text or option in help_text     # sem o --help: supõe versão nova

    cmd = ["pw-play"]
    if known("--raw"):
        cmd.append("--raw")
    # Papel e nome próprios: o WirePlumber guarda o volume por media.role, e o padrão
    # do pw-play ("Music") herdaria o volume salvo de qualquer outro stream de música
    if known("--media-role"):
        cmd += ["--media-role", "Assistant"]
    if known("--properties"):
        cmd += ["-P", '{ application.name = "Notchly" application.icon-name = "notchly" }']
    return cmd + ["--rate", str(rate), "--channels", "1", "--format", "f32", "-"]


def play_stream(chunks, rate, stop_event=None, on_chunk=None, volume=1.0):
    """Toca uma sequência de trechos float32 mono num único processo de saída.

    Os trechos podem ir chegando (um gerador): a reprodução começa no primeiro
    e não há estalos entre eles. O envio é cadenciado em tempo real para que
    on_chunk (nível do notch) e a interrupção acompanhem o que está tocando.
    """
    if not system.LINUX:
        cmd = None      # PortAudio, sem processo de saída
    elif shutil.which("pw-play"):
        cmd = pw_play_command(rate)
    elif shutil.which("paplay"):
        cmd = ["paplay", "--raw", f"--rate={rate}", "--channels=1", "--format=float32le"]
    else:
        raise RuntimeError("Nem pw-play nem paplay encontrados.")
    proc = None
    block = max(1, int(rate * 0.08))
    sent = 0.0          # segundos de áudio enviados
    start = None        # instante em que o primeiro bloco foi enviado

    def stopped():
        return stop_event is not None and stop_event.is_set()

    try:
        for audio in chunks:
            if stopped():
                break
            audio = np.clip(np.asarray(audio, dtype=np.float32).reshape(-1) * volume, -1.0, 1.0)
            if proc is None and cmd is None:
                from . import audio_portable
                proc = audio_portable.Player(rate)
            elif proc is None:
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        env=clean_env())
            for offset in range(0, len(audio), block):
                if stopped():
                    break
                now = time.monotonic()
                if start is None or now - start > sent + PLAY_LEAD:
                    start = now - sent  # início ou a síntese atrasou: realinha o relógio
                wait = start + sent - PLAY_LEAD - now
                if wait > 0:
                    time.sleep(wait)
                chunk = audio[offset:offset + block]
                proc.stdin.write(chunk.tobytes())
                proc.stdin.flush()
                sent += len(chunk) / rate
                if on_chunk is not None:
                    on_chunk(float(np.sqrt(np.mean(chunk * chunk))))
    except BrokenPipeError:
        pass
    finally:
        if proc is not None:
            if stopped():
                proc.terminate()
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            try:
                proc.wait(timeout=PLAY_LEAD + 2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    return not stopped()


def beep(duration=0.38, volume=0.075):
    t = np.arange(int(RATE * duration), dtype=np.float32) / RATE
    chord = (
        0.50 * np.sin(2 * np.pi * 392.00 * t)
        + 0.32 * np.sin(2 * np.pi * 493.88 * t)
        + 0.18 * np.sin(2 * np.pi * 587.33 * t)
    )
    attack = np.clip(t / 0.06, 0.0, 1.0)
    release = np.clip((duration - t) / 0.12, 0.0, 1.0)
    envelope = attack * release * np.exp(-2.0 * t / duration)
    play((volume * chord * envelope).astype(np.float32), RATE)
