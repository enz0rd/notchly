"""
Detectores da frase de ativação.

- OpenWakeWordDetector: modelo dedicado (ex.: "hey jarvis"), mais preciso.
- VoskDetector: qualquer frase, via reconhecimento com gramática restrita
  (a frase ou "[unk]"), usando um modelo Vosk pequeno do idioma.
"""

import json
import re
import unicodedata
from pathlib import Path


def normalize_phrase(text):
    text = unicodedata.normalize("NFC", text.lower())
    return re.sub(r"[^\w' ]+", " ", text).split()


class OpenWakeWordDetector:

    def __init__(self, model_file, threshold=0.5, confirm_frames=2):
        import openwakeword
        from openwakeword.model import Model

        path = Path(openwakeword.__file__).parent / "resources" / "models" / model_file
        self.key = path.stem
        self.model = Model(wakeword_models=[str(path)], inference_framework="onnx")
        self.threshold = threshold
        self.confirm_frames = confirm_frames
        self.hits = 0

    def feed(self, frame):
        score = float(self.model.predict(frame)[self.key])
        self.hits = self.hits + 1 if score >= self.threshold else 0
        if self.hits >= self.confirm_frames:
            self.hits = 0
            return True
        return False

    def reset(self):
        self.hits = 0
        self.model.reset()


class VoskDetector:

    def __init__(self, model_dir, phrase):
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        self.model = Model(str(model_dir))
        self.words = normalize_phrase(phrase)
        missing = [w for w in self.words if self.model.vosk_model_find_word(w) < 0]
        if missing:
            raise ValueError(f"Palavras fora do vocabulário do Vosk: {', '.join(missing)}")
        self.phrase = " ".join(self.words)
        self.recognizer = KaldiRecognizer(
            self.model, 16000, json.dumps([self.phrase, "[unk]"])
        )

    def _matches(self, text):
        return f" {self.phrase} " in f" {text} "

    def feed(self, frame):
        if self.recognizer.AcceptWaveform(frame.tobytes()):
            text = json.loads(self.recognizer.Result()).get("text", "")
        else:
            text = json.loads(self.recognizer.PartialResult()).get("partial", "")
        if self._matches(text):
            self.recognizer.Reset()
            return True
        return False

    def reset(self):
        self.recognizer.Reset()


def missing_words(model_dir, phrase):
    """Usado pelo instalador: palavras da frase que o modelo não conhece."""
    from vosk import Model, SetLogLevel

    SetLogLevel(-1)
    model = Model(str(model_dir))
    return [w for w in normalize_phrase(phrase) if model.vosk_model_find_word(w) < 0]
