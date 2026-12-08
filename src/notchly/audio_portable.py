"""
Microfone e alto-falante pelo PortAudio (sounddevice), para Windows e macOS.
O Linux não usa este módulo (ver audio.py).
"""

import time

import numpy as np

from . import system

OPEN_ATTEMPTS = 3
RETRY_PAUSE = 1.0


def _sounddevice():
    try:
        import sounddevice
    except (ImportError, OSError) as error:     # OSError: biblioteca PortAudio ausente
        raise RuntimeError(f"Áudio indisponível: instale o sounddevice ({error}).") from error
    return sounddevice


def list_microphones():
    """[(nome, descrição)]; o nome é o que vai em "microphone" na configuração."""
    try:
        sd = _sounddevice()
        # Só a API padrão: o Windows repete cada aparelho em MME, DirectSound, WASAPI…
        api = sd.default.hostapi
        devices = sd.query_devices()
    except Exception:
        return []
    mics = {}
    for device in devices:
        if device["max_input_channels"] > 0 and device["hostapi"] == api:
            mics[device["name"]] = device["name"]
    return list(mics.items())


def _find_input(sd, name):
    """Índice do microfone escolhido, ou None (padrão do sistema)."""
    if name:
        api = sd.default.hostapi
        for index, device in enumerate(sd.query_devices()):
            if device["max_input_channels"] > 0 and device["hostapi"] == api and device["name"] == name:
                return index
    return None


class Resampler:
    """Converte a taxa em blocos, sem emendas: o filtro e a posição continuam de um para o outro."""

    def __init__(self, source, target):
        self.step = source / target
        # Corta o que não cabe na taxa nova, para não virar chiado
        cutoff = min(1.0, target / source) * 0.95
        taps = np.sinc(cutoff * np.arange(-50, 51)) * np.hamming(101)
        self.taps = taps / taps.sum()
        self.state = np.zeros(len(self.taps) - 1)
        self.pending = np.zeros(0)
        self.position = 0.0

    def feed(self, samples):
        joined = np.concatenate([self.state, samples.astype(np.float64)])
        filtered = np.convolve(joined, self.taps, mode="valid")
        self.state = joined[len(joined) - len(self.state):]
        data = np.concatenate([self.pending, filtered])
        count = max(0, int(np.ceil((len(data) - 1 - self.position) / self.step)))
        points = self.position + np.arange(count) * self.step
        result = np.interp(points, np.arange(len(data)), data)
        following = self.position + count * self.step
        keep = min(int(following), len(data))
        self.pending = data[keep:]
        self.position = following - keep
        return np.clip(np.rint(result), -32768, 32767).astype(np.int16)


class Capture:
    """Entrada aberta; terminate/wait/kill imitam o processo que o Linux usa."""

    def __init__(self, stream):
        self.stream = stream

    def terminate(self):
        self.stream.abort()
        self.stream.close()

    kill = terminate

    def wait(self, timeout=None):
        return 0


def capture(target, rate, frame, put):
    """Abre o microfone e entrega a `put` quadros int16 mono de `frame` amostras a `rate` Hz."""
    sd = _sounddevice()
    device = _find_input(sd, target)
    resampler = None
    buffer = np.zeros(0, dtype=np.int16)

    def callback(data, _frames, _time, _status):
        nonlocal buffer
        samples = data[:, 0].copy()
        if resampler is not None:
            samples = resampler.feed(samples)
        buffer = np.concatenate([buffer, samples])
        while len(buffer) >= frame:
            put(buffer[:frame].copy())
            buffer = buffer[frame:]

    def open_at(native):
        return sd.InputStream(device=device, samplerate=native, channels=1, dtype="int16",
                              callback=callback,
                              # aparelho desconectado: avisa quem está lendo
                              finished_callback=lambda: put(None))

    def convert_from_native():
        nonlocal resampler
        native = int(sd.query_devices(device, "input")["default_samplerate"])
        resampler = Resampler(native, rate) if native != rate else None
        return open_at(native)

    def open_stream():
        if system.MAC:      # no CoreAudio, pedir outra taxa que a do aparelho é fonte de falhas
            return convert_from_native()
        try:
            return open_at(rate)
        except sd.PortAudioError:       # o aparelho não aceita 16 kHz: converte aqui
            return convert_from_native()

    for attempt in range(1, OPEN_ATTEMPTS + 1):
        try:
            stream = open_stream()
            stream.start()
            return Capture(stream)
        except sd.PortAudioError as error:      # o CoreAudio às vezes falha só na primeira vez
            if attempt == OPEN_ATTEMPTS:
                raise RuntimeError(f"Nenhum microfone disponível ({error}).") from error
            time.sleep(RETRY_PAUSE)


class Player:
    """Saída float32 mono com a mesma interface do processo pw-play usado em audio.play_stream."""

    def __init__(self, rate):
        sd = _sounddevice()
        try:
            self.stream = sd.RawOutputStream(samplerate=rate, channels=1, dtype="float32")
            self.stream.start()
        except sd.PortAudioError as error:
            raise RuntimeError(f"Nenhum alto-falante disponível ({error}).") from error
        self.stdin = self
        self.closed = False

    def write(self, data):
        if not self.closed:
            self.stream.write(data)

    def flush(self):
        pass

    def close(self):
        """Toca o que falta e fecha."""
        if not self.closed:
            self.closed = True
            self.stream.stop()
            self.stream.close()

    def terminate(self):
        """Corta na hora."""
        if not self.closed:
            self.closed = True
            self.stream.abort()
            self.stream.close()

    kill = terminate

    def wait(self, timeout=None):
        return 0
