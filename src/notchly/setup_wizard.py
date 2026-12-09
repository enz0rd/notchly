#!/usr/bin/python3
"""
Instalador interativo (GTK4) do assistente de voz.

Roda no Python do sistema. Tarefas que precisam das bibliotecas embutidas
(validar vocabulário do Vosk, ouvir a voz) são feitas pelo Python da AppImage
via `run.py helper`.
"""

import math
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402


def load_fonts():
    """Fontes da identidade do Notchly (Bricolage Grotesque e Onest, licença OFL), só para
    este processo. Precisa rodar antes de o GTK medir qualquer texto."""
    import ctypes
    folder = Path(__file__).resolve().parent / "fonts"
    try:
        fontconfig = ctypes.CDLL("libfontconfig.so.1")
        fontconfig.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    except (OSError, AttributeError):
        return
    for font in sorted(folder.glob("*.ttf")):
        fontconfig.FcConfigAppFontAddFile(None, str(font).encode())


load_fonts()

from notchly import config  # noqa: E402
from notchly.wizard_core import BUNDLED_PYTHON  # noqa: E402
from notchly import system as platform_layer  # noqa: E402
from notchly.catalog import APP_ID, APP_NAME, DEDICATED_WAKE, LANGUAGES, SUGGESTED_LLMS, WHISPER_MODELS  # noqa: E402
from notchly.wizard_core import (INSTALL_STEPS, RUNNING_FROM_APPIMAGE, STEP_PAGES, MicMeter, auto_phrase,  # noqa: E402
                                 build_config, bundled, ensure_voice, ensure_vosk, install_ollama,
                                 install_path, list_microphones, logo_path, old_jarvis_autostart,
                                 ollama_get, phrase_too_short, run_install, start_assistant, summary_lines,
                                 system_language, ui_for, xdg_config_home, xdg_data_home)

T = ui_for(system_language())


# Mesma identidade do site (notchly.enz0rd.com): fundo azul-noite, cor do notch "ouvindo",
# títulos em Bricolage Grotesque, texto em Onest, botões em pílula e bordas finas.
CSS = """
window.wizard {
    background-color: #060912;
    background-image: radial-gradient(ellipse farthest-corner at 100% 0%, rgba(72,198,255,0.16), transparent 55%),
                      radial-gradient(ellipse farthest-corner at 0% 100%, rgba(167,150,255,0.12), transparent 50%);
    color: #eef2f8;
    font-family: Onest, Inter, Cantarell, sans-serif;
    font-size: 15px;
}
.wizard label { color: #c9d1e0; }
.wizard .heading { font-family: "Bricolage Grotesque", Onest, Inter, sans-serif; font-size: 30px;
    font-weight: 700; letter-spacing: -0.6px; color: #eef2f8; }
.wizard .eyebrow { font-size: 12px; font-weight: 600; letter-spacing: 1.4px; color: #48c6ff; }
.wizard .body { font-size: 15px; color: #c9d1e0; }
.wizard .lead { font-size: 16px; color: #c9d1e0; }
.wizard .hint { font-size: 13px; color: #9ea9bf; }
.wizard .ok { color: #5ee6a8; }
.wizard .bad { color: #ff8f8f; }
.wizard .field-label { font-size: 14px; font-weight: 600; color: #eef2f8; margin-top: 14px; margin-bottom: 2px; }

/* trilho lateral */
.wizard .rail { background-color: rgba(255,255,255,0.018); border-right: 1px solid rgba(206,220,255,0.08); }
.wizard .brand { font-family: "Bricolage Grotesque", Onest, sans-serif; font-size: 21px; font-weight: 700;
    letter-spacing: -0.4px; color: #eef2f8; }
.wizard .brand-tag { font-size: 13px; color: #9ea9bf; }
.wizard .step { padding: 9px 10px; border-radius: 12px; transition: background-color 250ms; }
.wizard .step.current { background-color: rgba(72,198,255,0.09); }
.wizard .step .step-title { font-size: 14px; color: #9ea9bf; }
.wizard .step.current .step-title { color: #eef2f8; font-weight: 600; }
.wizard .step.done .step-title { color: #c9d1e0; }
.wizard .step-dot { min-width: 26px; min-height: 26px; border-radius: 999px; font-size: 12px; font-weight: 700;
    color: #9ea9bf; border: 1px solid rgba(206,220,255,0.18); }
.wizard .step.current .step-dot { color: #03121c; background-color: #48c6ff; border-color: #48c6ff;
    box-shadow: 0 0 18px rgba(72,198,255,0.55); }
.wizard .step.done .step-dot { color: #48c6ff; background-color: rgba(72,198,255,0.12);
    border-color: rgba(72,198,255,0.35); }
.wizard .site { font-size: 12px; color: #6f7a92; }

/* barra de navegação */
.wizard .nav { border-top: 1px solid rgba(206,220,255,0.08); }

/* botões em pílula */
.wizard button.pill { border-radius: 999px; min-height: 42px; padding: 0 22px; font-weight: 600; font-size: 15px;
    color: #eef2f8; background-color: rgba(255,255,255,0.03); background-image: none;
    border: 1px solid rgba(206,220,255,0.18); box-shadow: none;
    transition: background-color 200ms, border-color 200ms, box-shadow 200ms; }
.wizard button.pill:hover { background-color: rgba(255,255,255,0.08); border-color: rgba(206,220,255,0.28); }
.wizard button.pill.small { min-height: 36px; padding: 0 16px; font-size: 14px; }
.wizard button.pill.primary { color: #03121c; background-color: #48c6ff; border-color: #48c6ff;
    box-shadow: 0 8px 20px -10px rgba(0,0,0,0.8); }
.wizard button.pill.primary:hover { background-color: #6ad2ff; border-color: #6ad2ff;
    box-shadow: 0 0 0 4px rgba(72,198,255,0.16), 0 8px 20px -10px rgba(0,0,0,0.8); }
.wizard button.pill:disabled { opacity: 0.45; }
.wizard button label, .wizard switch label { color: inherit; }

/* campos */
.wizard entry, .wizard dropdown > button, .wizard combobox > box > entry, .wizard combobox > box > button,
.wizard passwordentry {
    min-height: 42px; border-radius: 12px; color: #eef2f8; background-color: rgba(255,255,255,0.035);
    background-image: none; border: 1px solid rgba(206,220,255,0.12); box-shadow: none; outline: none;
    transition: border-color 200ms, box-shadow 200ms, background-color 200ms; }
.wizard entry, .wizard passwordentry { padding: 0 14px; }
.wizard dropdown > button { padding: 0 14px; }
.wizard entry:hover, .wizard dropdown > button:hover, .wizard combobox > box > button:hover,
.wizard passwordentry:hover { border-color: rgba(206,220,255,0.22); background-color: rgba(255,255,255,0.05); }
.wizard entry:focus-within, .wizard passwordentry:focus-within, .wizard combobox > box > entry:focus-within {
    border-color: #48c6ff; box-shadow: 0 0 0 3px rgba(72,198,255,0.18); }
.wizard passwordentry > text, .wizard passwordentry entry { border: none; box-shadow: none; background: none;
    min-height: 0; padding: 0; }
.wizard combobox > box > entry { border-top-right-radius: 0; border-bottom-right-radius: 0; border-right-width: 0; }
.wizard combobox > box > button { border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 0 12px; }
.wizard entry selection, .wizard text selection { background-color: rgba(72,198,255,0.35); }
.wizard popover > contents { background-color: #0e1424; border: 1px solid rgba(206,220,255,0.18);
    border-radius: 14px; box-shadow: 0 24px 60px -24px rgba(0,0,0,0.95); padding: 6px; }
.wizard popover listview, .wizard popover modelbutton { background: none; }
.wizard popover listview > row, .wizard popover modelbutton { border-radius: 9px; padding: 8px 10px; color: #c9d1e0; }
.wizard popover listview > row:hover, .wizard popover modelbutton:hover { background-color: rgba(255,255,255,0.06); }
.wizard popover listview > row:selected { background-color: rgba(72,198,255,0.16); color: #eef2f8; }

/* interruptores e cartões de opções */
.wizard .card { background-color: rgba(14,20,36,0.72); border: 1px solid rgba(206,220,255,0.10);
    border-radius: 18px; }
.wizard .setting { padding: 14px 18px; }
.wizard .setting.sep { border-top: 1px solid rgba(206,220,255,0.07); }
.wizard .setting-title { font-size: 15px; color: #eef2f8; }
.wizard .setting:disabled .setting-title, .wizard .setting:disabled .hint { color: #5d6780; }
.wizard switch { min-width: 46px; min-height: 26px; border-radius: 999px; border: none; padding: 0;
    background-color: rgba(255,255,255,0.12); background-image: none; box-shadow: none; transition: background-color 220ms; }
.wizard switch:checked { background-color: #48c6ff; }
.wizard switch:disabled { opacity: 0.45; }
.wizard switch > slider { min-width: 20px; min-height: 20px; margin: 3px; border-radius: 999px; border: none;
    background-color: #eef2f8; background-image: none; box-shadow: 0 2px 6px rgba(0,0,0,0.45); }
.wizard switch:checked > slider { background-color: #03121c; }
.wizard switch image { opacity: 0; }
.wizard .section-label { font-size: 12px; font-weight: 600; letter-spacing: 1.2px; color: #9ea9bf;
    margin-top: 22px; margin-bottom: 8px; }

/* barras */
.wizard progressbar > trough, .wizard levelbar > trough { min-height: 6px; border-radius: 999px; border: none;
    background-color: rgba(255,255,255,0.06); background-image: none; box-shadow: none; padding: 0; }
.wizard progressbar > trough > progress { min-height: 6px; border-radius: 999px; border: none;
    background-color: #48c6ff; background-image: linear-gradient(90deg, #48c6ff, #5ee6a8); }
.wizard levelbar > trough > block { min-height: 6px; border-radius: 999px; border: none; }
.wizard levelbar > trough > block.filled { background-color: #48c6ff;
    background-image: linear-gradient(90deg, #48c6ff, #5ee6a8); }
.wizard levelbar > trough > block.empty { background-color: transparent; }

/* resumo e instalação */
.wizard .kv-key { font-size: 14px; color: #9ea9bf; }
.wizard .kv-value { font-size: 15px; color: #eef2f8; font-weight: 500; }
.wizard .kv { padding: 13px 18px; }
.wizard .kv.sep { border-top: 1px solid rgba(206,220,255,0.07); }
.wizard .total { font-size: 14px; color: #9ea9bf; margin-top: 14px; }
.wizard .status-icon { min-width: 24px; min-height: 24px; border-radius: 999px; font-size: 12px; font-weight: 700;
    color: #6f7a92; border: 1px solid rgba(206,220,255,0.15); }
.wizard .status-icon.run { color: #48c6ff; border-color: #48c6ff; box-shadow: 0 0 14px rgba(72,198,255,0.45); }
.wizard .status-icon.ok { color: #03121c; background-color: #5ee6a8; border-color: #5ee6a8; }
.wizard .status-icon.skip { color: #9ea9bf; }
.wizard .status-icon.fail { color: #ffffff; background-color: #e5484d; border-color: #e5484d; }
.wizard .install-title { font-size: 15px; color: #c9d1e0; }
.wizard .error-box { background-color: rgba(229,72,77,0.10); border: 1px solid rgba(229,72,77,0.35);
    border-radius: 14px; padding: 12px 16px; color: #ffb4b4; }

/* palco do notch (boas-vindas e fim) */
.wizard .stage { border-radius: 22px; border: 1px solid rgba(206,220,255,0.10);
    background-color: #070b16;
    background-image: radial-gradient(ellipse farthest-side at 50% 0%, rgba(72,198,255,0.22), transparent 80%); }
.wizard .stage.speak { background-image: radial-gradient(ellipse farthest-side at 50% 0%, rgba(94,230,168,0.20), transparent 80%); }
.wizard .orb { min-width: 72px; min-height: 72px; border-radius: 999px;
    background-image: radial-gradient(circle at 35% 30%, #ffffff, #48c6ff 40%, #1b3f8f 100%);
    box-shadow: 0 0 40px rgba(72,198,255,0.45); }
.wizard scrollbar { background: none; border: none; }
.wizard scrollbar slider { background-color: rgba(255,255,255,0.16); min-width: 6px; border-radius: 999px; border: none; }
"""


# ==========================================
# UTILITÁRIOS
# ==========================================

def notch_support():
    """(o notch pode ser usado, chave do aviso quando não pode, valores do aviso).
    No GNOME e no X11 é o notch Qt: com o PySide6 do sistema ou o embutido na AppImage/.deb."""
    if platform_layer.gtk_notch_possible():
        return platform_layer.find_layer_shell_lib() is not None, "notch_missing", {}
    if not os.environ.get("DISPLAY"):
        return False, "notch_missing_gnome", {}
    if subprocess.run([sys.executable, "-c", "import PySide6.QtQml, PySide6.QtQuick, PySide6.QtWidgets"],
                      capture_output=True).returncode == 0:
        return True, "notch_missing_gnome", {}
    bundled_qt = next(BUNDLED_PYTHON.parents[1].glob("lib/python3*/site-packages/PySide6"), None)
    if bundled_qt is None:
        return False, "notch_missing_gnome", {}
    missing = platform_layer.missing_qt_libs(bundled_qt)
    return not missing, "notch_missing_libs", {"libs": ", ".join(missing)}


def label(text, css=None, wrap=True, xalign=0.0):
    widget = Gtk.Label(label=text, xalign=xalign)
    widget.set_wrap(wrap)
    if css:
        for c in css.split():
            widget.add_css_class(c)
    return widget


def pill(text, primary=False, small=False):
    """Botão em pílula, como no site."""
    button = Gtk.Button(label=text)
    button.add_css_class("pill")
    if primary:
        button.add_css_class("primary")
    if small:
        button.add_css_class("small")
    return button


def setting_row(text, active, hint=None, sensitive=True, first=False):
    """Linha de opção com interruptor. Devolve (linha, interruptor); o interruptor tem a
    mesma API (get_active/set_active/"active") que o CheckButton de antes."""
    row = Gtk.Box(spacing=16)
    row.add_css_class("setting")
    if not first:
        row.add_css_class("sep")
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
    texts.append(label(text, "setting-title"))
    if hint:
        texts.append(label(hint, "hint"))
    row.append(texts)
    switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER, sensitive=sensitive)
    row.append(switch)
    # o texto acompanha o interruptor quando ele fica indisponível
    switch.bind_property("sensitive", row, "sensitive", 2)   # SYNC_CREATE
    click = Gtk.GestureClick()
    click.connect("released", lambda *_: switch.get_sensitive() and switch.set_active(not switch.get_active()))
    texts.add_controller(click)
    return row, switch


def card():
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.add_css_class("card")
    return box


def notch_stage(state, text):
    """O notch de verdade (notch.py), animado, num palco: o mesmo visual do topo da tela.
    Sem gtk4-layer-shell instalado o módulo não carrega, e o palco mostra o orbe."""
    stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.FILL)
    stage.add_css_class("stage")
    if state == "speaking":
        stage.add_css_class("speak")
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from notch import Notch   # noqa: E402
    except (ImportError, ValueError):
        orb = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=34, margin_bottom=34)
        orb.add_css_class("orb")
        stage.append(orb)
        return stage
    widget = Notch()
    widget.set_halign(Gtk.Align.CENTER)
    widget.set_content_height(96)
    widget.set_state(state, text)
    stage.append(widget)
    started = time.monotonic()

    def speak():
        # voz sintética só para a onda se mexer; para quando a janela é refeita/fechada
        if widget.get_root() is None:
            return GLib.SOURCE_REMOVE
        if widget.get_mapped():
            t = time.monotonic() - started
            syllable = max(0.0, math.sin(t * 7.3)) * (0.55 + 0.45 * math.sin(t * 1.7))
            widget.set_level(10 ** ((syllable * 34 - 46) / 20))
        return GLib.SOURCE_CONTINUE
    GLib.timeout_add(70, speak)
    return stage


def string_dropdown(items, selected=0):
    dropdown = Gtk.DropDown.new_from_strings(items)
    dropdown.set_selected(selected)
    return dropdown


# ==========================================
# JANELA
# ==========================================

class Wizard(Gtk.ApplicationWindow):

    def __init__(self, app, quick=False):
        global T
        # quick: só nome, frase, idioma e voz (aberto pela bandeja com o Notchly rodando)
        self.quick = quick and config.is_configured()
        self.cfg = config.load()
        if not config.is_configured():
            # Primeira vez: começa no idioma do sistema, se a IA o suporta
            language = system_language()
            if language:
                self.cfg["language"] = language
                self.cfg["wake_phrase"] = auto_phrase(language, self.cfg["name"])
        # A interface acompanha o idioma escolhido para a IA
        T = ui_for(self.cfg["language"])
        super().__init__(application=app, title=T["quick_title"] if self.quick else T["title"])
        self.add_css_class("wizard")
        self.set_default_size(920, 640)

        # A frase acompanha o nome enquanto for a frase padrão
        self.phrase_edited = self.cfg["wake_phrase"] != auto_phrase(self.cfg["language"], self.cfg["name"])
        self.ollama_ok = False
        self.busy = False
        self.launcher = None
        self.mics = []
        self.meter = MicMeter(lambda value: GLib.idle_add(self.on_mic_level, value))

        # Depuração: NOTCHLY_WIZARD_PAGE=n abre direto numa página
        self.index = int(os.environ.get("NOTCHLY_WIZARD_PAGE", 0))
        self.build()
        self.connect("close-request", self.on_close)

    def build(self):
        """Monta a janela com os textos de T (de novo quando o idioma muda)."""
        root = Gtk.Box()
        self.set_child(root)
        self.wrappers = {}

        # trilho lateral: marca e etapas
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, width_request=250)
        rail.add_css_class("rail")
        brand = Gtk.Box(spacing=12, margin_top=28, margin_start=24, margin_end=24, margin_bottom=26)
        logo = logo_path()
        if logo:
            image = Gtk.Image.new_from_file(str(logo))
            image.set_pixel_size(38)
            brand.append(image)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        names.append(label(APP_NAME, "brand", wrap=False))
        names.append(label(T["setup_tag"], "brand-tag", wrap=False))
        brand.append(names)
        rail.append(brand)
        self.steps_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=14, margin_end=14)
        self.steps_bar.add_css_class("steps")
        rail.append(self.steps_bar)
        rail.append(Gtk.Box(vexpand=True))
        rail.append(label("notchly.enz0rd.com", "site", wrap=False, xalign=0.0))
        rail.get_last_child().set_margin_start(24)
        rail.get_last_child().set_margin_bottom(22)
        root.append(rail)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        root.append(main)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               transition_duration=320, vexpand=True)
        main.append(self.stack)

        nav = Gtk.Box(spacing=12)
        nav.add_css_class("nav")
        for side in ("start", "end"):
            getattr(nav, f"set_margin_{side}")(0)
        inner = Gtk.Box(spacing=12, hexpand=True, margin_top=16, margin_bottom=18, margin_start=40, margin_end=40)
        nav.append(inner)
        self.back_btn = pill(T["back"])
        self.back_btn.connect("clicked", lambda *_: self.go(-1))
        self.status = label("", "hint bad")
        self.status.set_hexpand(True)
        self.status.set_valign(Gtk.Align.CENTER)
        self.next_btn = pill(T["next"], primary=True)
        self.next_btn.connect("clicked", lambda *_: self.go(+1))
        inner.append(self.back_btn)
        inner.append(self.status)
        inner.append(self.next_btn)
        main.append(nav)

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
            self.stack.add_named(self.wrappers.get(widget, widget), name)
        self.show_page()

    def switch_ui_language(self):
        """Refaz a janela no idioma escolhido, mantendo tudo o que já foi preenchido."""
        global T
        if not hasattr(self, "options_ready"):
            return GLib.SOURCE_REMOVE
        kept = {"autostart": self.autostart_cb.get_active(), "menu": self.menu_cb.get_active(),
                "old": self.old_cb.get_active() if self.old_cb else None}
        self.cfg = self.collect()
        T = ui_for(self.cfg["language"])
        self.set_title(T["quick_title"] if self.quick else T["title"])
        self.meter.stop()
        self.mics = []          # "Padrão do sistema" também muda de idioma
        self.build()
        self.autostart_cb.set_active(kept["autostart"])
        self.menu_cb.set_active(kept["menu"])
        if self.old_cb is not None and kept["old"] is not None:
            self.old_cb.set_active(kept["old"])
        if getattr(self, "installed_models", None):
            for name in self.installed_models:
                self.model_entry.append_text(name)
        return GLib.SOURCE_REMOVE

    # ---------- páginas ----------

    def page(self, heading, key=None):
        """Página com rolagem (as opções passam da altura da janela)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                      margin_top=34, margin_bottom=24, margin_start=40, margin_end=40)
        if key in STEP_PAGES and not self.quick:
            box.append(label(T["step_of"].format(n=STEP_PAGES.index(key) + 1,
                                                 total=len(STEP_PAGES)).upper(), "eyebrow"))
        title = label(heading, "heading")
        title.set_margin_bottom(6)
        box.append(title)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroll.set_child(box)
        self.wrappers[box] = scroll
        return box

    def page_welcome(self):
        box = self.page(T["welcome_h"])
        box.prepend(notch_stage("listening", T["listening"]))
        box.get_first_child().set_margin_bottom(22)
        box.append(label(T["welcome_p"], "lead"))
        return box

    def page_name(self):
        box = self.page(T["name_h"], "name")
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
        box = self.page(T["voice_h"], "voice")
        box.append(label(T["voice"], "field-label"))
        row = Gtk.Box(spacing=8)
        self.voice_dd = Gtk.DropDown()
        self.voice_dd.set_hexpand(True)
        row.append(self.voice_dd)
        self.preview_btn = pill("▶  " + T["preview"])
        self.preview_btn.connect("clicked", self.on_preview)
        row.append(self.preview_btn)
        box.append(row)
        self.voice_progress = Gtk.ProgressBar(visible=False)
        box.append(self.voice_progress)
        self.fill_voices()

        box.append(label(T["voice_volume"], "field-label"))
        self.volume_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 5)
        self.volume_scale.set_value(self.cfg.get("voice_volume", 100))
        self.volume_scale.add_mark(100, Gtk.PositionType.BOTTOM, None)
        self.volume_scale.set_draw_value(True)
        self.volume_scale.set_value_pos(Gtk.PositionType.RIGHT)
        if hasattr(self.volume_scale, "set_format_value_func"):    # GTK 4.10+
            self.volume_scale.set_format_value_func(lambda _scale, value: f"{value:.0f}%")
        box.append(self.volume_scale)

        box.append(label(T["mic"], "field-label"))
        self.mic_dd = Gtk.DropDown()
        self.mic_dd.connect("notify::selected", lambda *_: self.restart_meter())
        box.append(self.mic_dd)
        self.level = Gtk.LevelBar(min_value=0, max_value=1, margin_top=8)
        box.append(self.level)
        box.append(label(T["mic_hint"], "hint"))
        return box

    def page_ai(self):
        box = self.page(T["ai_h"], "ai")
        box.append(label(T["provider"], "field-label"))
        self.provider_keys = ["ollama", "claude_code"]
        current = self.cfg.get("ai_provider", "ollama")
        self.provider_dd = string_dropdown([T["provider_ollama"], T["provider_claude"]],
                                           self.provider_keys.index(current) if current in self.provider_keys else 0)
        self.provider_dd.connect("notify::selected", lambda *_: self.on_provider_changed())
        box.append(self.provider_dd)

        # Claude Code do usuário: o login é feito pelo próprio CLI, num terminal
        self.claude_ok = False
        self.claude_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=4)
        self.claude_label = label("", "body")
        self.claude_label.set_selectable(True)
        self.claude_box.append(self.claude_label)
        claude_row = Gtk.Box(spacing=8, margin_top=4)
        self.claude_login_btn = pill(T["claude_login_btn"], small=True)
        self.claude_login_btn.connect("clicked", self.on_claude_login)
        claude_retry = pill(T["ollama_retry"], small=True)
        claude_retry.connect("clicked", lambda *_: self.check_claude())
        claude_row.append(self.claude_login_btn)
        claude_row.append(claude_retry)
        self.claude_box.append(claude_row)
        self.claude_box.append(label(T["claude_model"], "field-label"))
        self.claude_model_entry = Gtk.ComboBoxText.new_with_entry()
        for alias in ("sonnet", "opus", "haiku"):
            self.claude_model_entry.append_text(alias)
        self.claude_model_entry.get_child().set_text(self.cfg.get("claude_code_model") or "sonnet")
        self.claude_box.append(self.claude_model_entry)
        self.claude_box.append(label(T["claude_hint"], "hint"))
        self.claude_box.set_visible(current == "claude_code")
        box.append(self.claude_box)

        self.ollama_label = label("", "body")
        self.ollama_label.set_margin_top(8)
        box.append(self.ollama_label)
        row = Gtk.Box(spacing=8)
        self.ollama_install_btn = pill(T["ollama_install"], small=True)
        self.ollama_install_btn.connect("clicked", self.on_install_ollama)
        retry = pill(T["ollama_retry"], small=True)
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
        box = self.page(T["options_h"], "options")
        # Ao reconfigurar, mantém o que já estava instalado
        first = not config.is_configured()
        config_home, data_home = xdg_config_home(), xdg_data_home()
        has_notch, notch_hint, hint_values = notch_support()
        system = card()
        row, self.autostart_cb = setting_row(
            T["autostart"], first or (config_home / "autostart" / f"{APP_ID}.desktop").exists(), first=True)
        system.append(row)
        row, self.menu_cb = setting_row(
            T["menu"], first or (data_home / "applications" / f"{APP_ID}.desktop").exists())
        system.append(row)
        row, self.notch_cb = setting_row(T["notch"], self.cfg["notch"] and has_notch,
                                         hint=None if has_notch else T[notch_hint].format(**hint_values),
                                         sensitive=has_notch)
        system.append(row)
        row, self.update_cb = setting_row(T["auto_update"], self.cfg.get("auto_update", True))
        system.append(row)
        row, self.alerts_cb = setting_row(T["alerts"], self.cfg.get("monitor_alerts", True))
        system.append(row)
        box.append(system)

        actions = card()
        actions.set_margin_top(14)
        row, self.commands_cb = setting_row(T["commands"], self.cfg["allow_commands"], first=True)
        actions.append(row)
        row, self.auto_cb = setting_row(T["auto_mode"], self.cfg.get("auto_mode", False), hint=T["auto_mode_hint"])
        self.commands_cb.bind_property("active", self.auto_cb, "sensitive", 2)  # SYNC_CREATE
        actions.append(row)
        row, self.computer_cb = setting_row(T["computer"], self.cfg.get("computer_control", True))
        actions.append(row)
        box.append(actions)

        box.append(label(T["search_h"], "hint", wrap=True))
        box.get_last_child().set_margin_top(18)
        self.searxng_entry = Gtk.Entry(text=self.cfg.get("searxng_url", ""), placeholder_text=T["searxng"])
        self.brave_entry = Gtk.PasswordEntry(text=self.cfg.get("brave_api_key", ""), show_peek_icon=True,
                                             placeholder_text=T["brave_key"])
        self.searxng_entry.set_margin_top(6)
        self.brave_entry.set_margin_top(8)
        box.append(self.searxng_entry)
        box.append(self.brave_entry)

        self.old_autostart = old_jarvis_autostart()
        self.old_cb = None
        if self.old_autostart:
            old = card()
            old.set_margin_top(14)
            row, self.old_cb = setting_row(
                T["old_jarvis"].format(file=", ".join(p.name for p in self.old_autostart)), first, first=True)
            old.append(row)
            box.append(old)

        if RUNNING_FROM_APPIMAGE:
            box.append(label(T["location"].format(path=install_path()), "hint"))
            box.get_last_child().set_margin_top(14)
        self.options_ready = True
        return box

    def page_summary(self):
        box = self.page(T["summary_h"], "summary")
        self.summary_card = card()
        box.append(self.summary_card)
        self.summary_total = label("", "total")
        box.append(self.summary_total)
        return box

    def page_install(self):
        box = self.page(T["installing_h"])
        self.install_rows = {}
        rows = card()
        for i, key in enumerate(INSTALL_STEPS):
            row = Gtk.Box(spacing=14)
            row.add_css_class("kv")
            if i:
                row.add_css_class("sep")
            icon = Gtk.Label(label=str(i + 1), valign=Gtk.Align.CENTER)
            icon.add_css_class("status-icon")
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, valign=Gtk.Align.CENTER)
            title = label(T[f"step_{key}"], "install-title")
            bar = Gtk.ProgressBar()
            texts.append(title)
            texts.append(bar)
            row.append(icon)
            row.append(texts)
            rows.append(row)
            self.install_rows[key] = (row, title, bar, icon)
        box.append(rows)
        self.install_error = label("", "error-box")
        self.install_error.set_margin_top(14)
        self.install_error.set_selectable(True)
        self.install_error.set_visible(False)
        box.append(self.install_error)
        return box

    def page_done(self):
        box = self.page(T["done_h"])
        box.prepend(notch_stage("speaking", self.cfg["name"]))
        box.get_first_child().set_margin_bottom(22)
        self.done_label = label("", "lead")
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
        for i, key in enumerate(STEP_PAGES):
            item = Gtk.Box(spacing=12)
            item.add_css_class("step")
            step = i + 1   # as etapas são as páginas 1..5 (0 é a de boas-vindas)
            done = self.index > step
            dot = Gtk.Label(label="✓" if done else str(step), valign=Gtk.Align.CENTER)
            dot.add_css_class("step-dot")
            item.append(dot)
            item.append(label(T[f"{key}_h"], "step-title", wrap=False))
            if step == self.index:
                item.add_css_class("current")
            elif done:
                item.add_css_class("done")
            self.steps_bar.append(item)

        if name == "voice":
            self.fill_mics()
            self.restart_meter()
        else:
            self.meter.stop()
        if name == "ai":
            self.check_ollama()
            if self.provider() == "claude_code":
                self.check_claude()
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
            if name == "ai" and self.provider() == "claude_code" and not self.claude_ok:
                self.status.set_text(T["claude_needed"])
                return
            if name == "ai" and self.provider() == "ollama" and not self.ollama_ok:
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
        if ui_for(self.language()) is not T:
            # Fora do sinal: a janela é refeita e este seletor é substituído
            GLib.idle_add(self.switch_ui_language)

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
        if phrase_too_short(phrase):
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
        volume = str(round(self.volume_scale.get_value()))
        self.preview_btn.set_sensitive(False)
        self.voice_progress.set_visible(True)
        self.voice_progress.set_fraction(0.0)
        self.status.set_text(T["preview_dl"])

        def work():
            try:
                ensure_voice(voice, lambda f: GLib.idle_add(self.voice_progress.set_fraction, f))
                GLib.idle_add(self.status.set_text, "")
                result = bundled("preview-voice", voice["id"], text, self.language(), volume)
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
        self.mics = list_microphones(T["mic_default"])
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
            install_ollama()
            time.sleep(2)
            GLib.idle_add(self.check_ollama)
            GLib.idle_add(self.ollama_install_btn.set_sensitive, True)

        threading.Thread(target=work, daemon=True).start()

    def model(self):
        return self.model_entry.get_child().get_text().strip() or SUGGESTED_LLMS[0]

    def provider(self):
        return self.provider_keys[self.provider_dd.get_selected()]

    def claude_model(self):
        return self.claude_model_entry.get_child().get_text().strip() or "sonnet"

    def on_provider_changed(self):
        claude = self.provider() == "claude_code"
        self.claude_box.set_visible(claude)
        self.status.set_text("")
        if claude:
            self.check_claude()

    def check_claude(self, then=None):
        from notchly import claude_code

        setting = self.cfg.get("claude_code_executable", "")

        def work():
            GLib.idle_add(done, claude_code.diagnose(setting))

        def done(info):
            self.claude_ok = info["installed"] and info["logged_in"]
            version = info.get("version") or "?"
            if not info["installed"]:
                text = T["claude_missing_ui"].format(url=claude_code.INSTALL_URL)
            elif not info["logged_in"]:
                text = T["claude_logged_out"].format(version=version)
            elif info["method"] == "claude.ai":
                text = T["claude_ok"].format(version=version, plan=info["plan"] or "?")
            else:
                text = T["claude_api"].format(version=version)
            self.claude_label.set_text(text)
            for css, on in (("ok", self.claude_ok), ("bad", not self.claude_ok)):
                (self.claude_label.add_css_class if on else self.claude_label.remove_css_class)(css)
            self.claude_login_btn.set_visible(info["installed"] and not self.claude_ok)
            if then is not None:
                then(info)

        threading.Thread(target=work, daemon=True).start()

    def on_claude_login(self, *_):
        from notchly import claude_code

        try:
            claude_code.start_login(self.cfg.get("claude_code_executable", ""))
        except claude_code.ClaudeCodeError as error:
            self.status.set_text(T["error"].format(error=error))
            return
        # Confere a cada 3 s, por até 3 minutos, se o login no terminal terminou
        tries = [60]

        def poll():
            tries[0] -= 1
            self.check_claude(then=lambda info: None)
            return GLib.SOURCE_CONTINUE if tries[0] > 0 and not self.claude_ok else GLib.SOURCE_REMOVE

        GLib.timeout_add_seconds(3, poll)

    # ---------- resumo e instalação ----------

    def fill_summary(self):
        if self.provider() == "ollama" and not hasattr(self, "installed_models"):
            try:
                tags = ollama_get(self.cfg["ollama_url"], "/api/tags", timeout=2)
                self.installed_models = [m["name"] for m in tags.get("models", [])]
            except Exception:
                self.installed_models = []
        self.show_summary(*summary_lines(T, self.collect(), self.voice(), getattr(self, "installed_models", [])))

    def show_summary(self, lines, total):
        child = self.summary_card.get_first_child()
        while child:
            self.summary_card.remove(child)
            child = self.summary_card.get_first_child()
        for i, (key, value) in enumerate(lines):
            row = Gtk.Box(spacing=18)
            row.add_css_class("kv")
            if i:
                row.add_css_class("sep")
            row.append(label(key, "kv-key", wrap=False))
            row.append(Gtk.Box(hexpand=True))
            value_label = label(value, "kv-value", wrap=True, xalign=1.0)
            value_label.set_selectable(True)
            row.append(value_label)
            self.summary_card.append(row)
        self.summary_total.set_text(total)
        self.summary_total.set_visible(bool(total))

    def collect(self):
        return build_config(self.cfg, {
            "name": self.name_entry.get_text(),
            "language": self.language(),
            "wake_phrase": self.phrase(),
            "voice": self.voice()["id"],
            "voice_volume": round(self.volume_scale.get_value()),
            "microphone": self.microphone(),
            "whisper_model": self.whisper_keys[self.whisper_dd.get_selected()],
            "ollama_model": self.model(),
            "ai_provider": self.provider(),
            "claude_code_model": self.claude_model(),
            "allow_commands": self.commands_cb.get_active(),
            "computer_control": self.computer_cb.get_active(),
            "auto_mode": self.auto_cb.get_active(),
            "notch": self.notch_cb.get_active(),
            "auto_update": self.update_cb.get_active(),
            "monitor_alerts": self.alerts_cb.get_active(),
            "searxng_url": self.searxng_entry.get_text(),
            "brave_api_key": self.brave_entry.get_text(),
        })

    def start_install(self):
        cfg = self.collect()
        voice = self.voice()
        options = {"autostart": self.autostart_cb.get_active(), "menu": self.menu_cb.get_active(),
                   "old_autostart": self.old_autostart if self.old_cb and self.old_cb.get_active() else []}
        self.busy = True

        pulse_sources = {}

        def stop_pulse(key):
            source = pulse_sources.pop(key, None)
            if source is not None:
                GLib.source_remove(source)

        def mark(key, state, fraction=None):
            _, title, bar, icon = self.install_rows[key]
            icon.set_text({"run": "•", "ok": "✓", "skip": "–", "fail": "✕"}[state])
            for css in ("run", "ok", "skip", "fail"):
                (icon.add_css_class if css == state else icon.remove_css_class)(css)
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

        def work():
            launcher, error = run_install(T, cfg, voice, options,
                                          lambda *step: GLib.idle_add(mark, *step))
            GLib.idle_add(finished, launcher, error)

        def finished(launcher, error):
            self.busy = False
            if error:
                self.install_error.set_text(T["error"].format(error=error))
                self.install_error.set_visible(True)
                self.back_btn.set_visible(True)
                return
            self.launcher = launcher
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

    def start_assistant(self):
        if self.launcher:
            start_assistant(self.cfg, self.launcher)
        else:
            start_assistant(self.cfg)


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
