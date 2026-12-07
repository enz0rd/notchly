#!/usr/bin/python3
"""
Instalador interativo (GTK4) do assistente de voz.

Roda no Python do sistema. Tarefas que precisam das bibliotecas embutidas
(validar vocabulário do Vosk, ouvir a voz) são feitas pelo Python da AppImage
via `run.py helper`.
"""

import array
import json
import locale
import math
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from notchly import config  # noqa: E402
from notchly.catalog import (APP_ID, APP_NAME, APPIMAGE_NAME, DEDICATED_WAKE,  # noqa: E402
                               LANGUAGES, SUGGESTED_LLMS, WHISPER_MODELS, default_phrase)

APPDIR = Path(os.environ.get("NOTCHLY_APPDIR", Path(__file__).resolve().parents[3]))
SELF = os.environ.get("NOTCHLY_SELF", str(APPDIR / "AppRun"))
RUNNING_FROM_APPIMAGE = bool(os.environ.get("APPIMAGE"))
BUNDLED_PYTHON = APPDIR / "usr" / "python" / "bin" / "python3"
RUN_PY = APPDIR / "usr" / "app" / "run.py"
ICON = APPDIR / f"{APP_ID}.svg"
HOME = Path.home()


# ==========================================
# TEXTOS DO INSTALADOR
# ==========================================

UI = {
    "pt": {
        "title": "Notchly — configuração",
        "quick_title": "Notchly — nome e idioma",
        "back": "Voltar", "next": "Avançar", "install": "Instalar", "close": "Fechar", "apply": "Aplicar",
        "start_now": "Iniciar agora",
        "welcome_h": "Seu assistente de voz, rodando no seu PC",
        "welcome_p": ("Ele acorda quando você o chama, escuta até você terminar de falar e responde em voz alta "
                      "usando uma IA local (Ollama). Também abre aplicativos, pesquisa na internet e faz tarefas "
                      "no computador.\n\nNas próximas telas você escolhe o nome, o idioma, a voz e o modelo de IA. "
                      "Os modelos são baixados no final."),
        "name_h": "Nome e idioma",
        "language": "Idioma das respostas",
        "name": "Como você quer chamar a IA?",
        "phrase": "Frase de ativação",
        "phrase_hint_dedicated": "✓ Esta frase tem um detector dedicado (mais preciso).",
        "phrase_hint_vosk": "Esta frase usa reconhecimento genérico. Ao avançar eu confiro se as palavras são conhecidas.",
        "phrase_checking": "Baixando o modelo de reconhecimento do idioma ({size} MB) e conferindo as palavras…",
        "phrase_missing": ("Estas palavras não estão no vocabulário do idioma: {words}.\n"
                           "Tente escrever como se pronuncia, ou escolha outro nome."),
        "phrase_short": "Use pelo menos duas palavras ou um nome com 3+ letras (evita ativações por engano).",
        "voice_h": "Voz e microfone",
        "voice": "Voz",
        "preview": "Ouvir",
        "preview_text": "Olá! Eu sou {name}. Diga {phrase} quando precisar de mim.",
        "preview_dl": "Baixando a voz…",
        "mic": "Microfone",
        "mic_default": "Padrão do sistema",
        "mic_hint": "Fale algo: a barra deve se mexer.",
        "ai_h": "Inteligência artificial",
        "ollama_ok": "✓ Ollama encontrado ({version}).",
        "ollama_missing": "✗ Ollama não encontrado em {url}.",
        "ollama_install": "Instalar Ollama",
        "ollama_retry": "Verificar de novo",
        "ollama_installing": "Instalando o Ollama (vai pedir sua senha)…",
        "model": "Modelo de IA (Ollama)",
        "model_hint": "Modelos já baixados aparecem primeiro. Modelos maiores respondem melhor, mas são mais lentos.",
        "whisper": "Precisão do reconhecimento de fala",
        "whisper_base": "Rápido (148 MB)",
        "whisper_small": "Equilibrado (488 MB)",
        "whisper_turbo": "Preciso (574 MB)",
        "options_h": "Opções",
        "autostart": "Iniciar junto com o sistema",
        "menu": "Adicionar ao menu de aplicativos",
        "commands": "Permitir comandos no terminal (sempre com confirmação por voz)",
        "computer": "Dar à IA uma área de trabalho própria (janela separada, com mouse e teclado só dela)",
        "notch": "Mostrar o notch animado no topo da tela",
        "notch_missing": "O notch precisa de gtk4-layer-shell no sistema e de um ambiente KDE, Hyprland, Sway ou similar.",
        "old_jarvis": "Desativar o Jarvis antigo que inicia com o sistema ({file})",
        "location": "A AppImage será copiada para {path}",
        "summary_h": "Pronto para instalar",
        "summary": ("Nome: {name}\nAtivação: “{phrase}”\nIdioma: {language}\nVoz: {voice}\n"
                    "Modelo de IA: {model}\nReconhecimento: {whisper}\n\nDownloads necessários: ~{mb} MB"),
        "installing_h": "Instalando…",
        "done_h": "Tudo pronto!",
        "done_p": "Diga “{phrase}” e comece a falar. O notch aparece no topo da tela enquanto {name} escuta.",
        "step_copy": "Copiando a AppImage", "step_whisper": "Baixando reconhecimento de fala",
        "step_voice": "Baixando a voz", "step_vosk": "Baixando o detector da frase",
        "step_ollama": "Baixando o modelo de IA", "step_files": "Criando atalhos e configuração",
        "error": "Erro: {error}",
        "ollama_needed": "Instale ou inicie o Ollama antes de continuar.",
    },
    "en": {
        "title": "Notchly setup",
        "quick_title": "Notchly — name and language",
        "back": "Back", "next": "Next", "install": "Install", "close": "Close", "apply": "Apply",
        "start_now": "Start now",
        "welcome_h": "Your voice assistant, running on your PC",
        "welcome_p": ("It wakes up when you call it, listens until you finish speaking and answers out loud "
                      "using a local AI (Ollama). It can also open apps, search the web and do tasks on your "
                      "computer.\n\nIn the next screens you choose the name, language, voice and AI model. "
                      "Models are downloaded at the end."),
        "name_h": "Name and language",
        "language": "Reply language",
        "name": "What do you want to call the AI?",
        "phrase": "Wake phrase",
        "phrase_hint_dedicated": "✓ This phrase has a dedicated detector (more accurate).",
        "phrase_hint_vosk": "This phrase uses generic recognition. When you continue I'll check the words are known.",
        "phrase_checking": "Downloading the language recognition model ({size} MB) and checking the words…",
        "phrase_missing": ("These words aren't in the language vocabulary: {words}.\n"
                           "Try spelling them as they sound, or pick another name."),
        "phrase_short": "Use at least two words, or a name with 3+ letters (avoids false activations).",
        "voice_h": "Voice and microphone",
        "voice": "Voice",
        "preview": "Listen",
        "preview_text": "Hi! I'm {name}. Say {phrase} whenever you need me.",
        "preview_dl": "Downloading the voice…",
        "mic": "Microphone",
        "mic_default": "System default",
        "mic_hint": "Say something: the bar should move.",
        "ai_h": "Artificial intelligence",
        "ollama_ok": "✓ Ollama found ({version}).",
        "ollama_missing": "✗ Ollama not found at {url}.",
        "ollama_install": "Install Ollama",
        "ollama_retry": "Check again",
        "ollama_installing": "Installing Ollama (it will ask for your password)…",
        "model": "AI model (Ollama)",
        "model_hint": "Models you already have are listed first. Bigger models answer better but are slower.",
        "whisper": "Speech recognition accuracy",
        "whisper_base": "Fast (148 MB)",
        "whisper_small": "Balanced (488 MB)",
        "whisper_turbo": "Accurate (574 MB)",
        "options_h": "Options",
        "autostart": "Start with the system",
        "menu": "Add to the application menu",
        "commands": "Allow terminal commands (always confirmed by voice)",
        "computer": "Give the AI its own desktop (a separate window with its own mouse and keyboard)",
        "notch": "Show the animated notch at the top of the screen",
        "notch_missing": "The notch needs gtk4-layer-shell and a KDE, Hyprland, Sway or similar desktop.",
        "old_jarvis": "Disable the old Jarvis that starts with the system ({file})",
        "location": "The AppImage will be copied to {path}",
        "summary_h": "Ready to install",
        "summary": ("Name: {name}\nWake phrase: “{phrase}”\nLanguage: {language}\nVoice: {voice}\n"
                    "AI model: {model}\nRecognition: {whisper}\n\nDownloads needed: ~{mb} MB"),
        "installing_h": "Installing…",
        "done_h": "All set!",
        "done_p": "Say “{phrase}” and start talking. The notch shows at the top of the screen while {name} listens.",
        "step_copy": "Copying the AppImage", "step_whisper": "Downloading speech recognition",
        "step_voice": "Downloading the voice", "step_vosk": "Downloading the wake phrase detector",
        "step_ollama": "Downloading the AI model", "step_files": "Creating shortcuts and settings",
        "error": "Error: {error}",
        "ollama_needed": "Install or start Ollama before continuing.",
    },
}

_lang = (locale.getlocale()[0] or os.environ.get("LANG", "en")).lower()
T = UI["pt"] if _lang.startswith("pt") else UI["en"]


CSS = """
window.wizard { background: #101218; color: #e8eaf0; }
.wizard .heading { font-size: 22px; font-weight: 700; margin-bottom: 6px; }
.wizard .body { font-size: 14px; color: #b8bdc9; }
.wizard .hint { font-size: 12px; color: #8a90a0; }
.wizard .ok { color: #6ee7a8; }
.wizard .bad { color: #ff8a8a; }
.wizard .field-label { font-weight: 600; margin-top: 10px; }
.wizard .steps { color: #6b7080; font-size: 12px; }
.wizard .steps .current { color: #7cc8ff; font-weight: 700; }
.wizard .orb { min-width: 72px; min-height: 72px; border-radius: 999px;
    background: radial-gradient(circle at 35% 30%, #ffffff, #48c6ff 40%, #1b3f8f 100%);
    box-shadow: 0 0 40px rgba(72,198,255,0.45); }
.wizard button.suggested-action { background: #2f7cff; color: white; }
.wizard levelbar block.filled { background: #48c6ff; }
.wizard .summary { font-family: monospace; font-size: 13px; background: #181b24;
    padding: 14px; border-radius: 10px; }
"""


# ==========================================
# UTILITÁRIOS
# ==========================================

def bundled(*args):
    """Roda um helper no Python da AppImage e devolve o JSON."""
    out = subprocess.run([str(BUNDLED_PYTHON), "-s", "-E", str(RUN_PY), "helper", *args],
                         capture_output=True, text=True, env=config.clean_env())
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (out.stderr or out.stdout)[-400:]}


def download(url, dest, progress=None):
    """Baixa para .part e renomeia no fim. Pula se já existir."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    request = Request(url, headers={"User-Agent": f"{APP_ID}-installer"})
    with urlopen(request, timeout=60) as response, open(part, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    part.replace(dest)
    return dest


def extract_zip(zip_path, target_dir):
    target_dir = Path(target_dir).resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            path = (target_dir / member).resolve()
            if not str(path).startswith(str(target_dir) + os.sep) and path != target_dir:
                raise ValueError(f"Arquivo inseguro no zip: {member}")
        archive.extractall(target_dir)


def ensure_vosk(language, progress=None):
    info = LANGUAGES[language]["vosk"]
    model_dir = config.vosk_path(info["name"])
    if model_dir.is_dir():
        return model_dir
    zip_path = config.MODELS_DIR / "vosk" / (info["name"] + ".zip")
    download(info["url"], zip_path, progress)
    extract_zip(zip_path, model_dir.parent)
    zip_path.unlink(missing_ok=True)
    return model_dir


def ensure_voice(voice, progress=None):
    """Baixa os arquivos da voz. O progresso é contado só nos arquivos grandes."""
    files = config.voice_files(voice)
    big = [(url, dest) for url, dest in files if dest.suffix == ".onnx"]
    for url, dest in files:
        if (url, dest) not in big:
            download(url, dest)
    for i, (url, dest) in enumerate(big):
        step = None
        if progress:
            step = lambda f, i=i: progress((i + f) / len(big))
        download(url, dest, step)


def ollama_get(url, path, timeout=3):
    with urlopen(url.rstrip("/") + path, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def old_jarvis_autostart():
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "autostart"
    found = []
    if folder.is_dir():
        for path in folder.glob("*.desktop"):
            if path.name == f"{APP_ID}.desktop":
                continue
            text = path.read_text(errors="ignore")
            if ("jarvis-voz" in text or "jarvis_voice" in text) and "Hidden=true" not in text:
                found.append(path)
    return found


def layer_shell_available():
    try:
        out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
    except OSError:
        return False
    return "libgtk4-layer-shell" in out


def auto_phrase(language, name):
    """Frase sugerida: usa o detector dedicado quando o nome for Jarvis."""
    if name.strip().lower() == "jarvis":
        return "hey jarvis"
    return default_phrase(language, name.strip()).lower()


def label(text, css=None, wrap=True, xalign=0.0):
    widget = Gtk.Label(label=text, xalign=xalign)
    widget.set_wrap(wrap)
    if css:
        for c in css.split():
            widget.add_css_class(c)
    return widget


def string_dropdown(items, selected=0):
    dropdown = Gtk.DropDown.new_from_strings(items)
    dropdown.set_selected(selected)
    return dropdown


# ==========================================
# MEDIDOR DE MICROFONE
# ==========================================

class MicMeter:

    def __init__(self, on_level):
        self.on_level = on_level
        self.proc = None

    def start(self, target):
        self.stop()
        cmd = ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16"]
        if target:
            cmd += ["--target", target]
        try:
            self.proc = subprocess.Popen(cmd + ["-"], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env=config.clean_env())
        except OSError:
            return
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        while proc.poll() is None:
            data = proc.stdout.read(3200)
            if not data:
                break
            samples = array.array("h", data[: len(data) // 2 * 2])
            rms = math.sqrt(sum(s * s for s in samples) / max(len(samples), 1)) / 32768
            db = 20 * math.log10(max(rms, 1e-6))
            GLib.idle_add(self.on_level, min(max((db + 60) / 50, 0.0), 1.0))

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc = None


# ==========================================
# JANELA
# ==========================================

class Wizard(Gtk.ApplicationWindow):

    def __init__(self, app, quick=False):
        # quick: só nome, frase, idioma e voz (aberto pela bandeja com o Notchly rodando)
        self.quick = quick and config.is_configured()
        super().__init__(application=app, title=T["quick_title"] if self.quick else T["title"])
        self.add_css_class("wizard")
        self.set_default_size(640, 560)

        self.cfg = config.load()
        # A frase acompanha o nome enquanto for a frase padrão
        self.phrase_edited = self.cfg["wake_phrase"] != auto_phrase(self.cfg["language"], self.cfg["name"])
        self.ollama_ok = False
        self.busy = False
        self.mics = []
        self.meter = MicMeter(self.on_mic_level)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        self.steps_bar = Gtk.Box(spacing=14, margin_top=16, margin_start=28, margin_end=28)
        self.steps_bar.add_css_class("steps")
        root.append(self.steps_bar)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               transition_duration=260, vexpand=True)
        root.append(self.stack)

        nav = Gtk.Box(spacing=10, margin_top=10, margin_bottom=18, margin_start=28, margin_end=28)
        self.back_btn = Gtk.Button(label=T["back"])
        self.back_btn.connect("clicked", lambda *_: self.go(-1))
        spacer = Gtk.Box(hexpand=True)
        self.status = label("", "hint")
        self.status.set_hexpand(True)
        self.next_btn = Gtk.Button(label=T["next"])
        self.next_btn.add_css_class("suggested-action")
        self.next_btn.connect("clicked", lambda *_: self.go(+1))
        nav.append(self.back_btn)
        nav.append(self.status)
        nav.append(spacer)
        nav.append(self.next_btn)
        root.append(nav)

        self.pages = [
            ("welcome", self.page_welcome()),
            ("name", self.page_name()),
            ("voice", self.page_voice()),
            ("ai", self.page_ai()),
            ("options", self.page_options()),
            ("summary", self.page_summary()),
            ("install", self.page_install()),
            ("done", self.page_done()),
        ]
        if self.quick:
            self.pages = [p for p in self.pages if p[0] in ("name", "voice", "install")]
            self.steps_bar.set_visible(False)
            self.check_ollama()          # preenche os modelos instalados
        for name, widget in self.pages:
            self.stack.add_named(widget, name)
        # Depuração: NOTCHLY_WIZARD_PAGE=n abre direto numa página
        self.index = int(os.environ.get("NOTCHLY_WIZARD_PAGE", 0))
        self.show_page()
        self.connect("close-request", self.on_close)

    # ---------- páginas ----------

    def page(self, heading):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                      margin_top=18, margin_start=28, margin_end=28)
        box.append(label(heading, "heading"))
        return box

    def page_welcome(self):
        box = self.page(T["welcome_h"])
        orb = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=24, margin_bottom=24)
        orb.add_css_class("orb")
        box.prepend(orb)
        box.append(label(T["welcome_p"], "body"))
        return box

    def page_name(self):
        box = self.page(T["name_h"])
        codes = list(LANGUAGES)
        self.lang_codes = codes
        current = codes.index(self.cfg["language"]) if self.cfg["language"] in codes else 0
        box.append(label(T["language"], "field-label"))
        self.lang_dd = string_dropdown([LANGUAGES[c]["label"] for c in codes], current)
        self.lang_dd.connect("notify::selected", self.on_language_changed)
        box.append(self.lang_dd)

        box.append(label(T["name"], "field-label"))
        self.name_entry = Gtk.Entry(text=self.cfg["name"])
        self.name_entry.connect("changed", self.on_name_changed)
        box.append(self.name_entry)

        box.append(label(T["phrase"], "field-label"))
        self.phrase_entry = Gtk.Entry(text=self.cfg["wake_phrase"])
        self.phrase_entry.connect("changed", self.on_phrase_changed)
        box.append(self.phrase_entry)
        self.phrase_hint = label("", "hint")
        box.append(self.phrase_hint)
        self.update_phrase_hint()
        return box

    def page_voice(self):
        box = self.page(T["voice_h"])
        box.append(label(T["voice"], "field-label"))
        row = Gtk.Box(spacing=8)
        self.voice_dd = Gtk.DropDown()
        self.voice_dd.set_hexpand(True)
        row.append(self.voice_dd)
        self.preview_btn = Gtk.Button(label="▶  " + T["preview"])
        self.preview_btn.connect("clicked", self.on_preview)
        row.append(self.preview_btn)
        box.append(row)
        self.voice_progress = Gtk.ProgressBar(visible=False)
        box.append(self.voice_progress)
        self.fill_voices()

        box.append(label(T["mic"], "field-label"))
        self.mic_dd = Gtk.DropDown()
        self.mic_dd.connect("notify::selected", lambda *_: self.restart_meter())
        box.append(self.mic_dd)
        self.level = Gtk.LevelBar(min_value=0, max_value=1, margin_top=8)
        box.append(self.level)
        box.append(label(T["mic_hint"], "hint"))
        return box

    def page_ai(self):
        box = self.page(T["ai_h"])
        self.ollama_label = label("", "body")
        box.append(self.ollama_label)
        row = Gtk.Box(spacing=8)
        self.ollama_install_btn = Gtk.Button(label=T["ollama_install"])
        self.ollama_install_btn.connect("clicked", self.on_install_ollama)
        retry = Gtk.Button(label=T["ollama_retry"])
        retry.connect("clicked", lambda *_: self.check_ollama())
        row.append(self.ollama_install_btn)
        row.append(retry)
        box.append(row)

        box.append(label(T["model"], "field-label"))
        self.model_entry = Gtk.ComboBoxText.new_with_entry()
        self.model_entry.get_child().set_text(self.cfg["ollama_model"])
        box.append(self.model_entry)
        box.append(label(T["model_hint"], "hint"))

        box.append(label(T["whisper"], "field-label"))
        self.whisper_keys = list(WHISPER_MODELS)
        self.whisper_dd = string_dropdown([T[f"whisper_{k}"] for k in self.whisper_keys],
                                          self.whisper_keys.index(self.cfg["whisper_model"]))
        box.append(self.whisper_dd)
        return box

    def page_options(self):
        box = self.page(T["options_h"])
        # Ao reconfigurar, mantém o que já estava instalado
        first = not config.is_configured()
        config_home = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
        data_home = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
        self.autostart_cb = Gtk.CheckButton(
            label=T["autostart"], active=first or (config_home / "autostart" / f"{APP_ID}.desktop").exists())
        self.menu_cb = Gtk.CheckButton(
            label=T["menu"], active=first or (data_home / "applications" / f"{APP_ID}.desktop").exists())
        self.commands_cb = Gtk.CheckButton(label=T["commands"], active=self.cfg["allow_commands"])
        self.computer_cb = Gtk.CheckButton(label=T["computer"], active=self.cfg.get("computer_control", True))
        has_layer = layer_shell_available()
        self.notch_cb = Gtk.CheckButton(label=T["notch"], active=self.cfg["notch"] and has_layer,
                                        sensitive=has_layer)
        for widget in (self.autostart_cb, self.menu_cb, self.commands_cb, self.computer_cb, self.notch_cb):
            box.append(widget)
        if not has_layer:
            box.append(label(T["notch_missing"], "hint"))

        self.old_autostart = old_jarvis_autostart()
        self.old_cb = None
        if self.old_autostart:
            self.old_cb = Gtk.CheckButton(
                label=T["old_jarvis"].format(file=", ".join(p.name for p in self.old_autostart)),
                active=first, margin_top=10)
            box.append(self.old_cb)

        if RUNNING_FROM_APPIMAGE:
            box.append(label(T["location"].format(path=self.install_path()), "hint"))
        return box

    def page_summary(self):
        box = self.page(T["summary_h"])
        self.summary_label = label("", "summary")
        self.summary_label.set_selectable(True)
        box.append(self.summary_label)
        return box

    def page_install(self):
        box = self.page(T["installing_h"])
        self.install_rows = {}
        for key in ("copy", "whisper", "voice", "vosk", "ollama", "files"):
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, margin_top=8)
            title = label("○  " + T[f"step_{key}"], "body")
            bar = Gtk.ProgressBar()
            row.append(title)
            row.append(bar)
            box.append(row)
            self.install_rows[key] = (row, title, bar)
        self.install_error = label("", "bad")
        box.append(self.install_error)
        return box

    def page_done(self):
        box = self.page(T["done_h"])
        orb = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=24, margin_bottom=24)
        orb.add_css_class("orb")
        box.prepend(orb)
        self.done_label = label("", "body")
        box.append(self.done_label)
        return box

    # ---------- navegação ----------

    def show_page(self):
        name, _ = self.pages[self.index]
        self.stack.set_visible_child_name(name)
        self.status.set_text("")
        self.back_btn.set_visible(self.index > 0 and name not in ("welcome", "install", "done"))
        self.next_btn.set_visible(name != "install")
        upcoming = self.pages[self.index + 1][0] if self.index + 1 < len(self.pages) else ""
        if upcoming == "install":
            self.next_btn.set_label(T["apply"] if self.quick else T["install"])
        else:
            self.next_btn.set_label(T["start_now"] if name == "done" else T["next"])

        child = self.steps_bar.get_first_child()
        while child:
            self.steps_bar.remove(child)
            child = self.steps_bar.get_first_child()
        for i, title in enumerate([T["name_h"], T["voice_h"], T["ai_h"], T["options_h"], T["summary_h"]]):
            item = label(f"{i + 1}. {title}", wrap=False)
            if i + 1 == self.index:
                item.add_css_class("current")
            self.steps_bar.append(item)

        if name == "voice":
            self.fill_mics()
            self.restart_meter()
        else:
            self.meter.stop()
        if name == "ai":
            self.check_ollama()
        if name == "summary":
            self.fill_summary()
        if name == "install":
            self.start_install()

    def go(self, step):
        if self.busy:
            return
        name, _ = self.pages[self.index]
        if step > 0:
            if name == "done":
                self.start_assistant()
                self.get_application().quit()
                return
            if name == "name" and not self.validate_name():
                return
            if name == "ai" and not self.ollama_ok:
                self.status.set_text(T["ollama_needed"])
                return
        self.index = max(0, min(self.index + step, len(self.pages) - 1))
        self.show_page()

    def on_close(self, *_):
        self.meter.stop()
        return False

    # ---------- nome e frase ----------

    def language(self):
        return self.lang_codes[self.lang_dd.get_selected()]

    def on_language_changed(self, *_):
        if not self.phrase_edited:
            self.set_phrase(auto_phrase(self.language(), self.name_entry.get_text().strip()))
        self.fill_voices()
        self.update_phrase_hint()

    def on_name_changed(self, *_):
        if not self.phrase_edited:
            self.set_phrase(auto_phrase(self.language(), self.name_entry.get_text().strip()))

    def set_phrase(self, text):
        self._setting_phrase = True
        self.phrase_entry.set_text(text.lower())
        self._setting_phrase = False

    def on_phrase_changed(self, *_):
        if not getattr(self, "_setting_phrase", False):
            self.phrase_edited = True
        self.update_phrase_hint()

    def phrase(self):
        return " ".join(self.phrase_entry.get_text().lower().split())

    def update_phrase_hint(self):
        dedicated = self.phrase() in DEDICATED_WAKE
        self.phrase_hint.set_text(T["phrase_hint_dedicated"] if dedicated else T["phrase_hint_vosk"])
        self.phrase_hint.remove_css_class("bad")

    def validate_name(self):
        phrase, name = self.phrase(), self.name_entry.get_text().strip()
        if not name:
            return False
        if phrase in DEDICATED_WAKE:
            return True
        if len(phrase.split()) < 2 and len(phrase) < 3:
            self.phrase_hint.set_text(T["phrase_short"])
            self.phrase_hint.add_css_class("bad")
            return False

        language = self.language()
        size = LANGUAGES[language]["vosk"]["size_mb"]
        self.phrase_hint.set_text(T["phrase_checking"].format(size=size))
        self.busy = True
        self.next_btn.set_sensitive(False)

        def work():
            try:
                model_dir = ensure_vosk(language)
                result = bundled("check-words", str(model_dir), phrase)
            except Exception as error:
                result = {"error": str(error)}
            GLib.idle_add(done, result)

        def done(result):
            self.busy = False
            self.next_btn.set_sensitive(True)
            if "error" in result:
                self.phrase_hint.set_text(T["error"].format(error=result["error"]))
                self.phrase_hint.add_css_class("bad")
            elif result["missing"]:
                self.phrase_hint.set_text(T["phrase_missing"].format(words=", ".join(result["missing"])))
                self.phrase_hint.add_css_class("bad")
            else:
                self.phrase_hint.set_text("✓")
                self.index += 1
                self.show_page()

        threading.Thread(target=work, daemon=True).start()
        return False

    # ---------- voz e microfone ----------

    def voices(self):
        return LANGUAGES[self.language()]["voices"]

    def fill_voices(self):
        voices = self.voices()
        ids = [v["id"] for v in voices]
        self.voice_dd.set_model(Gtk.StringList.new([v["label"] for v in voices]))
        self.voice_dd.set_selected(ids.index(self.cfg["voice"]) if self.cfg["voice"] in ids else 0)

    def voice(self):
        return self.voices()[self.voice_dd.get_selected()]

    def on_preview(self, *_):
        voice = self.voice()
        text = T["preview_text"].format(name=self.name_entry.get_text().strip(), phrase=self.phrase())
        self.preview_btn.set_sensitive(False)
        self.voice_progress.set_visible(True)
        self.voice_progress.set_fraction(0.0)
        self.status.set_text(T["preview_dl"])

        def work():
            try:
                ensure_voice(voice, lambda f: GLib.idle_add(self.voice_progress.set_fraction, f))
                GLib.idle_add(self.status.set_text, "")
                result = bundled("preview-voice", voice["id"], text, self.language())
            except Exception as error:
                result = {"error": str(error)}
            GLib.idle_add(done, result)

        def done(result):
            self.preview_btn.set_sensitive(True)
            self.voice_progress.set_visible(False)
            if "error" in result:
                self.status.set_text(T["error"].format(error=result["error"][:120]))
            else:
                self.voice_progress.set_fraction(1.0)

        threading.Thread(target=work, daemon=True).start()

    def fill_mics(self):
        if self.mics:
            return
        try:
            out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5,
                                 env=config.clean_env()).stdout
            nodes = json.loads(out)
        except Exception:
            nodes = []
        self.mics = [("", T["mic_default"])]
        for node in nodes:
            props = node.get("info", {}).get("props", {}) or {}
            if props.get("media.class") == "Audio/Source":
                self.mics.append((props.get("node.name", ""), props.get("node.description", "")))
        names = [m[0] for m in self.mics]
        self.mic_dd.set_model(Gtk.StringList.new([m[1] for m in self.mics]))
        current = self.cfg.get("microphone", "")
        self.mic_dd.set_selected(names.index(current) if current in names else 0)

    def microphone(self):
        if not self.mics:
            return self.cfg.get("microphone", "")
        return self.mics[self.mic_dd.get_selected()][0]

    def restart_meter(self):
        if self.pages[self.index][0] == "voice" and self.mics:
            self.meter.start(self.microphone())

    def on_mic_level(self, value):
        current = self.level.get_value()
        self.level.set_value(value if value > current else current * 0.85 + value * 0.15)
        return False

    # ---------- IA ----------

    def check_ollama(self):
        url = self.cfg["ollama_url"]

        def work():
            try:
                version = ollama_get(url, "/api/version").get("version", "?")
                models = [m["name"] for m in ollama_get(url, "/api/tags").get("models", [])]
                GLib.idle_add(done, version, models)
            except Exception:
                GLib.idle_add(done, None, [])

        def done(version, models):
            self.ollama_ok = version is not None
            if self.ollama_ok:
                self.ollama_label.set_text(T["ollama_ok"].format(version=version))
                self.ollama_label.add_css_class("ok")
                self.ollama_label.remove_css_class("bad")
            else:
                self.ollama_label.set_text(T["ollama_missing"].format(url=url))
                self.ollama_label.add_css_class("bad")
            self.ollama_install_btn.set_visible(not self.ollama_ok and shutil.which("ollama") is None)
            self.model_entry.remove_all()
            for name in models + [m for m in SUGGESTED_LLMS if m not in models]:
                self.model_entry.append_text(name)
            self.installed_models = models

        threading.Thread(target=work, daemon=True).start()

    def on_install_ollama(self, *_):
        self.ollama_label.set_text(T["ollama_installing"])
        self.ollama_install_btn.set_sensitive(False)

        def work():
            subprocess.run(["pkexec", "sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"],
                           env=config.clean_env())
            time.sleep(2)
            GLib.idle_add(self.check_ollama)
            GLib.idle_add(self.ollama_install_btn.set_sensitive, True)

        threading.Thread(target=work, daemon=True).start()

    def model(self):
        return self.model_entry.get_child().get_text().strip() or SUGGESTED_LLMS[0]

    # ---------- resumo e instalação ----------

    def install_path(self):
        # Fora de ~/Applications: o AppImageLauncher renomeia o que estiver lá
        # e quebraria o caminho usado no autostart e no menu.
        return config.DATA_DIR / APPIMAGE_NAME

    def needs_vosk(self):
        return self.phrase() not in DEDICATED_WAKE

    def download_mb(self):
        whisper = WHISPER_MODELS[self.whisper_keys[self.whisper_dd.get_selected()]]
        mb = 0
        if not config.whisper_path(whisper["file"]).exists():
            mb += whisper["size_mb"]
        if not config.voice_ready(self.voice()):
            mb += self.voice().get("size_mb", 63)
        if self.needs_vosk() and not config.vosk_path(LANGUAGES[self.language()]["vosk"]["name"]).exists():
            mb += LANGUAGES[self.language()]["vosk"]["size_mb"]
        if not hasattr(self, "installed_models"):
            try:
                tags = ollama_get(self.cfg["ollama_url"], "/api/tags", timeout=2)
                self.installed_models = [m["name"] for m in tags.get("models", [])]
            except Exception:
                self.installed_models = []
        if self.model() not in self.installed_models:
            mb += 3000  # estimativa: modelos de ~4B ocupam cerca de 3 GB
        return mb

    def fill_summary(self):
        whisper = self.whisper_keys[self.whisper_dd.get_selected()]
        self.summary_label.set_text(T["summary"].format(
            name=self.name_entry.get_text().strip(), phrase=self.phrase(),
            language=LANGUAGES[self.language()]["label"], voice=self.voice()["label"],
            model=self.model(), whisper=T[f"whisper_{whisper}"], mb=self.download_mb()))

    def collect(self):
        cfg = dict(self.cfg)
        cfg.update({
            "name": self.name_entry.get_text().strip(),
            "language": self.language(),
            "wake_phrase": self.phrase(),
            "wake_engine": "vosk" if self.needs_vosk() else "openwakeword",
            "voice": self.voice()["id"],
            "microphone": self.microphone(),
            "whisper_model": self.whisper_keys[self.whisper_dd.get_selected()],
            "ollama_model": self.model(),
            "allow_commands": self.commands_cb.get_active(),
            "computer_control": self.computer_cb.get_active(),
            "notch": self.notch_cb.get_active(),
        })
        return cfg

    def start_install(self):
        cfg = self.collect()
        voice = self.voice()
        disable_old = bool(self.old_cb and self.old_cb.get_active())
        autostart = self.autostart_cb.get_active()
        menu = self.menu_cb.get_active()
        self.busy = True

        pulse_sources = {}

        def stop_pulse(key):
            source = pulse_sources.pop(key, None)
            if source is not None:
                GLib.source_remove(source)

        def mark(key, state, fraction=None):
            _, title, bar = self.install_rows[key]
            icon = {"run": "◐", "ok": "✓", "skip": "–", "fail": "✗"}[state]
            title.set_text(f"{icon}  {T['step_' + key]}")
            if fraction is not None:
                stop_pulse(key)
                bar.set_fraction(fraction)
            elif state == "run" and key not in pulse_sources:
                def pulse_bar():
                    if key not in pulse_sources:
                        return GLib.SOURCE_REMOVE
                    self.install_rows[key][2].pulse()
                    return GLib.SOURCE_CONTINUE
                pulse_sources[key] = GLib.timeout_add(100, pulse_bar)
            elif state in ("ok", "skip", "fail"):
                stop_pulse(key)
                if state in ("ok", "skip"):
                    bar.set_fraction(1.0)
            return False

        def progress(key):
            return lambda f: GLib.idle_add(mark, key, "run", f)

        def work():
            step = "copy"
            try:
                GLib.idle_add(mark, step, "run")
                launcher = self.copy_appimage()
                GLib.idle_add(mark, step, "ok")

                step = "whisper"
                GLib.idle_add(mark, step, "run")
                model = WHISPER_MODELS[cfg["whisper_model"]]
                download(model["url"], config.whisper_path(model["file"]), progress(step))
                GLib.idle_add(mark, step, "ok")

                step = "voice"
                GLib.idle_add(mark, step, "run")
                ensure_voice(voice, progress(step))
                GLib.idle_add(mark, step, "ok")

                step = "vosk"
                if cfg["wake_engine"] == "vosk":
                    GLib.idle_add(mark, step, "run")
                    ensure_vosk(cfg["language"], progress(step))
                    GLib.idle_add(mark, step, "ok")
                else:
                    GLib.idle_add(mark, step, "skip")

                step = "ollama"
                GLib.idle_add(mark, step, "run")
                self.pull_model(cfg, progress(step))
                GLib.idle_add(mark, step, "ok")

                step = "files"
                GLib.idle_add(mark, step, "run")
                config.save(cfg)
                self.write_desktop_files(cfg, launcher, autostart, menu)
                if disable_old:
                    self.disable_old_jarvis()
                GLib.idle_add(mark, step, "ok")
                GLib.idle_add(finished, None)
            except Exception as error:
                GLib.idle_add(mark, step, "fail")
                GLib.idle_add(finished, error)

        def finished(error):
            self.busy = False
            if error:
                self.install_error.set_text(T["error"].format(error=error))
                self.back_btn.set_visible(True)
                return
            self.launcher = self.final_launcher
            self.cfg = cfg
            if self.quick:
                # Reinicia o Notchly com as novas opções e fecha
                self.start_assistant()
                self.get_application().quit()
                return
            self.done_label.set_text(T["done_p"].format(phrase=cfg["wake_phrase"], name=cfg["name"]))
            self.index += 1
            self.show_page()

        threading.Thread(target=work, daemon=True).start()

    def copy_appimage(self):
        source = os.environ.get("APPIMAGE")
        if not source:
            self.final_launcher = SELF
            return SELF
        target = self.install_path()
        if Path(source).resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            shutil.copy2(source, tmp)
            tmp.chmod(0o755)
            tmp.replace(target)
        self.final_launcher = str(target)
        return str(target)

    def pull_model(self, cfg, progress):
        url = cfg["ollama_url"].rstrip("/")
        names = [m["name"] for m in ollama_get(url, "/api/tags").get("models", [])]
        if cfg["ollama_model"] in names:
            return
        request = Request(url + "/api/pull", data=json.dumps({"model": cfg["ollama_model"]}).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=3600) as response:
            for line in response:
                if not line.strip():
                    continue
                event = json.loads(line)
                if "error" in event:
                    raise RuntimeError(event["error"])
                if event.get("total"):
                    progress(event.get("completed", 0) / event["total"])

    def write_desktop_files(self, cfg, launcher, autostart, menu):
        data_home = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
        config_home = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
        icon_dir = data_home / "icons" / "hicolor" / "scalable" / "apps"
        icon_dir.mkdir(parents=True, exist_ok=True)
        if ICON.exists():
            shutil.copy2(ICON, icon_dir / f"{APP_ID}.svg")

        quoted = '"' + launcher.replace('"', '\\"') + '"'
        name = cfg["name"]
        configure = "Configurar" if T is UI["pt"] else "Configure"

        menu_file = data_home / "applications" / f"{APP_ID}.desktop"
        if menu:
            menu_file.parent.mkdir(parents=True, exist_ok=True)
            menu_file.write_text(
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\nComment={APP_NAME}\nExec={quoted}\nIcon={APP_ID}\n"
                "Terminal=false\nCategories=Utility;Accessibility;\nActions=configure;\n\n"
                f"[Desktop Action configure]\nName={configure} {name}\nExec={quoted} --setup\n")
        else:
            menu_file.unlink(missing_ok=True)

        auto_file = config_home / "autostart" / f"{APP_ID}.desktop"
        if autostart:
            auto_file.parent.mkdir(parents=True, exist_ok=True)
            auto_file.write_text(
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\nComment={APP_NAME}\nExec={quoted} --run\nIcon={APP_ID}\n"
                "Terminal=false\nX-KDE-autostart-after=panel\nX-GNOME-Autostart-enabled=true\n")
        else:
            auto_file.unlink(missing_ok=True)

    def disable_old_jarvis(self):
        for path in self.old_autostart:
            text = path.read_text(errors="ignore").rstrip("\n")
            path.write_text(text + "\nHidden=true\n")
        for pattern in ("jarvis-voz", "jarvis_voice.py"):
            subprocess.run(["pkill", "-f", pattern], env=config.clean_env())

    def start_assistant(self):
        pid_file = config.STATE_DIR / "engine.pid"
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text())
                os.kill(pid, signal.SIGTERM)
                # Espera o motor antigo soltar o lock antes de iniciar o novo
                for _ in range(50):
                    time.sleep(0.1)
                    os.kill(pid, 0)
            except (ValueError, ProcessLookupError, PermissionError):
                pass
        launcher = getattr(self, "final_launcher", SELF)
        subprocess.Popen([launcher, "--run"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if shutil.which("notify-send"):
            messages = {
                "pt-BR": ("Notchly está ouvindo", "Diga “{phrase}” para falar com {name}."),
                "en-US": ("Notchly is listening", "Say “{phrase}” to talk to {name}."),
                "es-ES": ("Notchly está escuchando", "Di “{phrase}” para hablar con {name}."),
                "fr-FR": ("Notchly écoute", "Dites “{phrase}” pour parler à {name}."),
                "de-DE": ("Notchly hört zu", "Sage “{phrase}”, um mit {name} zu sprechen."),
                "it-IT": ("Notchly è in ascolto", "Di “{phrase}” per parlare con {name}."),
            }
            title, body = messages.get(self.cfg["language"], messages["pt-BR"])
            try:
                subprocess.Popen(
                    ["notify-send", "--app-name=Notchly", "--icon=notchly", title,
                     body.format(name=self.cfg["name"], phrase=self.cfg["wake_phrase"])],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True, env=config.clean_env(),
                )
            except OSError:
                pass


class WizardApp(Gtk.Application):

    def __init__(self):
        super().__init__(application_id="local.notchly.setup",
                         flags=Gio.ApplicationFlags.NON_UNIQUE)

    def do_activate(self):
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", True)
        Wizard(self, quick="--quick" in sys.argv).present()


if __name__ == "__main__":
    sys.exit(WizardApp().run([sys.argv[0]]))  # argumentos são lidos de sys.argv
