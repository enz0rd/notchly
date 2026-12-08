#!/usr/bin/python3
"""
Notch do assistente em Qt (experimental; o padrão ainda é notch.py, em GTK).

Mesmo protocolo JSON do notch.py pela entrada padrão; o painel está em panel_qt.py.

No Linux com Wayland usa o layer-shell-qt (pelo módulo QML org.kde.layershell,
que só funciona com o Qt do sistema). Sem ele (GNOME, X11, Windows, macOS) usa
uma janela sem borda, sempre no topo e que deixa os cliques passarem.

Teste visual:  ./notch_qt.py --demo (não envia cliques reais)
"""

import json
import math
import os
import random
import signal
import sys
import threading

from PySide6.QtCore import QElapsedTimer, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QLinearGradient,
                           QPainter, QPainterPath, QPen, QRadialGradient)
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickPaintedItem

from notch_core import (BARS, CURSOR_COLOR, DEMO_CURSOR, DEMO_STATES, SURFACE_H, SURFACE_W,
                        STATES, CursorModel, NotchModel, demo_level, mix)
from qt_common import (Ticker, layer_window, mac_hide_from_dock, mac_over_menu_bar, plain_window, rgba,
                       set_weight_axis, ui_fonts)

# Área desenhada em volta do cursor: (HOTSPOT, HOTSPOT) é a ponta da seta
CURSOR_W, CURSOR_H = 340, 56
HOTSPOT = 12


def font(families, points, weight=QFont.Weight.Normal):
    result = QFont()
    result.setFamilies(families)
    result.setPixelSize(round(points * 96 / 72))   # mesmo tamanho dos "pt" do Pango
    result.setWeight(weight)
    set_weight_axis(result, weight.value)
    return result


def arc(path, cx, cy, radius, start, sweep):
    """Arco em graus no padrão do Qt (0 = direita, 90 = topo, positivo = anti-horário)."""
    path.arcTo(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), start, sweep)


def disc(painter, x, y, radius, brush):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(brush)
    painter.drawEllipse(QPointF(x, y), radius, radius)


# ==========================================
# DESENHO
# ==========================================

def notch_path(cx, w, h):
    """Notch preso à borda superior, com 'ombros' côncavos nas pontas."""
    r = min(h * 0.48, w / 2)
    s = min(12.0, h * 0.35)  # raio dos ombros
    left = cx - w / 2
    right = cx + w / 2

    path = QPainterPath(QPointF(left - s, 0))
    arc(path, left - s, s, s, 90, -90)
    path.lineTo(left, h - r)
    arc(path, left + r, h - r, r, 180, 90)
    path.lineTo(right - r, h)
    arc(path, right - r, h - r, r, 270, 90)
    path.lineTo(right, s)
    arc(path, right + s, s, s, 180, -90)
    path.closeSubpath()
    return path


TIMER_COLOR = (1.0, 0.72, 0.30)
TIMER_H = 28


def paint_timer(painter, notch, cx):
    """Contagem regressiva: um mini notch quando ele está escondido, uma pílula abaixo quando aberto."""
    text = notch.timer_text()
    if not text:
        return
    shown = min(max(notch.alpha.value, 0.0), 1.0)
    face = font(ui_fonts("Inter", "Cantarell", "sans-serif"), 10, QFont.Weight.DemiBold)
    metrics = QFontMetricsF(face)
    width = metrics.horizontalAdvance(text) + 44
    detail = min(max(notch.detail_alpha.value, 0.0), 1.0) if notch.detail else 0.0
    for attached, alpha, top in ((True, 1.0 - shown, 0.0),
                                 (False, shown * (1.0 - detail), max(notch.h.value, 0.0) + 8)):
        if alpha < 0.01:
            continue
        if attached:
            body = notch_path(cx, width, TIMER_H)
        else:
            body = QPainterPath()
            body.addRoundedRect(QRectF(cx - width / 2, top, width, TIMER_H - 4), 12, 12)
        mid = top + (TIMER_H if attached else TIMER_H - 4) / 2
        painter.fillPath(body, rgba(0, 0, 0, 0.95 * alpha))
        painter.strokePath(body, QPen(rgba(*TIMER_COLOR, 0.3 * alpha), 1.0))
        left = cx - width / 2 + 16
        # Reloginho: um anel com um ponteiro
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rgba(*TIMER_COLOR, alpha), 1.6))
        painter.drawEllipse(QPointF(left, mid), 6, 6)
        painter.drawLine(QPointF(left, mid), QPointF(left, mid - 3.5))
        painter.drawLine(QPointF(left, mid), QPointF(left + 2.8, mid))
        painter.setFont(face)
        painter.setPen(rgba(1, 1, 1, 0.92 * alpha))
        painter.drawText(QPointF(left + 14, mid - metrics.height() / 2 + metrics.ascent()), text)


def paint_notch(painter, notch, width):
    paint_timer(painter, notch, width / 2)
    alpha = min(max(notch.alpha.value, 0.0), 1.0)
    h = max(notch.h.value, 0.0)
    w = max(notch.w.value, 0.0)
    if alpha < 0.005 or h < 0.5:
        return

    cx = width / 2
    r, g, b = notch.color[0]

    # Brilho externo, pulsa com a voz
    glow = (0.18 + 0.5 * notch.level) * alpha * notch.content.value
    for i in range(6, 0, -1):
        grow = i * 2.2
        painter.fillPath(notch_path(cx, w + grow * 2, h + grow), rgba(r, g, b, glow * 0.07 * (7 - i) / 6))

    # Corpo preto
    body = notch_path(cx, w, h)
    painter.fillPath(body, rgba(0, 0, 0, 0.97 * alpha))
    border = QLinearGradient(0, 0, 0, h)
    border.setColorAt(0.0, rgba(1, 1, 1, 0.0))
    border.setColorAt(1.0, rgba(r, g, b, 0.22 * alpha))
    painter.strokePath(body, QPen(border, 1.0))

    paint_detail(painter, notch, cx, h, alpha, r, g, b)

    content = min(max(notch.content.value, 0.0), 1.0) * alpha
    if content < 0.01:
        # Durante o "wake" mostra só o orbe crescendo
        if notch.state == "wake":
            paint_orb(painter, notch, cx, h / 2, h * 0.22, alpha, r, g, b)
        return

    left = cx - w / 2
    mid = h / 2

    # Orbe à esquerda
    orb_r = h * 0.2 * (1.0 + 0.25 * notch.level)
    paint_orb(painter, notch, left + h * 0.55, mid, orb_r, content, r, g, b)

    # Rótulo à direita
    text_right = cx + w / 2 - h * 0.45
    text_w = paint_label(painter, notch.label, text_right, mid, content)

    # Área central: ondas ou pontinhos
    x0 = left + h * 1.05
    x1 = text_right - text_w - h * 0.35
    if notch.state == "thinking":
        paint_dots(painter, notch, (x0 + x1) / 2, mid, h, content, r, g, b)
    else:
        paint_wave(painter, notch, x0, x1, mid, h, content, r, g, b)


def paint_orb(painter, notch, x, y, radius, alpha, r, g, b):
    if radius <= 0.5:
        return
    pulse = 0.5 + 0.5 * math.sin(notch.time * 3.0)
    halo = QRadialGradient(QPointF(x, y), radius * 2.2)
    halo.setColorAt(0, rgba(r, g, b, 0.35 * alpha * (0.6 + 0.4 * pulse)))
    halo.setColorAt(1, rgba(r, g, b, 0))
    disc(painter, x, y, radius * 2.2, halo)

    core = QRadialGradient(QPointF(x, y), radius, QPointF(x - radius * 0.35, y - radius * 0.35))
    core.setColorAt(0, rgba(1, 1, 1, alpha))
    core.setColorAt(0.45, rgba(r, g, b, alpha))
    core.setColorAt(1, rgba(r * 0.3, g * 0.3, b * 0.5, alpha))
    disc(painter, x, y, radius, core)


def paint_label(painter, label, right, mid, alpha):
    if not label:
        return 0
    face = font(ui_fonts("Inter", "Cantarell", "sans-serif"), 11, QFont.Weight.DemiBold)
    metrics = QFontMetricsF(face)
    width = metrics.horizontalAdvance(label)
    painter.setFont(face)
    painter.setPen(rgba(1, 1, 1, 0.9 * alpha))
    painter.drawText(QPointF(right - width, mid - metrics.height() / 2 + metrics.ascent()), label)
    return width


def paint_detail(painter, notch, cx, h, alpha, r, g, b):
    """Pílula embaixo do notch com a ação que está sendo executada."""
    fade = min(max(notch.detail_alpha.value, 0.0), 1.0) * alpha
    if fade < 0.01 or not notch.detail:
        return
    mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
    face = font(["JetBrains Mono", mono], 9.5)
    metrics = QFontMetricsF(face)
    pad_x, pad_y = 12, 5
    text = metrics.elidedText(notch.detail, Qt.TextElideMode.ElideRight, SURFACE_W - 24 - pad_x * 2)
    pw = metrics.horizontalAdvance(text) + pad_x * 2
    ph = metrics.height() + pad_y * 2
    x, y = cx - pw / 2, h + 8 - (1.0 - fade) * 6   # desce um pouco ao aparecer

    pill = QPainterPath()
    pill.addRoundedRect(QRectF(x, y, pw, ph), ph / 2, ph / 2)
    painter.fillPath(pill, rgba(0, 0, 0, 0.9 * fade))
    painter.strokePath(pill, QPen(rgba(r, g, b, 0.35 * fade), 1.0))
    painter.setFont(face)
    painter.setPen(rgba(mix(r, 1, 0.6), mix(g, 1, 0.6), mix(b, 1, 0.6), 0.95 * fade))
    painter.drawText(QPointF(x + pad_x, y + pad_y + metrics.ascent()), text)


def paint_wave(painter, notch, x0, x1, mid, h, alpha, r, g, b):
    span = x1 - x0
    if span < 20:
        return
    step = span / BARS
    bar_w = max(step * 0.5, 2.0)
    max_h = h * 0.62

    gradient = QLinearGradient(x0, 0, x1, 0)
    gradient.setColorAt(0.0, rgba(r, g, b, 0.55 * alpha))
    gradient.setColorAt(0.5, rgba(mix(r, 1, 0.5), mix(g, 1, 0.5), mix(b, 1, 0.5), alpha))
    gradient.setColorAt(1.0, rgba(r, g, b, 0.55 * alpha))

    bars = QPainterPath()
    bars.setFillRule(Qt.FillRule.WindingFill)
    for i, value in enumerate(notch.bars):
        bh = max(bar_w, min(value, 1.0) * max_h)
        x = x0 + i * step + (step - bar_w) / 2
        bars.addRoundedRect(QRectF(x, mid - bh / 2, bar_w, bh), bar_w / 2, bar_w / 2)
    painter.fillPath(bars, gradient)


def paint_dots(painter, notch, cx, mid, h, alpha, r, g, b):
    size = h * 0.075
    gap = size * 3.2
    for i in range(3):
        phase = notch.time * 5.0 - i * 0.7
        lift = max(0.0, math.sin(phase)) * h * 0.14
        shade = 0.45 + 0.55 * max(0.0, math.sin(phase))
        color = rgba(mix(r, 1, 0.3), mix(g, 1, 0.3), mix(b, 1, 0.3), alpha * shade)
        disc(painter, cx + (i - 1) * gap, mid - lift, size, color)


def paint_cursor(painter, cursor):
    """Desenha com a ponta da seta em (0, 0)."""
    alpha = min(max(cursor.alpha.value, 0.0), 1.0)
    if alpha < 0.01:
        return
    if cursor.pulse > 0.01:
        radius = 5 + 9 * (1 - cursor.pulse)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rgba(*CURSOR_COLOR, 0.45 * cursor.pulse * alpha), 1.3))
        painter.drawEllipse(QPointF(6, 7), radius, radius)

    shape = QPainterPath(QPointF(2, 1))
    shape.cubicTo(2, 0, 3.5, 0, 4.5, 1)
    shape.lineTo(17, 11)
    shape.cubicTo(19, 12.5, 18, 15, 16, 15)
    shape.lineTo(10.5, 15)
    shape.lineTo(13.5, 21)
    shape.cubicTo(14.5, 23, 12.5, 25, 10.5, 24)
    shape.cubicTo(9.5, 23.5, 9.2, 22.8, 8.7, 22)
    shape.lineTo(5.5, 16)
    shape.lineTo(3.2, 18.5)
    shape.cubicTo(1.5, 20, 0, 19, 0, 17)
    shape.closeSubpath()
    outline = QPen(rgba(0.02, 0.04, 0.06, 0.92 * alpha), 1.6)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.strokePath(shape, outline)
    painter.fillPath(shape, rgba(*CURSOR_COLOR, alpha))

    face = font(ui_fonts("Cantarell", "sans-serif"), 9, QFont.Weight.DemiBold)
    metrics = QFontMetricsF(face)
    text = metrics.elidedText(cursor.label, Qt.TextElideMode.ElideRight, CURSOR_W - HOTSPOT - 40)
    chip = QRectF(22, -5, metrics.horizontalAdvance(text) + 16, max(21, metrics.height() + 8))
    box = QPainterPath()
    box.addRoundedRect(chip, 6, 6)
    painter.fillPath(box, rgba(0.035, 0.045, 0.06, 0.94 * alpha))
    painter.strokePath(box, QPen(rgba(*CURSOR_COLOR, 0.68 * alpha), 1.0))
    painter.setFont(face)
    painter.setPen(rgba(0.94, 0.97, 1.0, alpha))
    painter.drawText(QPointF(chip.x() + 8, chip.y() + (chip.height() - metrics.height()) / 2
                             + metrics.ascent()), text)


# ==========================================
# ITENS E RELÓGIO DE QUADROS
# ==========================================

class NotchItem(QQuickPaintedItem):

    def __init__(self, window):
        super().__init__(window.contentItem())
        self.setWidth(SURFACE_W)
        self.setHeight(SURFACE_H)
        self.setAntialiasing(True)
        self.model = NotchModel()
        self.ticker = Ticker(self.advance_frame)
        self.model.wake = self.ticker.start

    def advance_frame(self, dt):
        running = self.model.step(dt)
        self.update()   # escondido: um último quadro limpa a janela
        return running

    def paint(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_notch(painter, self.model, SURFACE_W)


class CursorItem(QQuickPaintedItem):
    """Só a seta e o nome: o item anda pela janela de tela cheia, sem repintar a tela toda."""

    def __init__(self, window):
        super().__init__(window.contentItem())
        self.window_ = window
        self.setWidth(CURSOR_W)
        self.setHeight(CURSOR_H)
        self.setAntialiasing(True)
        self.model = CursorModel()
        self.ticker = Ticker(self.advance_frame)
        self.model.wake = self.wake

    def wake(self):
        if not self.window_.isVisible():
            self.window_.show()
        self.ticker.start()

    def advance_frame(self, dt):
        running = self.model.step(dt)
        self.setX(self.model.x.value * self.window_.width() - HOTSPOT)
        self.setY(self.model.y.value * self.window_.height() - HOTSPOT)
        self.update()
        if not running:
            self.window_.hide()   # parado, não fica uma janela de tela cheia por cima
        return running

    def paint(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(HOTSPOT, HOTSPOT)
        paint_cursor(painter, self.model)


# ==========================================
# JANELAS
# ==========================================

class NotchApp(QObject):
    message = Signal(object)
    finished = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.engine = QQmlEngine()

        wanted = os.environ.get("NOTCHLY_NOTCH_MONITOR")
        chosen = next((s for s in app.screens() if s.name() == wanted), None)
        screen = chosen or app.primaryScreen()
        layer = app.platformName().startswith("wayland")

        if layer:
            window = layer_window(self.engine, "notchly-notch", ["Top"], chosen)
            cursor_window = layer_window(self.engine, "notchly-cursor",
                                         ["Top", "Bottom", "Left", "Right"], chosen)
        else:
            window, cursor_window = plain_window(app), plain_window(app)

        area = screen.geometry()
        window.setScreen(screen)
        cursor_window.setScreen(screen)
        window.resize(SURFACE_W, SURFACE_H)
        cursor_window.resize(area.width(), area.height())
        if not layer:
            window.setPosition(area.x() + (area.width() - SURFACE_W) // 2, area.y())
            cursor_window.setPosition(area.x(), area.y())

        self.windows = (window, cursor_window)
        self.notch = NotchItem(window)
        self.cursor = CursorItem(cursor_window)
        window.show()   # a do cursor só aparece quando há o que mostrar
        if not layer and mac_over_menu_bar(app, window):
            window.setPosition(area.x() + (area.width() - SURFACE_W) // 2, area.y())

        try:
            from panel_qt import Panel
            self.panel = Panel(app, self.engine, screen, layer, follow_active=chosen is None)
        except Exception as error:   # sem o painel o notch continua funcionando
            print(f"[notch] painel indisponível: {error}", file=sys.stderr, flush=True)
            self.panel = None

        self.message.connect(self.handle, Qt.ConnectionType.QueuedConnection)
        self.finished.connect(app.quit, Qt.ConnectionType.QueuedConnection)

    # ---------------- entrada ----------------

    def handle(self, message):
        if "state" in message:
            self.notch.model.set_state(message["state"], message.get("text"))
            if self.panel is not None and message["state"] in STATES:
                self.panel.set_accent(STATES[message["state"]]["color"])
        if "level" in message:
            self.notch.model.set_level(message["level"])
        if "detail" in message:
            self.notch.model.set_detail(message["detail"])
        if "timers" in message:
            self.set_timers(message["timers"])
        if "cursor" in message:
            self.cursor.model.set_cursor(message["cursor"])
        if "panel" in message and self.panel is not None:
            self.panel.handle(message["panel"])

    def set_timers(self, timers):
        """Escondido, o notch não anima: um relógio lento redesenha a contagem."""
        self.notch.model.set_timers(timers)
        if not hasattr(self, "second_timer"):
            self.second_timer = QTimer(self)
            self.second_timer.timeout.connect(self.notch.update)
        if self.notch.model.timers:
            self.second_timer.start(500)
        else:
            self.second_timer.stop()
            self.notch.update()

    def read_stdin(self):
        sys.stdin.reconfigure(encoding="utf-8")
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("quit"):
                break
            self.message.emit(message)
        # Processo do assistente encerrou: fecha o notch
        self.finished.emit()

    # ---------------- demonstração ----------------

    def run_demo(self):
        states, cursor = [0], [0]

        def next_state():
            delay, state = DEMO_STATES[states[0] % len(DEMO_STATES)]
            states[0] += 1
            if state:
                self.notch.model.set_state(state)
                self.notch.model.set_detail("$ df -h /home" if state == "thinking" else "")
            QTimer.singleShot(int(delay * 1000), next_state)

        def fake_level():
            if self.notch.model.state in ("listening", "speaking"):
                self.notch.model.set_level(demo_level(clock.elapsed() / 1000))

        def fake_cursor():
            self.cursor.model.set_cursor(DEMO_CURSOR[cursor[0]])
            cursor[0] = (cursor[0] + 1) % len(DEMO_CURSOR)
            QTimer.singleShot(900, fake_cursor)

        clock = QElapsedTimer()
        clock.start()
        next_state()
        self.level_timer = QTimer(self)
        self.level_timer.timeout.connect(fake_level)
        self.level_timer.start(33)
        fake_cursor()


def main():
    # O GNOME não tem layer-shell: usa o XWayland, onde dá para posicionar a janela
    if "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() and os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    random.seed()
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QGuiApplication([sys.argv[0]])
    mac_hide_from_dock(app)
    app.setQuitOnLastWindowClosed(False)
    try:
        notch = NotchApp(app)
    except RuntimeError as error:   # Wayland sem layer-shell-qt: tenta de novo pelo XWayland
        print(f"[notch] layer-shell indisponível: {error}", file=sys.stderr, flush=True)
        if not os.environ.get("DISPLAY") or os.environ.get("QT_QPA_PLATFORM") == "xcb":
            return 1
        os.environ["QT_QPA_PLATFORM"] = "xcb"
        os.execv(sys.executable, [sys.executable, "-s", os.path.abspath(__file__), *sys.argv[1:]])

    if "--demo" in sys.argv:
        notch.run_demo()
    else:
        threading.Thread(target=notch.read_stdin, daemon=True).start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
