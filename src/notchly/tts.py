"""
Síntese de voz: Supertonic 3 (natural, multilíngue) ou Piper (legado).

Só roda no Python embutido (precisa de numpy e onnxruntime). A fala é gerada
frase a frase em segundo plano, para começar a tocar enquanto o resto ainda
está sendo sintetizado.
"""

import ctypes
import difflib
import gc
import io
import queue
import re
import threading
import time
import wave

import numpy as np

from . import config, textlang, textnorm
from .catalog import LANGUAGES, find_voice

SENTENCE_GAP = 0.12        # pausa entre frases (s)
MIN_SENTENCE_CHARS = 28    # frases muito curtas são juntadas à seguinte
MAX_SENTENCE_CHARS = 260
FIRST_PIECE_CHARS = 30    # primeiro trecho pode terminar numa vírgula depois disso
REPEAT_SIMILARITY = 0.8   # frases parecidas assim com uma já dita não são repetidas


MONTHS = ("jan feb fév fev mär mar apr avr abr mai may mag maj jun jui giu jul lug aug ago aoû sep set okt oct "
          "ott out nov dez dec déc dic").split()
ORDINAL_END = re.compile(r"\b\d{1,2}\.\s+$")


def _date_dot(before, after):
    """'am 7.' + 'Dezember' não é fim de frase (datas em alemão)."""
    return bool(ORDINAL_END.search(before)) and after[:3].lower() in MONTHS


def _key(sentence):
    return re.sub(r"[^\w ]+", "", sentence.lower()).strip()


def is_repeat(sentence, said):
    key = _key(sentence)
    return any(difflib.SequenceMatcher(None, key, old).ratio() >= REPEAT_SIMILARITY for old in said)


class SupertonicVoice:
    multilingual = True   # o mesmo modelo fala os seis idiomas: só muda o sotaque

    def __init__(self, voice, lang):
        from supertonic import TTS

        model_dir = config.supertonic_dir()
        self.tts = TTS(model="supertonic-3", model_dir=model_dir, auto_download=False)
        self.style = self.tts.get_voice_style(voice["style"])
        self.lang = lang
        self.sample_rate = self.tts.sample_rate
        self.processor = self.tts.model.text_processor

    def synthesize(self, text, lang=None):
        lang = lang or self.lang
        # O Supertonic não expande números e símbolos sozinho (a Piper usava o espeak)
        text = textnorm.normalize(text, lang)
        # Caracteres fora do vocabulário do modelo (emojis etc.) fariam a síntese falhar
        ok, unsupported = self.processor.validate_text(text)
        if not ok:
            print(f"Voz: ignorando caracteres não suportados {unsupported}", flush=True)
            text = "".join(ch for ch in text if ch not in set(unsupported)).strip()
            if not text:
                return np.zeros(0, dtype=np.float32)
        wav, _ = self.tts.synthesize(text, voice_style=self.style, lang=lang)
        return np.asarray(wav, dtype=np.float32).reshape(-1)


class PiperVoice:
    multilingual = False  # cada voz Piper fala um idioma só

    def __init__(self, voice):
        from piper_tts import PiperVoice as Piper

        onnx, onnx_json = config.voice_paths(voice["id"])
        self.voice = Piper.load(str(onnx), config_path=str(onnx_json), use_cuda=False)
        self.sample_rate = self.voice.config.sample_rate

    def synthesize(self, text, lang=None):
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as w:
            self.voice.synthesize_wav(text, w)
        buffer.seek(0)
        with wave.open(buffer) as w:
            self.sample_rate = w.getframerate()
            samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
            if w.getnchannels() > 1:
                samples = samples.reshape(-1, w.getnchannels()).mean(axis=1)
        return samples.astype(np.float32) / 32768.0


def _build(voice, lang_code):
    if voice["engine"] == "supertonic":
        return SupertonicVoice(voice, lang_code)
    return PiperVoice(voice)


def release_memory():
    """Devolve ao sistema a memória que o glibc segura depois de liberar os modelos."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


class LazyVoice:
    """A voz só fica na memória enquanto é usada (o Supertonic ocupa ~400 MB).

    Carrega na primeira fala (ou antes, com prefetch() ao ouvir a palavra de ativação)
    e é descarregada por release_if_idle() depois de um tempo sem falar."""

    def __init__(self, voice, lang_code):
        self.spec = voice
        self.id = voice["id"]
        self.lang_code = lang_code
        self.multilingual = voice["engine"] == "supertonic"
        if self.multilingual:
            self.lang = lang_code   # tts.stream usa para escolher o sotaque
        self._voice = None
        self._busy = 0
        self._lock = threading.Lock()
        self.last_used = time.monotonic()

    @property
    def loaded(self):
        return self._voice is not None

    def _get(self):
        with self._lock:
            if self._voice is None:
                self._voice = _build(self.spec, self.lang_code)
            self.last_used = time.monotonic()
            return self._voice

    def prefetch(self):
        """Carrega em segundo plano enquanto o usuário ainda fala."""
        if self._voice is not None:
            self.last_used = time.monotonic()
            return

        def run():
            try:
                self._get()
            except Exception as error:
                print(f"Voz: não foi possível carregar {self.id}: {error}", flush=True)
        threading.Thread(target=run, daemon=True).start()

    @property
    def sample_rate(self):
        return self._get().sample_rate

    def synthesize(self, text, lang=None):
        voice = self._get()
        with self._lock:
            self._busy += 1
        try:
            return voice.synthesize(text, lang) if self.multilingual else voice.synthesize(text)
        finally:
            with self._lock:
                self._busy -= 1
                self.last_used = time.monotonic()

    def release_if_idle(self, seconds):
        """Descarrega a voz se ela não fala há `seconds`. Devolve True se descarregou."""
        if self._voice is None or time.monotonic() - self.last_used < seconds:
            return False
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._voice is None or self._busy or time.monotonic() - self.last_used < seconds:
                return False
            self._voice = None
        finally:
            self._lock.release()
        release_memory()
        return True


def load(voice_id, language):
    """Escolhe a voz (ou outra já baixada do idioma, se faltar arquivo). O modelo
    só é carregado na hora de falar: veja LazyVoice."""
    lang = LANGUAGES.get(language, LANGUAGES["pt-BR"])
    wanted = find_voice(voice_id)
    candidates = ([wanted] if wanted else []) + [v for v in lang["voices"] if v is not wanted]
    for voice in candidates:
        if config.voice_ready(voice):
            return LazyVoice(voice, lang["whisper"])
    raise FileNotFoundError(f"Voz não encontrada: {voice_id}. Rode a configuração (--setup).")


def split_sentences(text):
    """Quebra o texto em frases de tamanho bom para falar em sequência."""
    parts = []
    for part in re.split(r"(?<=[.!?…;])\s+", text):
        if part.strip() and parts and _date_dot(parts[-1] + " ", part):
            parts[-1] = f"{parts[-1]} {part.strip()}"
        elif part.strip():
            parts.append(part.strip())
    pieces = []
    for part in parts:
        while len(part) > MAX_SENTENCE_CHARS:
            cut = part.rfind(",", 0, MAX_SENTENCE_CHARS)
            if cut < MIN_SENTENCE_CHARS:
                cut = part.rfind(" ", 0, MAX_SENTENCE_CHARS)
            if cut < MIN_SENTENCE_CHARS:
                cut = MAX_SENTENCE_CHARS
            pieces.append(part[:cut + 1].strip())
            part = part[cut + 1:].strip()
        if part:
            pieces.append(part)
    merged = []
    for piece in pieces:
        if merged and len(merged[-1]) < MIN_SENTENCE_CHARS:
            merged[-1] = f"{merged[-1]} {piece}"
        else:
            merged.append(piece)
    return merged


def clean_for_speech(text):
    """Tira markdown, links e código, que não fazem sentido falados."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#`>|]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


class SentenceFeed:
    """Recebe o texto em pedaços (streaming do modelo) e libera frases completas."""

    BOUNDARY = re.compile(r"[.!?…;:]\s|\n")
    FIRST_BOUNDARY = re.compile(r",\s")

    def __init__(self, said=None):
        # said: frases já faladas neste pedido (compartilhado entre as rodadas)
        self.said = said if said is not None else []
        self.queue = queue.Queue()
        self.buffer = ""
        self.text = ""
        self.ready = 0
        self.in_code = False
        self.closed = False

    def add(self, delta):
        if self.closed or not delta:
            return
        self.text += delta
        self.buffer += delta
        while True:
            # Só corta depois de algumas palavras, para a primeira frase não ficar curta demais
            match = next((m for m in self.BOUNDARY.finditer(self.buffer)
                          if m.end() >= MIN_SENTENCE_CHARS
                          and not _date_dot(self.buffer[:m.end()], self.buffer[m.end():])), None)
            if match is not None and match.end() == len(self.buffer) and ORDINAL_END.search(self.buffer):
                return   # "am 7. " no fim do que chegou: espera a próxima palavra
            if match is None and not self.ready:
                # Primeiro trecho: corta também na vírgula para a voz começar mais cedo
                match = next((m for m in self.FIRST_BOUNDARY.finditer(self.buffer)
                              if m.end() >= FIRST_PIECE_CHARS), None)
            if match is None and len(self.buffer) > MAX_SENTENCE_CHARS:
                cut = self.buffer.rfind(",", MIN_SENTENCE_CHARS, MAX_SENTENCE_CHARS)
                if cut < 0:
                    cut = self.buffer.rfind(" ", MIN_SENTENCE_CHARS, MAX_SENTENCE_CHARS)
                if cut < 0:
                    return
                end = cut + 1
            elif match is None:
                return
            else:
                end = match.end()
            self._emit(self.buffer[:end])
            self.buffer = self.buffer[end:]

    def _emit(self, piece):
        # Blocos de código não são falados (o modelo às vezes os escreve mesmo assim)
        parts = piece.split("```")
        spoken = []
        for i, part in enumerate(parts):
            if not self.in_code:
                spoken.append(part)
            if i < len(parts) - 1:
                self.in_code = not self.in_code
        piece = clean_for_speech(" ".join(spoken))
        if not re.search(r"\w", piece):
            return
        if is_repeat(piece, self.said):
            print(f"Voz: frase repetida ignorada: {piece}", flush=True)
            return
        self.said.append(_key(piece))
        self.ready += 1
        self.queue.put(piece)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.buffer.strip():
            self._emit(self.buffer)
        self.buffer = ""
        self.queue.put(None)

    def sentences(self, stop):
        while not stop.is_set():
            try:
                item = self.queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                return
            yield item


def stream(voice, source, stop, on_error=None, language=None):
    """Gera o áudio frase a frase. A próxima frase é sintetizada enquanto a atual toca.

    source é um texto pronto ou um iterável de frases que ainda estão chegando.
    """
    sentences = split_sentences(source) if isinstance(source, str) else source
    ready = queue.Queue(maxsize=2)
    done = object()

    def put(item):
        while not stop.is_set():
            try:
                ready.put(item, timeout=0.1)
                return True
            except queue.Full:
                continue
        return False

    def produce():
        # Cada frase sai no sotaque do idioma em que foi escrita ("fala em alemão")
        current = language or getattr(voice, "lang", None)
        try:
            for sentence in sentences:
                if stop.is_set():
                    return
                try:
                    if getattr(voice, "multilingual", False) and current:
                        detected = textlang.detect(sentence, current)
                        if detected != current:
                            print(f"Voz: trocando o sotaque para {detected}", flush=True)
                        current = detected
                        samples = voice.synthesize(sentence, current)
                    else:
                        samples = voice.synthesize(sentence)
                except Exception as error:
                    if on_error:
                        on_error(error)
                    continue
                if samples.size and not put(samples):
                    return
        finally:
            put(done)

    threading.Thread(target=produce, daemon=True).start()
    gap = np.zeros(int(voice.sample_rate * SENTENCE_GAP), dtype=np.float32)
    first = True
    while not stop.is_set():
        try:
            item = ready.get(timeout=0.1)
        except queue.Empty:
            continue
        if item is done:
            return
        if not first:
            yield gap
        first = False
        yield item
