"""
Tarefas do instalador que precisam das bibliotecas embutidas
(o instalador roda no Python do sistema, sem vosk/piper).
Saída sempre em JSON numa linha.
"""

import io
import json
import sys
import wave

from . import config


def check_words(model_dir, phrase):
    from .wake import missing_words
    return {"missing": missing_words(model_dir, phrase)}


def preview_voice(voice_id, text, language=None):
    from . import audio

    import numpy as np
    from piper_tts import PiperVoice

    onnx, onnx_json = config.voice_paths(voice_id)
    voice = PiperVoice.load(str(onnx), config_path=str(onnx_json), use_cuda=False)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        voice.synthesize_wav(text, w)
    buffer.seek(0)
    with wave.open(buffer) as w:
        rate = w.getframerate()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    audio.play(samples.astype(np.float32) / 32768.0, rate)
    return {"ok": True}


def main(args):
    try:
        if args[:1] == ["check-words"]:
            result = check_words(args[1], args[2])
        elif args[:1] == ["preview-voice"]:
            result = preview_voice(args[1], args[2], args[3] if len(args) > 3 else None)
        else:
            result = {"error": f"unknown helper: {args}"}
    except Exception as error:
        result = {"error": str(error)}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if "error" not in result else 1
