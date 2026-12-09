"""
Tarefas do instalador que precisam das bibliotecas embutidas
(o instalador roda no Python do sistema, sem vosk/piper).
Saída sempre em JSON numa linha.
"""

import json
import sys

from . import config


def check_words(model_dir, phrase):
    from .wake import missing_words
    return {"missing": missing_words(model_dir, phrase)}


def preview_voice(voice_id, text, language=None, volume=100):
    import threading

    from . import audio, tts

    voice = tts.load(voice_id, language or "pt-BR")
    stop = threading.Event()
    audio.play_stream(tts.stream(voice, text, stop), voice.sample_rate,
                      volume=audio.voice_gain({"voice_volume": volume}))
    stop.set()
    return {"ok": True}


def main(args):
    if hasattr(sys.stdout, "reconfigure"):     # o instalador lê UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args[:1] == ["check-words"]:
            result = check_words(args[1], args[2])
        elif args[:1] == ["preview-voice"]:
            result = preview_voice(args[1], args[2], args[3] if len(args) > 3 else None,
                                   args[4] if len(args) > 4 else 100)
        else:
            result = {"error": f"unknown helper: {args}"}
    except Exception as error:
        result = {"error": str(error)}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if "error" not in result else 1
