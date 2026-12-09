#!/usr/bin/python3
"""
Instalador interativo em Qt (par do setup_wizard.py, em GTK). Textos, downloads
e passos da instalação estão em wizard_core.py; aqui fica só a janela.
"""

import math
import os
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QLinearGradient, QPainter,  # noqa: E402
                           QPalette, QPen, QPixmap, QRadialGradient)
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QFrame, QHBoxLayout,  # noqa: E402
                               QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea, QSlider,
                               QStackedWidget, QVBoxLayout, QWidget)

from notchly import config, system, setup_extras, wizard_core as core  # noqa: E402
from notchly.catalog import (APP_ID, APP_NAME, DEDICATED_WAKE, LANGUAGES, SUGGESTED_LLMS,  # noqa: E402
                             WHISPER_MODELS)
from notch_core import SURFACE_W, NotchModel  # noqa: E402
from notch_qt import paint_notch  # noqa: E402
from qt_common import Ticker, mac_activate, mac_hide_from_dock, rgba, set_weight_axis  # noqa: E402

TEXT_FONT, TITLE_FONT = "Onest", "Bricolage Grotesque"

# Mesma identidade do site e do instalador GTK. As fontes são definidas no código
# (o QSS não tem espaçamento entre letras e não aplica o peso das fontes variáveis).
STYLE = """
QWidget { color: #c9d1e0; }
QMainWindow, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }
QScrollArea { border: none; }
QLabel[role="heading"], QLabel[role="brand"], QLabel[role="field"], QLabel[role="setting"],
QLabel[role="value"] { color: #eef2f8; }
QLabel[role="eyebrow"] { color: #48c6ff; }
QLabel[role="hint"], QLabel[role="key"], QLabel[role="tag"] { color: #9ea9bf; }
QLabel[role="site"] { color: #6f7a92; }
QLabel[tone="ok"] { color: #5ee6a8; }
QLabel[tone="bad"] { color: #ff8f8f; }
QLabel:disabled { color: #5d6780; }
QLabel[role="error"] { background: rgba(229,72,77,26); border: 1px solid rgba(229,72,77,89);
    border-radius: 14px; padding: 12px 16px; color: #ffb4b4; }

QFrame[role="rail"] { background: rgba(255,255,255,5); border: none;
    border-right: 1px solid rgba(206,220,255,20); }
QFrame[role="nav"] { border: none; border-top: 1px solid rgba(206,220,255,20); }
QFrame[role="card"] { background: rgba(14,20,36,184); border: 1px solid rgba(206,220,255,26);
    border-radius: 18px; }
QFrame[role="sep"] { background: rgba(206,220,255,18); border: none; }
QFrame[role="step"] { border-radius: 12px; }
QFrame[role="step"][current="true"] { background: rgba(72,198,255,23); }

QPushButton { border-radius: 21px; min-height: 40px; padding: 0 22px; color: #eef2f8;
    background: rgba(255,255,255,8); border: 1px solid rgba(206,220,255,46); }
QPushButton:hover { background: rgba(255,255,255,20); border-color: rgba(206,220,255,71); }
QPushButton:focus { border-color: #48c6ff; }
QPushButton:disabled { color: rgba(238,242,248,110); }
QPushButton[small="true"] { border-radius: 18px; min-height: 34px; padding: 0 16px; }
QPushButton[primary="true"] { color: #03121c; background: #48c6ff; border-color: #48c6ff; }
QPushButton[primary="true"]:hover { background: #6ad2ff; border-color: #6ad2ff; }
QPushButton[primary="true"]:disabled { color: rgba(3,18,28,140); background: rgba(72,198,255,120); }

QLineEdit, QComboBox { min-height: 40px; border-radius: 12px; padding: 0 14px; color: #eef2f8;
    background: rgba(255,255,255,9); border: 1px solid rgba(206,220,255,31);
    selection-background-color: rgba(72,198,255,90); }
QLineEdit:hover, QComboBox:hover { border-color: rgba(206,220,255,56); background: rgba(255,255,255,13); }
QLineEdit:focus, QComboBox:focus, QComboBox:on { border-color: #48c6ff; }
QComboBox QLineEdit { min-height: 0; border: none; padding: 0; background: transparent; }
QComboBox::drop-down { border: none; width: 34px; }
QComboBox::down-arrow { image: url("@ARROW@"); width: 12px; height: 8px; }
QComboBox QAbstractItemView { background: #0e1424; border: 1px solid rgba(206,220,255,46);
    border-radius: 10px; padding: 6px; outline: none; selection-background-color: rgba(72,198,255,41);
    selection-color: #eef2f8; }
QComboBox QAbstractItemView::item { min-height: 32px; padding: 0 8px; }

QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,41); border-radius: 2px; min-height: 28px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
    background: none; height: 0; }
QToolTip { background: #0e1424; color: #eef2f8; border: 1px solid rgba(206,220,255,46); }
"""


def font(size, weight=400, family=TEXT_FONT, spacing=0.0):
    result = QFont(family)
    result.setPixelSize(size)
    result.setWeight(QFont.Weight(weight))
    set_weight_axis(result, weight)
    if spacing:
        result.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return result


FONTS = {
    "heading": dict(size=30, weight=700, family=TITLE_FONT, spacing=-0.6),
    "brand": dict(size=21, weight=700, family=TITLE_FONT, spacing=-0.4),
    "eyebrow": dict(size=12, weight=600, spacing=1.4),
    "field": dict(size=14, weight=600),
    "lead": dict(size=16), "body": dict(size=15), "setting": dict(size=15), "value": dict(size=15, weight=500),
    "hint": dict(size=13), "key": dict(size=14), "tag": dict(size=13), "site": dict(size=12),
    "error": dict(size=14),
}


def label(text, role="body", wrap=True):
    """QLabel sempre em texto puro: nomes, modelos e mensagens de erro nunca viram HTML."""
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setText(str(text))
    widget.setProperty("role", role)
    widget.setFont(font(**FONTS.get(role, {"size": 15})))
    widget.setWordWrap(wrap)
    return widget


def restyle(widget, name, value):
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def pill(text, primary=False, small=False):
    button = QPushButton(text.replace("&", "&&"))
    button.setProperty("primary", primary)
    button.setProperty("small", small)
    button.setFont(font(14 if small else 15, 600))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def frame(role, layout=QVBoxLayout, margins=(0, 0, 0, 0), spacing=0):
    box = QFrame()
    box.setProperty("role", role)
    inner = layout(box)
    inner.setContentsMargins(*margins)
    inner.setSpacing(spacing)
    return box


def separator():
    line = QFrame()
    line.setProperty("role", "sep")
    line.setFixedHeight(1)
    return line


class Switch(QAbstractButton):
    """Interruptor em pílula."""

    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(QSize(46, 26))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#48c6ff") if self.isChecked() else rgba(1, 1, 1, 0.12))
        p.drawRoundedRect(QRectF(0, 0, 46, 26), 13, 13)
        p.setBrush(QColor("#03121c" if self.isChecked() else "#eef2f8"))
        p.drawEllipse(QPointF(33 if self.isChecked() else 13, 13), 10, 10)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(rgba(0.28, 0.78, 1.0, 0.7), 1.5))
            p.drawRoundedRect(QRectF(0.75, 0.75, 44.5, 24.5), 12, 12)


class SettingRow(QWidget):
    """Texto e interruptor; clicar no texto também alterna."""

    def __init__(self, text, checked, hint=None, enabled=True):
        super().__init__()
        self.switch = Switch(checked)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 14, 18, 14)
        row.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.labels = [label(text, "setting")] + ([label(hint, "hint")] if hint else [])
        for widget in self.labels:
            texts.addWidget(widget)
        row.addLayout(texts, 1)
        row.addWidget(self.switch)
        self.set_enabled(enabled)

    def set_enabled(self, enabled):
        self.switch.setEnabled(enabled)
        for widget in self.labels:
            widget.setEnabled(enabled)

    def mouseReleaseEvent(self, event):
        if self.switch.isEnabled() and self.rect().contains(event.position().toPoint()):
            self.switch.toggle()


class Dot(QWidget):
    """Círculo com número ou marca: etapas do trilho e passos da instalação."""

    LOOKS = {
        "": ("#6f7a92", None, (0.81, 0.86, 1.0, 0.16), False),
        "current": ("#03121c", "#48c6ff", (0.28, 0.78, 1.0, 1.0), True),
        "done": ("#48c6ff", (0.28, 0.78, 1.0, 0.12), (0.28, 0.78, 1.0, 0.35), False),
        "run": ("#48c6ff", None, (0.28, 0.78, 1.0, 1.0), True),
        "ok": ("#03121c", "#5ee6a8", (0.37, 0.90, 0.66, 1.0), False),
        "skip": ("#9ea9bf", None, (0.81, 0.86, 1.0, 0.16), False),
        "fail": ("#ffffff", "#e5484d", (0.90, 0.28, 0.30, 1.0), False),
    }

    def __init__(self, text, state="", size=26):
        super().__init__()
        self.text, self.state, self.size_ = text, state, size
        self.setFixedSize(size + 12, size + 12)   # folga para o brilho

    def set(self, text, state):
        self.text, self.state = text, state
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        color, fill, border, glow = self.LOOKS[self.state]
        center, radius = QPointF(self.width() / 2, self.height() / 2), self.size_ / 2
        if glow:
            halo = QRadialGradient(center, radius + 6)
            halo.setColorAt(0.55, rgba(0.28, 0.78, 1.0, 0.45))
            halo.setColorAt(1.0, rgba(0.28, 0.78, 1.0, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(center, radius + 6, radius + 6)
        if fill is None:
            p.setBrush(QColor("#0b0f1c") if glow else Qt.BrushStyle.NoBrush)
        else:
            p.setBrush(QColor(fill) if isinstance(fill, str) else rgba(*fill))
        p.setPen(QPen(rgba(*border), 1))
        p.drawEllipse(center, radius - 0.5, radius - 0.5)
        p.setFont(font(12, 700))
        p.setPen(QColor(color))
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.text)


class Line(QWidget):
    """Barra fina: fração conhecida, nível do microfone ou "em andamento" (vai e volta)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self.value, self.phase = 0.0, None
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._advance)

    def set_fraction(self, value):
        self.timer.stop()
        self.phase = None
        self.value = min(max(float(value), 0.0), 1.0)
        self.update()

    def pulse(self):
        if not self.timer.isActive():
            self.phase = 0.0
            self.timer.start()

    def stop(self):
        self.timer.stop()
        self.phase = None
        self.update()

    def _advance(self):
        self.phase += 0.025
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        w, h = self.width(), self.height()
        p.setBrush(rgba(1, 1, 1, 0.06))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        if self.phase is not None:
            span = w * 0.25
            x, fill = (w - span) * abs((self.phase % 2.0) - 1.0), span
        else:
            x, fill = 0.0, w * self.value
        if fill < 1:
            return
        gradient = QLinearGradient(0, 0, w, 0)
        gradient.setColorAt(0, QColor("#48c6ff"))
        gradient.setColorAt(1, QColor("#5ee6a8"))
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(x, 0, max(fill, h), h), h / 2, h / 2)


class Stage(QWidget):
    """O notch de verdade, animado, num palco (boas-vindas e fim)."""

    def __init__(self, state, text):
        super().__init__()
        self.setFixedHeight(98)
        self.speaking = state == "speaking"
        self.started = time.monotonic()
        self.model = NotchModel()
        self.ticker = Ticker(self._step)
        self.model.wake = lambda: self.isVisible() and self.ticker.start()
        self.model.set_state(state, text)
        self.voice = QTimer(self)
        self.voice.setInterval(70)
        self.voice.timeout.connect(self._speak)

    def _step(self, dt):
        running = self.model.step(dt)
        self.update()
        return running and self.isVisible()

    def _speak(self):
        # voz sintética só para a onda se mexer
        t = time.monotonic() - self.started
        syllable = max(0.0, math.sin(t * 7.3)) * (0.55 + 0.45 * math.sin(t * 1.7))
        self.model.set_level(10 ** ((syllable * 34 - 46) / 20))

    def showEvent(self, _event):
        self.voice.start()
        self.ticker.start()

    def hideEvent(self, _event):
        self.voice.stop()
        self.ticker.stop()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(rgba(0.81, 0.86, 1.0, 0.10), 1))
        p.setBrush(QColor("#070b16"))
        p.drawRoundedRect(area, 22, 22)
        glow = QRadialGradient(QPointF(0, 0), 1.0)
        tint = (0.37, 0.90, 0.66) if self.speaking else (0.28, 0.78, 1.0)
        glow.setColorAt(0, rgba(*tint, 0.22))
        glow.setColorAt(0.8, rgba(*tint, 0.0))
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.translate(self.width() / 2, 0)
        p.scale(self.width() / 2, self.height())
        p.setBrush(glow)
        p.drawRect(QRectF(-1, 0, 2, 1))
        p.restore()
        p.translate((self.width() - SURFACE_W) / 2, 1)
        paint_notch(p, self.model, SURFACE_W)


class Background(QWidget):
    """Azul-noite com os dois clarões do site."""

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#060912"))
        w, h = self.width(), self.height()
        reach = math.hypot(w, h)
        for center, color, stop in ((QPointF(w, 0), (0.28, 0.78, 1.0, 0.16), 0.55),
                                    (QPointF(0, h), (0.65, 0.59, 1.0, 0.12), 0.5)):
            glow = QRadialGradient(center, reach)
            glow.setColorAt(0, rgba(*color))
            glow.setColorAt(stop, rgba(*color[:3], 0.0))
            p.fillRect(self.rect(), glow)


class Dispatcher(QObject):
    """Leva chamadas das threads de trabalho para a thread da interface."""

    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.ConnectionType.QueuedConnection)

    def post(self, fn, *args):
        self.call.emit(lambda: fn(*args))


def eye_icon():
    pixmap = QPixmap(36, 36)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#9ea9bf"), 2.4))
    p.drawEllipse(QPointF(18, 18), 14, 9)
    p.setBrush(QColor("#9ea9bf"))
    p.drawEllipse(QPointF(18, 18), 4, 4)
    p.end()
    return QIcon(pixmap)


def arrow_file():
    """A seta dos seletores precisa ser um arquivo para o QSS."""
    import tempfile
    folder = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    path = folder / "notchly-wizard-arrow.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="8" viewBox="0 0 12 8">'
                    '<path d="M1 1.5 6 6.5 11 1.5" fill="none" stroke="#9ea9bf" stroke-width="1.8"/></svg>')
    return path.as_posix()


def notch_available():
    """O notch Qt usa o layer-shell-qt; sem ele, uma janela no X/XWayland."""
    if not sys.platform.startswith("linux") or os.environ.get("DISPLAY"):
        return True
    component = QQmlComponent(QQmlEngine())
    component.setData(b"import org.kde.layershell 1.0\nimport QtQuick\nItem {}\n", QUrl())
    return not component.isError()


def apply_theme(app):
    for path in sorted((Path(__file__).resolve().parent / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    app.setStyle("Fusion")   # o mesmo desenho em qualquer sistema
    palette = QPalette()
    for role, color in ((QPalette.ColorRole.Window, "#060912"), (QPalette.ColorRole.Base, "#0e1424"),
                        (QPalette.ColorRole.Text, "#eef2f8"), (QPalette.ColorRole.WindowText, "#c9d1e0"),
                        (QPalette.ColorRole.Button, "#0e1424"), (QPalette.ColorRole.ButtonText, "#eef2f8"),
                        (QPalette.ColorRole.Highlight, "#48c6ff"), (QPalette.ColorRole.HighlightedText, "#03121c"),
                        (QPalette.ColorRole.PlaceholderText, "#6f7a92")):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setFont(font(15))
    app.setStyleSheet(STYLE.replace("@ARROW@", arrow_file()))


class Wizard(QMainWindow):

    def __init__(self, quick=False):
        super().__init__()
        # quick: só nome, frase, idioma e voz (aberto pela bandeja com o Notchly rodando)
        self.quick = quick and config.is_configured()
        self.cfg = config.load()
        if not config.is_configured():
            # Primeira vez: começa no idioma do sistema, se a IA o suporta
            language = core.system_language()
            if language:
                self.cfg["language"] = language
                self.cfg["wake_phrase"] = core.auto_phrase(language, self.cfg["name"])
        # A interface acompanha o idioma escolhido para a IA
        self.T = core.ui_for(self.cfg["language"])
        self.resize(920, 640)

        # A frase acompanha o nome enquanto for a frase padrão
        self.phrase_edited = self.cfg["wake_phrase"] != core.auto_phrase(self.cfg["language"], self.cfg["name"])
        self.ollama_ok = self.claude_ok = self.busy = False
        self.launcher = None
        self.installed_models = None
        self.mics = []
        self.ui = Dispatcher()
        self.meter = core.MicMeter(lambda value: self.ui.post(self.on_mic_level, value))
        self.login_poll = QTimer(self)
        self.login_poll.setInterval(3000)
        self.login_poll.timeout.connect(self.poll_login)

        # Depuração: NOTCHLY_WIZARD_PAGE=n abre direto numa página
        self.index = int(os.environ.get("NOTCHLY_WIZARD_PAGE", 0))
        self.build()

    def work(self, fn, done):
        """Roda `fn` numa thread e entrega o resultado a `done` na thread da interface."""
        threading.Thread(target=lambda: self.ui.post(done, fn()), daemon=True).start()

    # ---------- janela ----------

    def build(self):
        """Monta a janela com os textos de self.T (de novo quando o idioma muda)."""
        T = self.T
        self.setWindowTitle(T["quick_title"] if self.quick else T["title"])
        root = Background()
        columns = QHBoxLayout(root)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)

        # trilho lateral: marca e etapas
        rail = frame("rail", margins=(14, 28, 14, 22))
        rail.setFixedWidth(250)
        brand = QHBoxLayout()
        brand.setContentsMargins(10, 0, 10, 26)
        brand.setSpacing(12)
        logo = core.logo_path()
        if logo:
            image = QLabel()
            image.setPixmap(QIcon(str(logo)).pixmap(38, 38))
            brand.addWidget(image)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(APP_NAME, "brand", wrap=False))
        names.addWidget(label(T["setup_tag"], "tag", wrap=False))
        brand.addLayout(names, 1)
        rail.layout().addLayout(brand)
        self.steps_bar = QVBoxLayout()
        self.steps_bar.setSpacing(4)
        rail.layout().addLayout(self.steps_bar)
        rail.layout().addStretch(1)
        site = label("notchly.enz0rd.com", "site", wrap=False)
        site.setContentsMargins(10, 0, 0, 0)
        rail.layout().addWidget(site)
        columns.addWidget(rail)

        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        columns.addLayout(main, 1)
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)

        nav = frame("nav", QHBoxLayout, margins=(40, 16, 40, 18), spacing=12)
        self.back_btn = pill(T["back"])
        self.back_btn.clicked.connect(lambda: self.go(-1))
        self.status = label("", "hint")
        self.status.setProperty("tone", "bad")
        self.next_btn = pill(T["next"], primary=True)
        self.next_btn.clicked.connect(lambda: self.go(+1))
        nav.layout().addWidget(self.back_btn)
        nav.layout().addWidget(self.status, 1)
        nav.layout().addWidget(self.next_btn)
        main.addWidget(nav)

        builders = [("welcome", self.page_welcome), ("name", self.page_name), ("voice", self.page_voice),
                    ("ai", self.page_ai), ("options", self.page_options), ("summary", self.page_summary),
                    ("install", self.page_install), ("done", self.page_done)]
        self.pages = []
        for name, builder in builders:
            # no modo rápido as outras páginas existem (guardam os valores), mas não aparecem
            scroll = builder()
            if not self.quick or name in ("name", "voice", "install"):
                self.pages.append((name, scroll))
                self.stack.addWidget(scroll)
            else:
                scroll.setParent(root)
                scroll.hide()
        self.setCentralWidget(root)
        if self.quick:
            self.check_ollama()          # preenche os modelos instalados
        self.show_page()

    def switch_ui_language(self):
        """Refaz a janela no idioma escolhido, mantendo tudo o que já foi preenchido."""
        kept = {"autostart": self.autostart_cb.isChecked(), "menu": self.menu_cb.isChecked(),
                "old": self.old_cb.isChecked() if self.old_cb else None}
        self.cfg = self.collect()
        self.T = core.ui_for(self.cfg["language"])
        self.meter.stop()
        self.mics = []          # "Padrão do sistema" também muda de idioma
        self.build()
        self.autostart_cb.setChecked(kept["autostart"])
        self.menu_cb.setChecked(kept["menu"])
        if self.old_cb is not None and kept["old"] is not None:
            self.old_cb.setChecked(kept["old"])
        if self.installed_models:
            self.fill_models(self.installed_models)

    # ---------- páginas ----------

    def page(self, heading, key=None, stage=None):
        """Página com rolagem; devolve (rolagem, coluna onde a página põe o conteúdo)."""
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(40, 34, 40, 24)
        column.setSpacing(6)
        if stage is not None:
            column.addWidget(stage)
            column.addSpacing(22)
        if key in core.STEP_PAGES and not self.quick:
            column.addWidget(label(self.T["step_of"].format(
                n=core.STEP_PAGES.index(key) + 1, total=len(core.STEP_PAGES)).upper(), "eyebrow"))
        column.addWidget(label(heading, "heading"))
        column.addSpacing(6)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        return scroll, column

    def field(self, column, text, widget):
        column.addSpacing(10)
        column.addWidget(label(text, "field"))
        if isinstance(widget, QWidget):
            column.addWidget(widget)
        else:
            column.addLayout(widget)
        return widget

    def combo(self, items=(), current=0, editable=False):
        box = QComboBox()
        box.addItems(list(items))
        box.setEditable(editable)
        if editable:
            box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            box.setCompleter(None)
        elif current >= 0:
            box.setCurrentIndex(current)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        return box

    def page_welcome(self):
        scroll, column = self.page(self.T["welcome_h"], stage=Stage("listening", self.T["listening"]))
        column.addWidget(label(self.T["welcome_p"], "lead"))
        column.addStretch(1)
        return scroll

    def page_name(self):
        T = self.T
        scroll, column = self.page(T["name_h"], "name")
        self.lang_codes = list(LANGUAGES)
        current = self.lang_codes.index(self.cfg["language"]) if self.cfg["language"] in self.lang_codes else 0
        self.lang_dd = self.field(column, T["language"],
                                  self.combo([LANGUAGES[c]["label"] for c in self.lang_codes], current))
        self.name_entry = self.field(column, T["name"], QLineEdit(self.cfg["name"]))
        self.phrase_entry = self.field(column, T["phrase"], QLineEdit(self.cfg["wake_phrase"]))
        self.phrase_hint = label("", "hint")
        column.addWidget(self.phrase_hint)
        column.addStretch(1)
        self.lang_dd.currentIndexChanged.connect(self.on_language_changed)
        self.name_entry.textChanged.connect(self.on_name_changed)
        self.phrase_entry.textEdited.connect(lambda _text: setattr(self, "phrase_edited", True))
        self.phrase_entry.textChanged.connect(lambda _text: self.update_phrase_hint())
        self.update_phrase_hint()
        return scroll

    def page_voice(self):
        T = self.T
        scroll, column = self.page(T["voice_h"], "voice")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.voice_dd = self.combo()
        row.addWidget(self.voice_dd, 1)
        self.preview_btn = pill("▶  " + T["preview"])
        self.preview_btn.clicked.connect(self.on_preview)
        row.addWidget(self.preview_btn)
        self.field(column, T["voice"], row)
        self.voice_progress = Line()
        self.voice_progress.hide()
        column.addWidget(self.voice_progress)
        self.fill_voices()

        row = QHBoxLayout()
        row.setSpacing(8)
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 150)
        self.volume_slider.setSingleStep(5)
        self.volume_slider.setPageStep(10)
        self.volume_slider.setValue(int(self.cfg.get("voice_volume", 100)))
        volume_text = label(f"{self.volume_slider.value()}%", "hint", wrap=False)
        self.volume_slider.valueChanged.connect(lambda value: volume_text.setText(f"{value}%"))
        row.addWidget(self.volume_slider, 1)
        row.addWidget(volume_text)
        self.field(column, T["voice_volume"], row)

        self.mic_dd = self.field(column, T["mic"], self.combo())
        self.mic_dd.currentIndexChanged.connect(lambda _i: self.restart_meter())
        column.addSpacing(8)
        self.level = Line()
        column.addWidget(self.level)
        column.addWidget(label(T["mic_hint"], "hint"))
        column.addStretch(1)
        return scroll

    def page_ai(self):
        T = self.T
        scroll, column = self.page(T["ai_h"], "ai")
        self.provider_keys = ["ollama", "claude_code"]
        current = self.cfg.get("ai_provider", "ollama")
        self.provider_dd = self.field(column, T["provider"], self.combo(
            [T["provider_ollama"], T["provider_claude"]],
            self.provider_keys.index(current) if current in self.provider_keys else 0))

        # Claude Code do usuário: o login é feito pelo próprio CLI, num terminal
        self.claude_ok = False
        self.claude_box = QWidget()
        claude = QVBoxLayout(self.claude_box)
        claude.setContentsMargins(0, 4, 0, 0)
        claude.setSpacing(6)
        self.claude_label = label("", "body")
        self.claude_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        claude.addWidget(self.claude_label)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.claude_login_btn = pill(T["claude_login_btn"], small=True)
        self.claude_login_btn.clicked.connect(self.on_claude_login)
        retry = pill(T["ollama_retry"], small=True)
        retry.clicked.connect(lambda: self.check_claude())
        buttons.addWidget(self.claude_login_btn)
        buttons.addWidget(retry)
        buttons.addStretch(1)
        claude.addLayout(buttons)
        self.claude_model_entry = self.field(claude, T["claude_model"],
                                             self.combo(("sonnet", "opus", "haiku"), editable=True))
        self.claude_model_entry.setEditText(self.cfg.get("claude_code_model") or "sonnet")
        claude.addWidget(label(T["claude_hint"], "hint"))
        self.claude_box.setVisible(current == "claude_code")
        column.addWidget(self.claude_box)

        column.addSpacing(8)
        self.ollama_label = label("", "body")
        column.addWidget(self.ollama_label)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.ollama_install_btn = pill(T["ollama_install"], small=True)
        self.ollama_install_btn.clicked.connect(self.on_install_ollama)
        again = pill(T["ollama_retry"], small=True)
        again.clicked.connect(lambda: self.check_ollama())
        row.addWidget(self.ollama_install_btn)
        row.addWidget(again)
        row.addStretch(1)
        column.addLayout(row)

        self.model_entry = self.field(column, T["model"], self.combo(editable=True))
        self.model_entry.setEditText(self.cfg["ollama_model"])
        column.addWidget(label(T["model_hint"], "hint"))

        self.whisper_keys = list(WHISPER_MODELS)
        self.whisper_dd = self.field(column, T["whisper"], self.combo(
            [T[f"whisper_{k}"] for k in self.whisper_keys], self.whisper_keys.index(self.cfg["whisper_model"])))
        column.addStretch(1)
        self.provider_dd.currentIndexChanged.connect(lambda _i: self.on_provider_changed())
        return scroll

    def card(self, column, rows, top=0):
        """Cartão com uma SettingRow por tupla (texto, ligado, dica, disponível)."""
        box = frame("card")
        switches = []
        for i, (text, checked, hint, enabled) in enumerate(rows):
            if i:
                box.layout().addWidget(separator())
            row = SettingRow(text, checked, hint, enabled)
            box.layout().addWidget(row)
            switches.append(row)
        column.addSpacing(top)
        column.addWidget(box)
        return switches

    def page_options(self):
        T = self.T
        scroll, column = self.page(T["options_h"], "options")
        # Ao reconfigurar, mantém o que já estava instalado
        first = not config.is_configured()
        config_home, data_home = core.xdg_config_home(), core.xdg_data_home()
        has_notch = notch_available()
        starts = (config_home / "autostart" / f"{APP_ID}.desktop").exists() if system.LINUX \
            else setup_extras.autostart_enabled()
        autostart, menu, notch, update, alerts = self.card(column, [
            (T["autostart"], first or starts, None, True),
            (T["menu"], first or (data_home / "applications" / f"{APP_ID}.desktop").exists(), None, True),
            (T["notch"], bool(self.cfg["notch"] and has_notch), None if has_notch else T["notch_missing_qt"],
             has_notch),
            (T["auto_update"], self.cfg.get("auto_update", True), None, True),
            (T["alerts"], self.cfg.get("monitor_alerts", True), None, True)])
        # Fora do Linux a área da IA é um navegador, e precisa de um baseado em Chromium
        computer_hint = None
        if not system.LINUX:
            from notchly import browser_desktop
            computer_hint = T["computer_browser"] if browser_desktop.find_browser() \
                else T["computer_browser_missing"]
        commands, auto, computer = self.card(column, [
            (T["commands"], self.cfg["allow_commands"], None, True),
            (T["auto_mode"], self.cfg.get("auto_mode", False), T["auto_mode_hint"], self.cfg["allow_commands"]),
            (T["computer"], self.cfg.get("computer_control", True), computer_hint, True)], top=14)
        commands.switch.toggled.connect(auto.set_enabled)
        if not system.LINUX:    # o que não existe fora do Linux não aparece
            box = menu.parentWidget().layout()
            box.itemAt(box.indexOf(menu) - 1).widget().hide()    # a linha divisória de cima
            menu.hide()
        self.autostart_cb, self.menu_cb, self.notch_cb = autostart.switch, menu.switch, notch.switch
        self.update_cb, self.commands_cb = update.switch, commands.switch
        self.alerts_cb = alerts.switch
        self.auto_cb, self.computer_cb = auto.switch, computer.switch

        column.addSpacing(18)
        column.addWidget(label(T["search_h"], "hint"))
        self.searxng_entry = QLineEdit(self.cfg.get("searxng_url", ""))
        self.searxng_entry.setPlaceholderText(T["searxng"])
        self.brave_entry = QLineEdit(self.cfg.get("brave_api_key", ""))
        self.brave_entry.setPlaceholderText(T["brave_key"])
        self.brave_entry.setEchoMode(QLineEdit.EchoMode.Password)
        peek = self.brave_entry.addAction(eye_icon(), QLineEdit.ActionPosition.TrailingPosition)
        peek.triggered.connect(lambda: self.brave_entry.setEchoMode(
            QLineEdit.EchoMode.Normal if self.brave_entry.echoMode() == QLineEdit.EchoMode.Password
            else QLineEdit.EchoMode.Password))
        column.addWidget(self.searxng_entry)
        column.addSpacing(2)
        column.addWidget(self.brave_entry)

        self.old_autostart = core.old_jarvis_autostart()
        self.old_cb = None
        if self.old_autostart:
            old, = self.card(column, [(T["old_jarvis"].format(file=", ".join(p.name for p in self.old_autostart)),
                                       first, None, True)], top=14)
            self.old_cb = old.switch
        if core.RUNNING_FROM_APPIMAGE:
            column.addSpacing(14)
            column.addWidget(label(T["location"].format(path=core.install_path()), "hint"))
        column.addStretch(1)
        return scroll

    def page_summary(self):
        scroll, column = self.page(self.T["summary_h"], "summary")
        self.summary_card = frame("card")
        column.addWidget(self.summary_card)
        column.addSpacing(8)
        self.summary_total = label("", "key")
        column.addWidget(self.summary_total)
        column.addStretch(1)
        return scroll

    def page_install(self):
        scroll, column = self.page(self.T["installing_h"])
        self.install_rows = {}
        card = frame("card")
        for i, key in enumerate(core.INSTALL_STEPS):
            if i:
                card.layout().addWidget(separator())
            row = QHBoxLayout()
            row.setContentsMargins(12, 9, 18, 9)
            row.setSpacing(8)
            icon = Dot(str(i + 1), size=24)
            texts = QVBoxLayout()
            texts.setSpacing(8)
            texts.addWidget(label(self.T[f"step_{key}"], "body"))
            bar = Line()
            texts.addWidget(bar)
            row.addWidget(icon)
            row.addLayout(texts, 1)
            card.layout().addLayout(row)
            self.install_rows[key] = (bar, icon)
        column.addWidget(card)
        column.addSpacing(14)
        self.install_error = label("", "error")
        self.install_error.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.install_error.hide()
        column.addWidget(self.install_error)
        column.addStretch(1)
        return scroll

    def page_done(self):
        scroll, column = self.page(self.T["done_h"], stage=Stage("speaking", self.cfg["name"]))
        self.done_label = label("", "lead")
        column.addWidget(self.done_label)
        column.addStretch(1)
        return scroll

    # ---------- navegação ----------

    def page_name_at(self):
        return self.pages[self.index][0]

    def show_page(self):
        T = self.T
        name, widget = self.pages[self.index]
        self.stack.setCurrentWidget(widget)
        self.status.setText("")
        self.back_btn.setVisible(self.index > 0 and name not in ("welcome", "install", "done"))
        self.next_btn.setVisible(name != "install")
        upcoming = self.pages[self.index + 1][0] if self.index + 1 < len(self.pages) else ""
        if upcoming == "install":
            self.next_btn.setText(T["apply"] if self.quick else T["install"])
        else:
            self.next_btn.setText(T["start_now"] if name == "done" else T["next"])
        self.fill_steps()
        self.setFocus()   # sem contorno de foco no botão até o usuário usar o Tab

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

    def fill_steps(self):
        while self.steps_bar.count():
            old = self.steps_bar.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        if self.quick:
            return
        for i, key in enumerate(core.STEP_PAGES):
            step = i + 1   # as etapas são as páginas 1..5 (0 é a de boas-vindas)
            done, current = self.index > step, step == self.index
            item = frame("step", QHBoxLayout, margins=(4, 3, 10, 3), spacing=6)
            item.setProperty("current", current)
            item.layout().addWidget(Dot("✓" if done else str(step),
                                        "done" if done else "current" if current else ""))
            title = label(self.T[f"{key}_h"], "setting" if current else "key", wrap=False)
            title.setFont(font(14, 600 if current else 400))
            item.layout().addWidget(title, 1)
            self.steps_bar.addWidget(item)

    def go(self, step):
        if self.busy:
            return
        name = self.page_name_at()
        if step > 0:
            if name == "done":
                self.start_assistant()
                self.close()
                return
            if name == "name" and not self.validate_name():
                return
            if name == "ai" and self.provider() == "claude_code" and not self.claude_ok:
                self.status.setText(self.T["claude_needed"])
                return
            if name == "ai" and self.provider() == "ollama" and not self.ollama_ok and system.LINUX:
                self.status.setText(self.T["ollama_needed"])
                return
        self.index = max(0, min(self.index + step, len(self.pages) - 1))
        self.show_page()

    def closeEvent(self, event):
        self.meter.stop()
        self.login_poll.stop()
        event.accept()

    # ---------- nome e frase ----------

    def language(self):
        return self.lang_codes[self.lang_dd.currentIndex()]

    def on_language_changed(self, _index=0):
        if not self.phrase_edited:
            self.set_phrase(core.auto_phrase(self.language(), self.name_entry.text().strip()))
        self.fill_voices()
        self.update_phrase_hint()
        if core.ui_for(self.language()) is not self.T:
            # Fora do sinal: a janela é refeita e este seletor é substituído
            QTimer.singleShot(0, self.switch_ui_language)

    def on_name_changed(self, _text=""):
        if not self.phrase_edited:
            self.set_phrase(core.auto_phrase(self.language(), self.name_entry.text().strip()))

    def set_phrase(self, text):
        self.phrase_entry.setText(text.lower())

    def phrase(self):
        return " ".join(self.phrase_entry.text().lower().split())

    def hint(self, text, bad=False):
        self.phrase_hint.setText(text)
        restyle(self.phrase_hint, "tone", "bad" if bad else "")

    def update_phrase_hint(self):
        self.hint(self.T["phrase_hint_dedicated" if self.phrase() in DEDICATED_WAKE else "phrase_hint_vosk"])

    def validate_name(self):
        phrase, name = self.phrase(), self.name_entry.text().strip()
        if not name:
            return False
        if phrase in DEDICATED_WAKE:
            return True
        if core.phrase_too_short(phrase):
            self.hint(self.T["phrase_short"], bad=True)
            return False

        language = self.language()
        self.hint(self.T["phrase_checking"].format(size=LANGUAGES[language]["vosk"]["size_mb"]))
        self.busy = True
        self.next_btn.setEnabled(False)

        def check():
            try:
                return core.bundled("check-words", str(core.ensure_vosk(language)), phrase)
            except Exception as error:
                return {"error": str(error)}

        def done(result):
            self.busy = False
            self.next_btn.setEnabled(True)
            if "error" in result:
                self.hint(self.T["error"].format(error=result["error"]), bad=True)
            elif result["missing"]:
                self.hint(self.T["phrase_missing"].format(words=", ".join(result["missing"])), bad=True)
            else:
                self.hint("✓")
                self.index += 1
                self.show_page()

        self.work(check, done)
        return False

    # ---------- voz e microfone ----------

    def voices(self):
        return LANGUAGES[self.language()]["voices"]

    def fill_voices(self):
        voices = self.voices()
        ids = [v["id"] for v in voices]
        self.voice_dd.clear()
        self.voice_dd.addItems([v["label"] for v in voices])
        self.voice_dd.setCurrentIndex(ids.index(self.cfg["voice"]) if self.cfg["voice"] in ids else 0)

    def voice(self):
        return self.voices()[self.voice_dd.currentIndex()]

    def on_preview(self):
        voice, language = self.voice(), self.language()
        text = self.T["preview_text"].format(name=self.name_entry.text().strip(), phrase=self.phrase())
        volume = str(self.volume_slider.value())
        self.preview_btn.setEnabled(False)
        self.voice_progress.set_fraction(0.0)
        self.voice_progress.show()
        self.status.setText(self.T["preview_dl"])

        def speak():
            try:
                core.ensure_voice(voice, lambda f: self.ui.post(self.voice_progress.set_fraction, f))
                self.ui.post(self.status.setText, "")
                return core.bundled("preview-voice", voice["id"], text, language, volume)
            except Exception as error:
                return {"error": str(error)}

        def done(result):
            self.preview_btn.setEnabled(True)
            self.voice_progress.hide()
            if "error" in result:
                self.status.setText(self.T["error"].format(error=result["error"][:120]))

        self.work(speak, done)

    def fill_mics(self):
        if self.mics:
            return
        mics = core.list_microphones(self.T["mic_default"])
        names = [m[0] for m in mics]
        current = self.cfg.get("microphone", "")
        self.mic_dd.blockSignals(True)
        self.mic_dd.clear()
        self.mic_dd.addItems([m[1] for m in mics])
        self.mic_dd.setCurrentIndex(names.index(current) if current in names else 0)
        self.mic_dd.blockSignals(False)
        self.mics = mics

    def microphone(self):
        if not self.mics:
            return self.cfg.get("microphone", "")
        return self.mics[self.mic_dd.currentIndex()][0]

    def restart_meter(self):
        if self.pages and self.page_name_at() == "voice" and self.mics:
            self.meter.start(self.microphone())

    def on_mic_level(self, value):
        current = self.level.value
        self.level.set_fraction(value if value > current else current * 0.85 + value * 0.15)

    # ---------- IA ----------

    def fill_models(self, installed):
        typed = self.model_entry.currentText()
        self.model_entry.clear()
        self.model_entry.addItems(installed + [m for m in SUGGESTED_LLMS if m not in installed])
        self.model_entry.setEditText(typed)

    def check_ollama(self):
        url = self.cfg["ollama_url"]

        def ask():
            try:
                version = core.ollama_get(url, "/api/version").get("version", "?")
                return version, [m["name"] for m in core.ollama_get(url, "/api/tags").get("models", [])]
            except Exception:
                return None, []

        def done(result):
            version, models = result
            self.ollama_ok = version is not None
            self.ollama_label.setText(self.T["ollama_ok"].format(version=version) if self.ollama_ok
                                      else self.T["ollama_missing"].format(url=url)
                                      + ("" if system.LINUX else " " + self.T["ollama_auto"]))
            restyle(self.ollama_label, "tone", "ok" if self.ollama_ok else "bad")
            self.ollama_install_btn.setVisible(not self.ollama_ok and core.shutil.which("ollama") is None)
            self.installed_models = models
            self.fill_models(models)

        self.work(ask, done)

    def on_install_ollama(self):
        self.ollama_label.setText(self.T["ollama_installing"])
        self.ollama_install_btn.setEnabled(False)

        def install():
            core.install_ollama()
            time.sleep(2)

        def done(_result):
            self.ollama_install_btn.setEnabled(True)
            self.check_ollama()

        self.work(install, done)

    def model(self):
        return self.model_entry.currentText().strip() or SUGGESTED_LLMS[0]

    def provider(self):
        return self.provider_keys[self.provider_dd.currentIndex()]

    def claude_model(self):
        return self.claude_model_entry.currentText().strip() or "sonnet"

    def on_provider_changed(self):
        claude = self.provider() == "claude_code"
        self.claude_box.setVisible(claude)
        self.status.setText("")
        if claude:
            self.check_claude()

    def check_claude(self):
        from notchly import claude_code

        setting = self.cfg.get("claude_code_executable", "")

        def done(info):
            self.claude_ok = info["installed"] and info["logged_in"]
            version = info.get("version") or "?"
            if not info["installed"]:
                text = self.T["claude_missing_ui"].format(url=claude_code.INSTALL_URL)
            elif not info["logged_in"]:
                text = self.T["claude_logged_out"].format(version=version)
            elif info["method"] == "claude.ai":
                text = self.T["claude_ok"].format(version=version, plan=info["plan"] or "?")
            else:
                text = self.T["claude_api"].format(version=version)
            self.claude_label.setText(text)
            restyle(self.claude_label, "tone", "ok" if self.claude_ok else "bad")
            self.claude_login_btn.setVisible(info["installed"] and not self.claude_ok)

        self.work(lambda: claude_code.diagnose(setting), done)

    def on_claude_login(self):
        from notchly import claude_code

        try:
            claude_code.start_login(self.cfg.get("claude_code_executable", ""))
        except claude_code.ClaudeCodeError as error:
            self.status.setText(self.T["error"].format(error=error))
            return
        # Confere a cada 3 s, por até 3 minutos, se o login no terminal terminou
        self.login_tries = 60
        self.login_poll.start()

    def poll_login(self):
        self.login_tries -= 1
        if self.login_tries <= 0 or self.claude_ok:
            self.login_poll.stop()
        else:
            self.check_claude()

    # ---------- resumo e instalação ----------

    def fill_summary(self):
        if self.provider() == "ollama" and self.installed_models is None:
            try:
                tags = core.ollama_get(self.cfg["ollama_url"], "/api/tags", timeout=2)
                self.installed_models = [m["name"] for m in tags.get("models", [])]
            except Exception:
                self.installed_models = []
        lines, total = core.summary_lines(self.T, self.collect(), self.voice(), self.installed_models or [])
        old = self.summary_card.layout()
        while old.count():
            widget = old.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for i, (key, value) in enumerate(lines):
            if i:
                old.addWidget(separator())
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(18, 13, 18, 13)
            layout.setSpacing(18)
            layout.addWidget(label(key, "key", wrap=False))
            shown = label(value, "value")
            shown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            shown.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(shown, 1)
            old.addWidget(row)
        self.summary_total.setText(total)
        self.summary_total.setVisible(bool(total))

    def collect(self):
        return core.build_config(self.cfg, {
            "name": self.name_entry.text(),
            "language": self.language(),
            "wake_phrase": self.phrase(),
            "voice": self.voice()["id"],
            "voice_volume": self.volume_slider.value(),
            "microphone": self.microphone(),
            "whisper_model": self.whisper_keys[self.whisper_dd.currentIndex()],
            "ollama_model": self.model(),
            "ai_provider": self.provider(),
            "claude_code_model": self.claude_model(),
            "allow_commands": self.commands_cb.isChecked(),
            "computer_control": self.computer_cb.isChecked(),
            "auto_mode": self.auto_cb.isChecked(),
            "notch": self.notch_cb.isChecked(),
            "auto_update": self.update_cb.isChecked(),
            "monitor_alerts": self.alerts_cb.isChecked(),
            "searxng_url": self.searxng_entry.text(),
            "brave_api_key": self.brave_entry.text(),
            "ui": "qt",   # quem instala por aqui usa a interface em Qt
        })

    def mark(self, key, state, fraction=None):
        bar, icon = self.install_rows[key]
        icon.set({"run": "•", "ok": "✓", "skip": "–", "fail": "✕"}[state], state)
        if fraction is not None:
            bar.set_fraction(fraction)
        elif state == "run":
            bar.pulse()
        elif state in ("ok", "skip"):
            bar.set_fraction(1.0)
        else:
            bar.stop()

    def start_install(self):
        cfg, voice, T = self.collect(), self.voice(), self.T
        options = {"autostart": self.autostart_cb.isChecked(), "menu": self.menu_cb.isChecked(),
                   "old_autostart": self.old_autostart if self.old_cb and self.old_cb.isChecked() else []}
        self.busy = True
        self.install_error.hide()

        def done(result):
            launcher, error = result
            self.busy = False
            if error:
                self.install_error.setText(self.T["error"].format(error=error))
                self.install_error.show()
                self.back_btn.show()
                return
            self.launcher, self.cfg = launcher, cfg
            if self.quick:
                # Reinicia o Notchly com as novas opções e fecha
                self.start_assistant()
                self.close()
                return
            self.done_label.setText(self.T["done_p"].format(phrase=cfg["wake_phrase"], name=cfg["name"]))
            self.index += 1
            self.show_page()

        self.work(lambda: core.run_install(T, cfg, voice, options,
                                           lambda *step: self.ui.post(self.mark, *step)), done)

    def start_assistant(self):
        if self.launcher:
            core.start_assistant(self.cfg, self.launcher)
        else:
            core.start_assistant(self.cfg)


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication([sys.argv[0]])
    mac_hide_from_dock(app)
    if system.WINDOWS:
        app.setWindowIcon(QIcon(str(Path(__file__).resolve().parents[1] / "notchly.svg")))
        if hasattr(app.styleHints(), "setColorScheme"):      # barra de título escura, como a janela
            app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    app.setApplicationName("notchly")
    app.setApplicationDisplayName("Notchly")
    app.setDesktopFileName("notchly")
    apply_theme(app)
    window = Wizard(quick="--quick" in sys.argv)
    window.show()
    if system.MAC:      # aberto pelo app sem ícone no Dock: sem isto a janela fica atrás
        window.raise_()
        window.activateWindow()
        mac_activate(app)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
