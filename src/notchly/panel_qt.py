"""
Painel abaixo do notch em Qt (par do panel.py, em GTK). O layout está em
panel.qml; aqui ficam o desenho especial, o ciclo de vida e a conversa com o motor.

Mesmo protocolo: recebe {"panel": ...} e responde {"panel_event": ...} pela saída.
"""

import json
import math
import sys
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import Property, QObject, QPointF, QRect, QRectF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QFontMetricsF, QGuiApplication,
                           QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QRegion)
from PySide6.QtQml import QQmlComponent, QQmlContext, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem

from notch_core import Spring, mix
from panel_core import (DEFAULT_ACCENT, DEFAULT_TIMEOUT, GLOW, MAX_HEIGHT, RADIUS, TONES, TOP_MARGIN,
                        chart_axis, fmt_number, has_confirm, palette, prepare)
from qt_common import Ticker, layer_window, plain_window, rgba, ui_fonts

QML_FILE = Path(__file__).resolve().parent / "panel.qml"


def emit(panel_id, action, **extra):
    print(json.dumps({"panel_event": {"id": panel_id, "action": action, **extra}}), flush=True)


def family(*wanted, fallback=QFontDatabase.SystemFont.GeneralFont):
    installed = set(QFontDatabase.families())
    return next((name for name in wanted if name in installed), QFontDatabase.systemFont(fallback).family())


def rounded(x, y, w, h, r):
    path = QPainterPath()
    r = max(0.0, min(r, w / 2, h / 2))
    path.addRoundedRect(QRectF(x, y, w, h), r, r)
    return path


def gradient_stops(gradient, *stops):
    for position, color in stops:
        gradient.setColorAt(position, color)
    return gradient


# ==========================================
# DESENHO (um item só, escolhido por `kind`)
# ==========================================

def paint_card(p, item, width, height, spec, accent):
    """Fundo, borda e brilho como o notch. O item inclui a margem GLOW em volta do card."""
    r, g, b = accent
    p.translate(GLOW, GLOW)
    width, height = width - 2 * GLOW, height - 2 * GLOW
    if width <= 0 or height <= 0:
        return
    for i in range(7, 0, -1):
        grow = i * 2.4
        p.fillPath(rounded(-grow, -grow * 0.5, width + 2 * grow, height + grow * 1.5, RADIUS + grow),
                   rgba(r, g, b, 0.22 * 0.06 * (8 - i) / 7))
    body = rounded(0.5, 0.5, width - 1, height - 1, RADIUS)
    p.fillPath(body, rgba(0, 0, 0, 0.97))
    border = gradient_stops(QLinearGradient(0, 0, 0, height), (0.0, rgba(r, g, b, 0.45)),
                            (0.3, rgba(r, g, b, 0.12)), (1.0, rgba(1, 1, 1, 0.05)))
    p.strokePath(body, QPen(border, 1.0))
    # luz no topo, onde o painel "sai" do notch
    light = gradient_stops(QRadialGradient(QPointF(width / 2, 0), width * 0.5),
                           (0, rgba(r, g, b, 0.15)), (1, rgba(r, g, b, 0)))
    p.fillPath(body, light)
    p.fillPath(rounded(width / 2 - 24, 0, 48, 2.5, 1.25), rgba(r, g, b, 0.9))


def paint_bar(p, item, width, height, spec, accent):
    """Barra que enche; com `levels`, âmbar acima de 75% e vermelha acima de 90%."""
    fraction = min(max(float(spec.get("fraction", 0)), 0.0), 1.0)
    p.fillPath(rounded(0, 0, width, height, height / 2), rgba(1, 1, 1, 0.07))
    fill = width * fraction * item.progress
    if fill < 1:
        return
    if spec.get("levels") and fraction >= 0.9:
        accent = TONES["danger"]
    elif spec.get("levels") and fraction >= 0.75:
        accent = TONES["warning"]
    r, g, b = accent
    fill = max(fill, height)
    path = rounded(0, 0, fill, height, height / 2)
    p.fillPath(path, gradient_stops(
        QLinearGradient(0, 0, fill, 0), (0, rgba(r * 0.55, g * 0.55, b * 0.7)),
        (1, rgba(r * 1.05 + 0.1, g * 1.05 + 0.1, b * 1.05 + 0.1))))
    p.fillPath(path, gradient_stops(
        QRadialGradient(QPointF(fill - height / 2, height / 2), height * 1.8),
        (0, rgba(1, 1, 1, 0.38)), (1, rgba(1, 1, 1, 0))))


def paint_chart(p, item, width, height, spec, accent):
    """Linha, área ou barras: desenha da esquerda para a direita e mostra o ponto sob o mouse."""
    kind = spec.get("kind", "line")
    series_list = spec.get("series") or []
    labels = spec.get("labels") or []
    unit = spec.get("unit") or ""
    if not series_list:
        return
    left, right, top, bottom = 38, 6, 30, 20
    w, h = width - left - right, height - top - bottom
    low, high, ticks = chart_axis(kind, series_list)
    span = high - low
    n = max(len(s["values"]) for s in series_list)
    colors = palette(accent, len(series_list))
    progress = item.progress
    face = QFont(item.font_family)
    face.setPixelSize(11)
    metrics = QFontMetricsF(face)

    def y_of(v):
        return top + h - (v - low) / span * h

    def x_of(i):
        if kind == "bar":
            return left + (i + 0.5) * w / max(n, 1)
        return left + i * w / max(n - 1, 1)

    def text(value, x, y, color):
        p.setPen(color)
        p.drawText(QPointF(x, y + metrics.ascent()), value)

    p.setFont(face)
    for i in range(ticks + 1):
        y = top + h * i / ticks
        p.setPen(QPen(rgba(1, 1, 1, 0.06), 1))
        p.drawLine(QPointF(left, round(y) + 0.5), QPointF(left + w, round(y) + 0.5))
        tick = fmt_number(high - span * i / ticks)
        text(tick, left - 6 - metrics.horizontalAdvance(tick), y - metrics.height() / 2, rgba(1, 1, 1, 0.4))
    if labels:
        for i in sorted({0, len(labels) // 2, len(labels) - 1}):
            tw = metrics.horizontalAdvance(labels[i])
            text(labels[i], min(max(x_of(i) - tw / 2, left), left + w - tw), top + h + 5, rgba(1, 1, 1, 0.4))

    p.save()
    p.setClipRect(QRectF(left - 6, 0, (w + 12) * progress, height))
    hover = item.hover if item.hover >= 0 else None
    if kind == "bar":
        groups = len(series_list)
        slot = w / max(n, 1)
        bar_w = max(2.0, (slot * 0.7) / groups)
        base = y_of(max(low, 0.0))
        for si, series in enumerate(series_list):
            r, g, b = colors[si]
            for i, v in enumerate(series["values"]):
                x = left + i * slot + (slot - bar_w * groups) / 2 + si * bar_w
                y = y_of(v)
                alpha = 1.0 if hover in (None, i) else 0.4
                fill = gradient_stops(QLinearGradient(0, min(y, base), 0, max(y, base) + 0.01),
                                      (0, rgba(r, g, b, alpha)),
                                      (1, rgba(r * 0.45, g * 0.45, b * 0.55, alpha * 0.85)))
                p.fillPath(rounded(x + 1, min(y, base), max(bar_w - 2, 1.5), max(abs(base - y), 1.5),
                                   min(4, bar_w / 2)), fill)
    else:
        for si, series in enumerate(series_list):
            r, g, b = colors[si]
            count = len(series["values"])
            pts = [(left + i * w / max(count - 1, 1), y_of(v)) for i, v in enumerate(series["values"])]
            if len(pts) < 2:
                continue
            line = QPainterPath(QPointF(*pts[0]))
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                mx = (x0 + x1) / 2
                line.cubicTo(mx, y0, mx, y1, x1, y1)
            if kind == "area" or len(series_list) == 1:
                under = QPainterPath(line)
                under.lineTo(pts[-1][0], top + h)
                under.lineTo(pts[0][0], top + h)
                under.closeSubpath()
                p.fillPath(under, gradient_stops(
                    QLinearGradient(0, top, 0, top + h),
                    (0, rgba(r, g, b, 0.34 if kind == "area" else 0.2)), (1, rgba(r, g, b, 0.0))))
            pen = QPen(rgba(r, g, b, 0.95), 2.2)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.strokePath(line, pen)
    p.restore()

    if hover is None or hover >= n or progress < 1.0:
        return
    x = x_of(hover)
    if kind != "bar":
        p.setPen(QPen(rgba(1, 1, 1, 0.18), 1))
        p.drawLine(QPointF(round(x) + 0.5, top), QPointF(round(x) + 0.5, top + h))
    parts = []
    for si, series in enumerate(series_list):
        if hover >= len(series["values"]):
            continue
        v = series["values"][hover]
        if kind != "bar":
            p.setPen(QPen(rgba(0, 0, 0), 1.5))
            p.setBrush(rgba(*colors[si]))
            p.drawEllipse(QPointF(x, y_of(v)), 4, 4)
        name = f"{series['name']}: " if series.get("name") and len(series_list) > 1 else ""
        parts.append(name + fmt_number(v, unit))
    title = labels[hover] if hover < len(labels) else ""
    face.setWeight(QFont.Weight.DemiBold)
    metrics = QFontMetricsF(face)
    tip = " · ".join(([title] if title else []) + parts)
    tw, th = metrics.horizontalAdvance(tip), metrics.height()
    bx = min(max(x - tw / 2 - 8, 0), width - tw - 16)
    box = rounded(bx, 2, tw + 16, th + 8, 8)
    p.fillPath(box, rgba(0.07, 0.08, 0.10, 0.97))
    p.strokePath(box, QPen(rgba(*accent, 0.55), 1))
    p.setFont(face)
    p.setPen(rgba(1, 1, 1, 0.95))
    p.drawText(QPointF(bx + 8, 6 + metrics.ascent()), tip)


def paint_orb(p, item, width, height, spec, accent):
    r, g, b = accent
    x, y, radius = width / 2, height / 2, min(width, height) / 2 - 2
    pulse = 0.5 + 0.5 * math.sin(item.progress * 3.0)   # aqui `progress` é o relógio
    p.fillRect(QRectF(0, 0, width, height), gradient_stops(
        QRadialGradient(QPointF(x, y), radius * 2),
        (0, rgba(r, g, b, 0.35 + 0.2 * pulse)), (1, rgba(r, g, b, 0))))
    core = gradient_stops(QRadialGradient(QPointF(x, y), radius, QPointF(x - radius * 0.35, y - radius * 0.35)),
                          (0, rgba(1, 1, 1)), (0.45, rgba(r, g, b)), (1, rgba(r * 0.3, g * 0.3, b * 0.5)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(core)
    p.drawEllipse(QPointF(x, y), radius, radius)


def paint_step(p, item, width, height, spec, accent):
    r, g, b = accent
    cx, cy = width / 2, 10.5
    if not spec.get("last"):
        p.setPen(QPen(rgba(1, 1, 1, 0.10), 2))
        p.drawLine(QPointF(cx, cy + 10), QPointF(cx, height + 2))
    if spec.get("done"):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rgba(r, g, b))
        p.drawEllipse(QPointF(cx, cy), 8.5, 8.5)
        check = QPainterPath(QPointF(cx - 4, cy))
        check.lineTo(cx - 1, cy + 3)
        check.lineTo(cx + 4.5, cy - 3.5)
        p.strokePath(check, QPen(rgba(0.02, 0.07, 0.1), 2))
    else:
        p.setPen(QPen(rgba(r, g, b, 0.6), 1.5))
        p.setBrush(rgba(1, 1, 1, 0.05))
        p.drawEllipse(QPointF(cx, cy), 8.5, 8.5)


def paint_picture(p, item, width, height, spec, accent):
    """Foto baixada pelo motor, recortada (como object-fit: cover) e com cantos redondos."""
    image = item.image(spec.get("path"))
    if image.isNull() or width <= 0 or height <= 0:
        return
    scale = max(width / image.width(), height / image.height())
    w, h = width / scale, height / scale
    p.setClipPath(rounded(0, 0, width, height, 10))
    p.drawImage(QRectF(0, 0, width, height), image, QRectF((image.width() - w) / 2, (image.height() - h) / 2, w, h))


PAINTERS = {"card": paint_card, "bar": paint_bar, "chart": paint_chart, "orb": paint_orb,
            "step": paint_step, "picture": paint_picture}


class Paint(QQuickPaintedItem):
    """Item desenhado em Python, usado pelo panel.qml."""

    changed = Signal()
    font_family = "sans-serif"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)
        self._kind, self._spec, self._accent = "", {}, QColor.fromRgbF(*DEFAULT_ACCENT)
        self._progress, self._hover, self._image = 0.0, -1, (None, QImage())

    def _set(self, name, value):
        if getattr(self, name) != value:
            setattr(self, name, value)
            self.changed.emit()
            self.update()

    def _set_spec(self, value):
        if hasattr(value, "toVariant"):   # objetos do QML podem chegar como QJSValue
            value = value.toVariant()
        self._set("_spec", value or {})

    kind = Property(str, lambda s: s._kind, lambda s, v: s._set("_kind", v), notify=changed)
    spec = Property("QVariant", lambda s: s._spec, _set_spec, notify=changed)
    accent = Property(QColor, lambda s: s._accent, lambda s, v: s._set("_accent", QColor(v)), notify=changed)
    progress = Property(float, lambda s: s._progress, lambda s, v: s._set("_progress", v), notify=changed)
    hover = Property(int, lambda s: s._hover, lambda s, v: s._set("_hover", v), notify=changed)

    def image(self, path):
        if path != self._image[0]:
            self._image = (path, QImage(path) if path else QImage())
        return self._image[1]

    def paint(self, painter):
        draw = PAINTERS.get(self._kind)
        if draw is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        color = self._accent
        try:
            draw(painter, self, self.width(), self.height(), self._spec,
                 (color.redF(), color.greenF(), color.blueF()))
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            print(f"[panel] desenho {self._kind}: {error}", file=sys.stderr, flush=True)


# ==========================================
# AÇÕES
# ==========================================

def open_uri(url):
    if urlparse(url).scheme in ("http", "https"):
        QDesktopServices.openUrl(QUrl(url))


def copy_text(text):
    """Área de transferência do Qt; no Plasma também pelo Klipper (o KWin só aceita
    a seleção de quem tem o foco do teclado)."""
    QGuiApplication.clipboard().setText(text)
    if not sys.platform.startswith("linux"):
        return
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusMessage
        message = QDBusMessage.createMethodCall("org.kde.klipper", "/klipper", "org.kde.klipper.klipper",
                                                "setClipboardContents")
        message.setArguments([text])
        QDBusConnection.sessionBus().send(message)
    except ImportError:
        pass


class Panel(QObject):
    """Janela do painel e seu ciclo de vida. Os @Slot são chamados pelo panel.qml."""

    def __init__(self, app, engine, screen, layer, follow_active=True):
        super().__init__()
        qmlRegisterType(Paint, "Notchly", 1, 0, "Paint")
        Paint.font_family = family(*ui_fonts("Inter", "Cantarell", "Noto Sans"))
        self.mono = family("JetBrains Mono", "Fira Code", fallback=QFontDatabase.SystemFont.FixedFont)
        self.screen, self.layer = screen, layer
        self.current = None
        self.closing = False
        self.hovered = False
        self.remaining = 0
        self.accent = self.accent_target = DEFAULT_ACCENT
        self.open = Spring(0.0, omega=14.0, zeta=0.78)
        self.clock = 0.0
        self.ticker = Ticker(self._tick)
        self.countdown = QTimer(self)
        self.countdown.setInterval(1000)
        self.countdown.timeout.connect(self._countdown)

        if layer:
            self.window = layer_window(engine, "notchly-panel", ["Top"], None if follow_active else screen,
                                       top=TOP_MARGIN - GLOW, interactive=True)
        else:
            self.window = plain_window(app, interactive=True)
        self.window.setScreen(screen)

        context = QQmlContext(engine.rootContext(), self)
        context.setContextProperty("bridge", self)
        context.setContextProperty("uiFont", Paint.font_family)
        context.setContextProperty("monoFont", self.mono)
        context.setContextProperty("glow", GLOW)
        context.setContextProperty("maxScroll", MAX_HEIGHT)
        component = QQmlComponent(engine, QUrl.fromLocalFile(str(QML_FILE)))
        self.view = component.create(context)
        if self.view is None:
            raise RuntimeError(component.errorString().strip())
        self.view.component, self.view.context = component, context
        self.view.setParentItem(self.window.contentItem())
        self.view.setProperty("accent", rgba(*self.accent))
        self.view.heightChanged.connect(self._resize)
        self.view.widthChanged.connect(self._resize)

    def _resize(self):
        width, height = math.ceil(self.view.width()), math.ceil(self.view.height())
        if width <= 0 or height <= 0:
            return
        self.window.resize(width, height)
        if not self.layer:
            area = self.screen.geometry()
            self.window.setPosition(area.x() + (area.width() - width) // 2, area.y() + TOP_MARGIN - GLOW)
        # Só o card recebe cliques: a margem do brilho deixa o clique passar
        if width > 2 * GLOW and height > 2 * GLOW:
            self.window.setMask(QRegion(QRect(GLOW, GLOW, width - 2 * GLOW, height - 2 * GLOW)))

    # ---------- cor e animação ----------

    def set_accent(self, rgb):
        """Cor do estado atual do notch; desliza até ela como no notch."""
        self.accent_target = tuple(float(c) for c in rgb)
        if self.window.isVisible():
            self.ticker.start()
        else:
            self.accent = self.accent_target
            self.view.setProperty("accent", rgba(*self.accent))

    def _tick(self, dt):
        dt = min(max(dt, 0.0), 1 / 20)
        self.clock += dt
        steps = max(1, int(dt / (1 / 240)))
        for _ in range(steps):
            self.open.step(dt / steps)
        t = 1.0 - math.exp(-dt * 6.0)
        self.accent = tuple(mix(a, b, t) for a, b in zip(self.accent, self.accent_target))
        self.view.setProperty("accent", rgba(*self.accent))
        self.view.setProperty("openness", self.open.value)
        self.view.setProperty("clock", self.clock)
        if self.closing and self.open.value < 0.02:
            self._finish_hide()
            return False
        return self.window.isVisible()   # o orbe pulsa enquanto o painel está aberto

    # ---------- ciclo de vida ----------

    def _showing(self, panel_id):
        return (self.current is not None and not self.closing and self.window.isVisible()
                and self.current.get("id") == panel_id)

    def handle(self, message):
        if not message:
            self.hide(notify=False)
            return
        if "close" in message:
            if self.current is not None and message["close"] in ("", self.current.get("id")):
                self.hide(notify=False)
            return
        if message.get("update") and not self._showing(message.get("id")):
            return   # atualização atrasada (ex.: fotos) de um painel que já saiu da tela
        try:
            self.show(message)
        except Exception as error:   # conteúdo inesperado nunca derruba o notch
            print(f"[panel] {error}", file=sys.stderr, flush=True)

    def show(self, data):
        same = self._showing(data.get("id"))
        if self.current is not None and not same and has_confirm(self.current):
            emit(self.current.get("id"), "closed")
        ready = prepare(data, self.mono)
        self.current = data
        self.closing = False
        if not same:
            if not self.window.isVisible():
                self.open.value = 0.0
                self.view.setProperty("openness", 0.0)
            self.open.velocity = 0.0
        self.open.target = 1.0
        self.view.setProperty("animate", not same)
        self.view.setProperty("panel", None)   # força o QML a remontar os blocos
        self.view.setProperty("panel", ready)
        self._resize()
        self.window.show()
        self.ticker.start()
        self._arm_timer(data)

    @Slot()
    def dismiss(self):
        """Usuário fechou (✕, Esc): numa confirmação, vale como recusar."""
        if self.current is not None and has_confirm(self.current):
            self.answer("deny")
        else:
            self.hide(notify=True)

    def hide(self, notify=True):
        self.countdown.stop()
        if self.current is not None and notify:
            emit(self.current.get("id"), "closed")
        self.current = None
        if not self.window.isVisible():
            return
        self.closing = True
        self.open.target = 0.0
        self.ticker.start()

    def _finish_hide(self):
        self.closing = False
        self.window.hide()
        self.view.setProperty("panel", None)

    def _arm_timer(self, data):
        self.countdown.stop()
        timeout = data.get("timeout", 0 if has_confirm(data) else DEFAULT_TIMEOUT)
        if timeout:
            self.remaining = int(timeout)
            self.countdown.start()

    def _countdown(self):
        if not self.hovered:
            self.remaining -= 1
        if self.remaining <= 0:
            self.hide(notify=True)

    @Slot()
    def focusPanel(self):
        """Clicar no painel dá o teclado a ele (Esc). No layer-shell o compositor já faz isso."""
        if not self.layer:
            self.window.requestActivate()

    @Slot(bool)
    def hover(self, inside):
        self.hovered = inside

    @Slot(str)
    def answer(self, action):
        if self.current is None:
            return
        panel_id = self.current.get("id")
        self.current = None   # já respondido: fechar não manda "closed"
        emit(panel_id, action)
        self.hide(notify=False)

    @Slot(str)
    def copy(self, text):
        if self.current is None:
            return
        copy_text(text)
        emit(self.current.get("id"), "copied")

    @Slot(str)
    def openLink(self, url):
        if self.current is None:
            return
        panel_id = self.current.get("id")
        open_uri(url)
        emit(panel_id, "open", url=url)
