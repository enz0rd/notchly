"""Caminhos (XDG no Linux) e configuração do usuário (só biblioteca padrão)."""

import json
import os
from pathlib import Path

from . import system
from .catalog import APP_ID, LANGUAGES, SUPERTONIC_DIR


CONFIG_DIR, DATA_DIR, STATE_DIR = (base / APP_ID for base in system.base_dirs())

CONFIG_FILE = CONFIG_DIR / "config.json"
MODELS_DIR = DATA_DIR / "models"
LOG_FILE = STATE_DIR / "notchly.log"

DEFAULTS = {
    "name": "Jarvis",
    "language": "pt-BR",
    "wake_phrase": "hey jarvis",
    "wake_engine": "openwakeword",       # ou "vosk"
    "voice": "supertonic-F1",
    "voice_volume": 100,                 # % do volume da voz (0–150; acima de 100 amplifica)
    "microphone": "",                    # node.name do PipeWire; vazio = padrão
    "whisper_model": "small",
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen3.5:4b",
    "ollama_keep_alive": "2m",           # tempo parado até o Ollama tirar o modelo da memória/VRAM
    "auto_mode": False,                  # executa comandos seguros (leitura/escrita na home) sem confirmar
    "allow_commands": True,
    "computer_control": True,            # área de trabalho própria da IA (Xephyr)
    "auto_update": True,                 # baixa e instala versões novas do GitHub
    "listen_any_language": True,         # entende fala nos 6 idiomas (+~1 s por pedido na CPU)
    "ai_provider": "ollama",             # ou "claude_code" (experimental: Claude Code do usuário)
    "claude_code_model": "sonnet",       # apelido de modelo aceito pelo Claude Code
    "claude_code_executable": "",        # vazio = procura o `claude` instalado
    "claude_code_fallback": True,        # se o Claude Code falhar, responde com o Ollama
    "searxng_url": "",                   # pesquisa: instância SearXNG com format=json (opcional)
    "brave_api_key": "",                 # pesquisa: chave da API do Brave Search (opcional)
    "notch": True,
    "notch_monitor": "",
    "ui": "gtk",                         # interface: "gtk" ou "qt" (experimental)
    "silence_seconds": 1.2,
    "monitor_alerts": True,              # avisa memória alta, disco cheio e temperatura alta
    "alert_memory": 90,                  # % de memória
    "alert_disk": 95,                    # % de disco
    "alert_temp": 95,                    # °C (CPU e GPU); processadores sob carga passam de 90 sem problema
    "calendar_file": "",                 # .ics da agenda; vazio = agenda própria do Notchly
    "notes_folder": "",                  # pasta das notas; vazio = Documentos/Notchly
}


def load():
    config = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            config.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    if config.get("voice") == "qwen3-voice-design":
        language = LANGUAGES.get(config.get("language"), LANGUAGES["pt-BR"])
        config["voice"] = language["voices"][0]["id"]
        try:
            save(config)
        except OSError:
            pass
    return config


def save(config):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.chmod(0o600)   # pode ter a chave da API de pesquisa
    tmp.replace(CONFIG_FILE)


def is_configured():
    return CONFIG_FILE.exists()


def voice_paths(voice_id):
    base = MODELS_DIR / "voices" / voice_id
    return base.with_suffix(".onnx"), Path(str(base) + ".onnx.json")


def supertonic_dir():
    return MODELS_DIR / SUPERTONIC_DIR


def voice_files(voice):
    """[(url, destino)] de tudo o que a voz precisa baixar."""
    return [(url, MODELS_DIR / rel) for url, rel in voice["files"]]


def voice_ready(voice):
    return all(dest.is_file() for _, dest in voice_files(voice))


def vosk_path(model_name):
    return MODELS_DIR / "vosk" / model_name


def whisper_path(file_name):
    return MODELS_DIR / "whisper" / file_name


def clean_env():
    """Ambiente para programas abertos pelo assistente, sem rastros da AppImage."""
    env = dict(os.environ)
    for key in list(env):
        if key in ("APPDIR", "APPIMAGE", "ARGV0", "OWD", "LD_PRELOAD", "LD_LIBRARY_PATH") \
                or key.startswith("PYTHON") or key.startswith("APPIMAGE_"):
            env.pop(key)
    if system.MAC:      # o PATH do launchd não tem o Homebrew nem o node
        extra = ["/usr/local/bin", "/opt/homebrew/bin", str(Path.home() / ".local/bin")]
        env["PATH"] = ":".join([env.get("PATH") or "/usr/bin:/bin:/usr/sbin:/sbin", *extra])
    return env
