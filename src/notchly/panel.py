"""
Painel abaixo do notch: mostra blocos visuais (números, barras, gráficos,
tabelas, listas, links com foto, textos com botão de copiar, confirmações).

Mesmo visual do notch: corpo preto, borda em degradê e brilho na cor do estado
atual (ouvindo, pensando, falando), que desliza suavemente quando muda. Abre e
fecha com mola; os blocos entram em cascata; barras e gráficos se desenham.

Roda no processo do notch (GTK4 + layer-shell). Recebe do motor:
  {"panel": {"id": "p1", "title": "...", "blocks": [...], "labels": {...}, "timeout": 120}}
  {"panel": {"close": "p1"}}   ou   {"panel": null}   (fecha)
e responde pela saída padrão:
  {"panel_event": {"id": "p1", "action": "approve" | "deny" | "closed" | "copied" | "open"}}
Os blocos chegam já validados por panel_blocks.sanitize() no motor.
"""

import colorsys
import html
import json
import math
import re
import sys
from urllib.parse import urlparse

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Graphene, Gtk, Pango, PangoCairo  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

WIDTH = 480
WIDE = 600
GLOW = 22                 # espaço em volta do card para o brilho
TOP_MARGIN = 104          # logo abaixo do notch e da linha de detalhe
MAX_HEIGHT = 560
DEFAULT_TIMEOUT = 120     # segundos até sumir sozinho (pausa com o mouse em cima)
RADIUS = 22
STAGGER = 0.045           # atraso entre a entrada de um bloco e o próximo
DEFAULT_ACCENT = (0.35, 0.80, 1.00)
TONES = {"info": None, "success": (0.45, 1.00, 0.70), "warning": (1.00, 0.74, 0.30),
         "danger": (1.00, 0.42, 0.42)}
FONT = "Inter, Cantarell, 'Noto Sans', Sans"
MONO = "'JetBrains Mono', 'Fira Code', Monospace"

CSS = """
.np-card { font-family: %(font)s; color: rgba(255,255,255,0.92); }
.np-card label { color: rgba(255,255,255,0.92); }
.np-title { font-weight: 650; font-size: 14.5px; letter-spacing: 0.1px; }
.np-body { font-size: 13px; }
.np-large { font-size: 17px; font-weight: 600; }
.np-heading { font-size: 13.5px; font-weight: 650; }
.np-card label.np-muted { color: rgba(255,255,255,0.58); font-size: 12px; }
.np-card label.np-caption { color: rgba(255,255,255,0.45); font-size: 11px; }
.np-card label.np-host { color: @np_accent; font-size: 11px; font-weight: 600; }
.np-card label.np-value { font-feature-settings: "tnum"; font-size: 12px; color: rgba(255,255,255,0.78); }
.np-stat-value { font-size: 24px; font-weight: 700; font-feature-settings: "tnum"; letter-spacing: -0.4px; }
.np-card label.np-up { color: #6ff0b0; } .np-card label.np-down { color: #ff8a8a; }
.np-mono { font-family: %(mono)s; font-size: 12.5px; }
.np-code { background: rgba(255,255,255,0.05); border-radius: 12px; padding: 10px 12px;
           border: 1px solid rgba(255,255,255,0.06); }
.np-tile { background: rgba(255,255,255,0.045); border-radius: 14px; padding: 10px 12px;
           border: 1px solid rgba(255,255,255,0.05); }
.np-card label.np-chip { background: alpha(@np_accent, 0.14); color: @np_accent; border-radius: 999px;
           padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
.np-callout { border-radius: 12px; padding: 10px 12px; }
.np-card button { border-radius: 11px; padding: 6px 14px; border: none; box-shadow: none;
                  background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.92);
                  transition: background-color 180ms ease, color 180ms ease; }
.np-card button:hover { background: rgba(255,255,255,0.14); }
.np-card button.np-accent { background: @np_accent; color: #04121a; font-weight: 700; }
.np-card button.np-accent:hover { background: shade(@np_accent, 1.12); }
.np-card button.np-danger { background: #e5484d; color: #ffffff; font-weight: 700; }
.np-card button.np-danger:hover { background: #f2555a; }
.np-card button.np-close { padding: 2px 8px; background: transparent; color: rgba(255,255,255,0.5); }
.np-card button.np-close:hover { background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.9); }
.np-card button.np-link { padding: 8px; border-radius: 14px; background: rgba(255,255,255,0.04);
                          border: 1px solid rgba(255,255,255,0.05); }
.np-card button.np-link:hover { background: alpha(@np_accent, 0.10); border-color: alpha(@np_accent, 0.30); }
.np-card button.np-mini { padding: 2px 8px; font-size: 11px; background: rgba(255,255,255,0.06); }
.np-thumb { border-radius: 10px; }
.np-row-sep { background: rgba(255,255,255,0.07); min-height: 1px; }
.np-card scrolledwindow, .np-card viewport { background: transparent; }
.np-card scrollbar { background: transparent; }
.np-card scrollbar slider { background: rgba(255,255,255,0.18); min-width: 4px; min-height: 24px;
                            margin: 0; padding: 0; border: none; border-radius: 4px; }
window.np-window { background: transparent; }
"""


# ---------------- utilidades ----------------

def emit(panel_id, action, **extra):
    print(json.dumps({"panel_event": {"id": panel_id, "action": action, **extra}}), flush=True)


def markup(text):
    """Texto seguro para o Pango, com **negrito** e `código`."""
    safe = html.escape(str(text), quote=False)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)
    return re.sub(r"`([^`]+)`", r"<tt>\1</tt>", safe)


def label(text, *classes, wrap=False, lines=0, xalign=0.0, selectable=False, use_markup=False):
    widget = Gtk.Label(xalign=xalign)
    if use_markup:
        widget.set_markup(markup(text))
    else:
        widget.set_text(str(text))
    for css in classes:
        widget.add_css_class(css)
    if wrap or lines:
        widget.set_wrap(True)
        widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if lines:
        widget.set_lines(lines)
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    widget.set_selectable(selectable)
    return widget


def open_uri(url):
    if urlparse(url).scheme not in ("http", "https"):
        return
    try:
        Gtk.UriLauncher.new(url).launch(None, None, None, None)
    except (AttributeError, GLib.Error):
        Gio.AppInfo.launch_default_for_uri(url, None)


def copy_text(text):
    """Área de transferência do GTK; no Plasma também pelo Klipper (o KWin só aceita
    a seleção de quem tem o foco do teclado)."""
    try:
        Gdk.Display.get_default().get_clipboard().set_content(Gdk.ContentProvider.new_for_value(text))
    except (TypeError, GLib.Error):
        pass
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        bus.call_sync("org.kde.klipper", "/klipper", "org.kde.klipper.klipper", "setClipboardContents",
                      GLib.Variant("(s)", (text,)), None, Gio.DBusCallFlags.NONE, 1000, None)
    except GLib.Error:
        pass


def rounded(cr, x, y, w, h, r):
    r = max(0.0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def mix(a, b, t):
    return a + (b - a) * t


def palette(accent, count):
    """Cores das séries de um gráfico: o destaque do notch e variações de matiz."""
    h, l, s = colorsys.rgb_to_hls(*accent)
    shifts = (0.0, 0.13, -0.11, 0.26)
    return [colorsys.hls_to_rgb((h + shifts[i % 4]) % 1.0, min(0.72, l + 0.04 * i), s) for i in range(count)]


def nice_range(low, high, steps=2):
    """Arredonda o eixo para valores redondos (1, 2, 2.5, 5 × 10ⁿ por divisão)."""
    raw = (high - low) / steps
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    low = math.floor(low / step) * step
    while low + step * steps < high:
        step = next(m * power for m in (1, 2, 2.5, 5, 10, 20, 25, 50, 100) if m * power > step)
        low = math.floor(low / step) * step
    return low, low + step * steps


def fmt_number(value, unit=""):
    if float(value).is_integer():
        text = f"{value:,.0f}".replace(",", " ")
    elif abs(value) < 10:
        text = f"{value:.2f}".rstrip("0").rstrip(".")
    else:
        text = f"{value:.1f}"
    if not unit:
        return text
    return f"{text}{unit}" if unit in ("%", "°", "°C") else f"{text} {unit}"


THUMB_W, THUMB_H = 92, 70


def picture_texture(path, width, height=None):
    """Textura recortada (como object-fit: cover). Sem `height`, mantém a proporção."""
    if not path:
        return None
    try:
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        except GLib.Error:
            pixbuf = Gdk.pixbuf_get_from_texture(Gdk.Texture.new_from_filename(path))
        if pixbuf is None:
            return None
        if height is None:
            height = min(260, max(80, round(pixbuf.get_height() * width / pixbuf.get_width())))
        scale = max(width / pixbuf.get_width(), height / pixbuf.get_height())
        w = max(width, round(pixbuf.get_width() * scale))
        h = max(height, round(pixbuf.get_height() * scale))
        scaled = pixbuf.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
        return Gdk.Texture.new_for_pixbuf(scaled.new_subpixbuf((w - width) // 2, (h - height) // 2, width, height))
    except (GLib.Error, ValueError, ZeroDivisionError, TypeError):
        return None


class Spring:
    """Mola amortecida (mesma física do notch)."""

    def __init__(self, value, omega=14.0, zeta=0.78):
        self.value = self.target = value
        self.velocity = 0.0
        self.omega, self.zeta = omega, zeta

    def step(self, dt):
        accel = self.omega ** 2 * (self.target - self.value) - 2 * self.zeta * self.omega * self.velocity
        self.velocity += accel * dt
        self.value += self.velocity * dt

    @property
    def settled(self):
        return abs(self.target - self.value) < 0.002 and abs(self.velocity) < 0.002


def ease_out(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def snapshot_children(widget, snapshot):
    child = widget.get_first_child()
    while child is not None:
        widget.snapshot_child(child, snapshot)
        child = child.get_next_sibling()


# ---------------- widgets animados ----------------

class Animated:
    """Animação de 0 a 1 com atraso, avançada pelo relógio do painel."""

    def __init__(self, widget, duration=0.6, delay=0.0):
        self.widget, self.duration, self.delay = widget, duration, delay
        self.elapsed = 0.0
        self.progress = 0.0

    def step(self, dt):
        self.elapsed += dt
        self.progress = ease_out((self.elapsed - self.delay) / self.duration)
        self.widget.queue_draw()
        return self.progress < 1.0


class BlockWrap(Gtk.Box):
    """Bloco que entra subindo e aparecendo (sem mudar o layout: só o desenho)."""

    def __init__(self, child, panel, index, animate=True):
        super().__init__()
        self.append(child)
        child.set_hexpand(True)
        self.anim = Animated(self, duration=0.42, delay=0.08 + index * STAGGER)
        if animate:
            panel.animate(self.anim)
        else:
            self.anim.progress = 1.0

    def do_snapshot(self, snapshot):
        p = self.anim.progress
        if p <= 0.001:
            return
        if p >= 0.999:
            snapshot_children(self, snapshot)
            return
        snapshot.save()
        snapshot.translate(Graphene.Point().init(0, (1 - p) * 10))
        snapshot.push_opacity(p)
        snapshot_children(self, snapshot)
        snapshot.pop()
        snapshot.restore()


class Bar(Gtk.DrawingArea):
    """Barra de progresso desenhada: enche com animação, na cor do notch.
    Com `levels`, fica âmbar acima de 75% e vermelha acima de 90% (uso de recursos)."""

    def __init__(self, panel, fraction, delay=0.0, height=8, levels=True):
        super().__init__()
        self.panel, self.fraction, self.levels = panel, min(max(fraction, 0.0), 1.0), levels
        self.set_content_height(height)
        self.set_hexpand(True)
        self.anim = Animated(self, duration=0.9, delay=0.15 + delay)
        panel.animate(self.anim)
        self.set_draw_func(self.draw)

    def draw(self, _area, cr, width, height):
        rounded(cr, 0, 0, width, height, height / 2)
        cr.set_source_rgba(1, 1, 1, 0.07)
        cr.fill()
        fill = width * self.fraction * self.anim.progress
        if fill < 1:
            return
        color = self.panel.accent
        if self.levels and self.fraction >= 0.9:
            color = TONES["danger"]
        elif self.levels and self.fraction >= 0.75:
            color = TONES["warning"]
        r, g, b = color
        fill = max(fill, height)
        gradient = cairo.LinearGradient(0, 0, fill, 0)
        gradient.add_color_stop_rgba(0, r * 0.55, g * 0.55, b * 0.7, 1)
        gradient.add_color_stop_rgba(1, min(1, r * 1.05 + 0.1), min(1, g * 1.05 + 0.1), min(1, b * 1.05 + 0.1), 1)
        rounded(cr, 0, 0, fill, height, height / 2)
        cr.set_source(gradient)
        cr.fill()
        tip = cairo.RadialGradient(fill - height / 2, height / 2, 0, fill - height / 2, height / 2, height * 1.8)
        tip.add_color_stop_rgba(0, 1, 1, 1, 0.38)
        tip.add_color_stop_rgba(1, 1, 1, 1, 0)
        rounded(cr, 0, 0, fill, height, height / 2)
        cr.set_source(tip)
        cr.fill()


class Chart(Gtk.DrawingArea):
    """Gráfico de linha, área ou barras: desenha da esquerda para a direita e
    mostra o valor do ponto sob o mouse."""

    def __init__(self, panel, block):
        super().__init__()
        self.panel = panel
        self.kind = block.get("kind", "line")
        self.series = block["series"]
        self.labels = block.get("labels") or []
        self.unit = block.get("unit") or ""
        self.hover = None
        self.set_content_height(160)
        self.set_hexpand(True)
        self.anim = Animated(self, duration=1.0, delay=0.2)
        panel.animate(self.anim)
        self.set_draw_func(self.draw)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self.on_motion)
        motion.connect("leave", lambda *_: self.set_hover(None))
        self.add_controller(motion)

    def count(self):
        return max(len(s["values"]) for s in self.series)

    def geometry(self, width, height):
        left, right, top, bottom = 38, 6, 30, 20
        return left, top, width - left - right, height - top - bottom

    def x_of(self, i, left, w, n):
        if self.kind == "bar":
            return left + (i + 0.5) * w / max(n, 1)
        return left + i * w / max(n - 1, 1)

    def on_motion(self, _ctrl, x, _y):
        left, _top, w, _h = self.geometry(self.get_width(), self.get_height())
        n = self.count()
        if n < 1 or w <= 0:
            return
        if self.kind == "bar":
            index = int((x - left) // (w / n))
        else:
            index = round((x - left) / (w / max(n - 1, 1)))
        self.set_hover(index if 0 <= index < n else None)

    def set_hover(self, index):
        if index != self.hover:
            self.hover = index
            self.queue_draw()

    def text(self, cr, layout, value, x, y, alpha=0.4):
        layout.set_text(value, -1)
        cr.set_source_rgba(1, 1, 1, alpha)
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)
        return layout.get_pixel_size()

    def draw(self, _area, cr, width, height):
        left, top, w, h = self.geometry(width, height)
        values = [v for s in self.series for v in s["values"]]
        low, high = min(values), max(values)
        if self.kind == "bar" or (low >= 0 and low < 0.35 * high):
            low = min(low, 0.0)          # barras (e séries perto de zero) partem do zero
        else:
            low -= (high - low) * 0.25   # linha/área: foca na variação, sem achatar a curva
        if high == low:
            high = low + 1
        low, high, ticks = min((nice_range(low, high, n) + (n,) for n in (2, 3, 4, 5)),
                               key=lambda r: (r[1] - r[0], r[2]))   # a faixa redonda mais justa
        span = high - low
        n = self.count()
        colors = palette(self.panel.accent, len(self.series))
        progress = self.anim.progress
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string("Sans 8"))

        def y_of(v):
            return top + h - (v - low) / span * h

        for i in range(ticks + 1):
            y = top + h * i / ticks
            cr.set_source_rgba(1, 1, 1, 0.06)
            cr.set_line_width(1)
            cr.move_to(left, round(y) + 0.5)
            cr.line_to(left + w, round(y) + 0.5)
            cr.stroke()
            tick = fmt_number(high - span * i / ticks)
            layout.set_text(tick, -1)
            tw, th = layout.get_pixel_size()
            self.text(cr, layout, tick, left - 6 - tw, y - th / 2)
        if self.labels:
            for i in sorted({0, len(self.labels) // 2, len(self.labels) - 1}):
                layout.set_text(self.labels[i], -1)
                tw, _th = layout.get_pixel_size()
                x = min(max(self.x_of(i, left, w, n) - tw / 2, left), left + w - tw)
                self.text(cr, layout, self.labels[i], x, top + h + 5)

        cr.save()
        cr.rectangle(left - 6, 0, (w + 12) * progress, height)
        cr.clip()
        if self.kind == "bar":
            groups = len(self.series)
            slot = w / max(n, 1)
            bar_w = max(2.0, (slot * 0.7) / groups)
            base = y_of(max(low, 0.0))
            for si, series in enumerate(self.series):
                r, g, b = colors[si]
                for i, v in enumerate(series["values"]):
                    x = left + i * slot + (slot - bar_w * groups) / 2 + si * bar_w
                    y = y_of(v)
                    alpha = 1.0 if self.hover in (None, i) else 0.4
                    gradient = cairo.LinearGradient(0, min(y, base), 0, max(y, base))
                    gradient.add_color_stop_rgba(0, r, g, b, alpha)
                    gradient.add_color_stop_rgba(1, r * 0.45, g * 0.45, b * 0.55, alpha * 0.85)
                    rounded(cr, x + 1, min(y, base), max(bar_w - 2, 1.5), max(abs(base - y), 1.5),
                            min(4, bar_w / 2))
                    cr.set_source(gradient)
                    cr.fill()
        else:
            for si, series in enumerate(self.series):
                r, g, b = colors[si]
                count = len(series["values"])
                pts = [(left + i * w / max(count - 1, 1), y_of(v)) for i, v in enumerate(series["values"])]
                if len(pts) < 2:
                    continue

                def path(points=pts):
                    cr.move_to(*points[0])
                    for (x0, y0), (x1, y1) in zip(points, points[1:]):
                        mx = (x0 + x1) / 2
                        cr.curve_to(mx, y0, mx, y1, x1, y1)
                if self.kind == "area" or len(self.series) == 1:
                    path()
                    cr.line_to(pts[-1][0], top + h)
                    cr.line_to(pts[0][0], top + h)
                    cr.close_path()
                    fill = cairo.LinearGradient(0, top, 0, top + h)
                    fill.add_color_stop_rgba(0, r, g, b, 0.34 if self.kind == "area" else 0.2)
                    fill.add_color_stop_rgba(1, r, g, b, 0.0)
                    cr.set_source(fill)
                    cr.fill()
                path()
                cr.set_source_rgba(r, g, b, 0.95)
                cr.set_line_width(2.2)
                cr.set_line_join(cairo.LINE_JOIN_ROUND)
                cr.stroke()
        cr.restore()

        if self.hover is None or progress < 1.0:
            return
        i = self.hover
        x = self.x_of(i, left, w, n)
        if self.kind != "bar":
            cr.set_source_rgba(1, 1, 1, 0.18)
            cr.set_line_width(1)
            cr.move_to(round(x) + 0.5, top)
            cr.line_to(round(x) + 0.5, top + h)
            cr.stroke()
        parts = []
        for si, series in enumerate(self.series):
            if i >= len(series["values"]):
                continue
            v = series["values"][i]
            if self.kind != "bar":
                r, g, b = colors[si]
                cr.arc(x, y_of(v), 4, 0, math.tau)
                cr.set_source_rgba(r, g, b, 1)
                cr.fill_preserve()
                cr.set_source_rgba(0, 0, 0, 1)
                cr.set_line_width(1.5)
                cr.stroke()
            name = f"{series['name']}: " if series["name"] and len(self.series) > 1 else ""
            parts.append(name + fmt_number(v, self.unit))
        title = self.labels[i] if i < len(self.labels) else ""
        layout.set_font_description(Pango.FontDescription.from_string("Sans Semi-Bold 8.5"))
        layout.set_text(" · ".join(([title] if title else []) + parts), -1)
        tw, th = layout.get_pixel_size()
        bx = min(max(x - tw / 2 - 8, 0), width - tw - 16)
        rounded(cr, bx, 2, tw + 16, th + 8, 8)
        cr.set_source_rgba(0.07, 0.08, 0.10, 0.97)
        cr.fill_preserve()
        r, g, b = self.panel.accent
        cr.set_source_rgba(r, g, b, 0.55)
        cr.set_line_width(1)
        cr.stroke()
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.move_to(bx + 8, 6)
        PangoCairo.show_layout(cr, layout)


def circle(panel, size, color=None):
    area = Gtk.DrawingArea()
    area.set_content_width(size)
    area.set_content_height(size)

    def draw(_a, cr, w, h):
        cr.set_source_rgb(*(color or panel.accent))
        cr.arc(w / 2, h / 2, min(w, h) / 2, 0, math.tau)
        cr.fill()
    area.set_draw_func(draw)
    return area


class Orb(Gtk.DrawingArea):
    """Orbe na cor do notch (igual ao do notch), ao lado do título."""

    def __init__(self, panel, size=14):
        super().__init__()
        self.panel = panel
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_valign(Gtk.Align.CENTER)
        self.set_draw_func(self.draw)

    def draw(self, _area, cr, width, height):
        r, g, b = self.panel.accent
        x, y, radius = width / 2, height / 2, min(width, height) / 2 - 2
        pulse = 0.5 + 0.5 * math.sin(self.panel.clock * 3.0)
        halo = cairo.RadialGradient(x, y, 0, x, y, radius * 2)
        halo.add_color_stop_rgba(0, r, g, b, 0.35 + 0.2 * pulse)
        halo.add_color_stop_rgba(1, r, g, b, 0)
        cr.set_source(halo)
        cr.paint()
        core = cairo.RadialGradient(x - radius * 0.35, y - radius * 0.35, 0, x, y, radius)
        core.add_color_stop_rgba(0, 1, 1, 1, 1)
        core.add_color_stop_rgba(0.45, r, g, b, 1)
        core.add_color_stop_rgba(1, r * 0.3, g * 0.3, b * 0.5, 1)
        cr.set_source(core)
        cr.arc(x, y, radius, 0, math.tau)
        cr.fill()


class StepMark(Gtk.DrawingArea):
    def __init__(self, panel, done, last):
        super().__init__()
        self.panel, self.done, self.last = panel, done, last
        self.set_content_width(22)
        self.set_draw_func(self.draw)

    def draw(self, _area, cr, width, height):
        r, g, b = self.panel.accent
        cx, cy = width / 2, 10.5
        if not self.last:
            cr.set_source_rgba(1, 1, 1, 0.10)
            cr.set_line_width(2)
            cr.move_to(cx, cy + 10)
            cr.line_to(cx, height + 2)
            cr.stroke()
        cr.arc(cx, cy, 8.5, 0, math.tau)
        if self.done:
            cr.set_source_rgba(r, g, b, 1)
            cr.fill()
            cr.set_source_rgba(0.02, 0.07, 0.1, 1)
            cr.set_line_width(2)
            cr.move_to(cx - 4, cy)
            cr.line_to(cx - 1, cy + 3)
            cr.line_to(cx + 4.5, cy - 3.5)
            cr.stroke()
        else:
            cr.set_source_rgba(1, 1, 1, 0.05)
            cr.fill_preserve()
            cr.set_source_rgba(r, g, b, 0.6)
            cr.set_line_width(1.5)
            cr.stroke()


def lead_row(lead, content, lead_width, gap=10, trailing=None, trailing_width=0, fill=False):
    """Linha [ícone | texto | valor] montada com Overlay: só o texto é medido.
    (Numa Box horizontal com texto quebrado o GTK reserva altura demais e sobra espaço.)"""
    content.set_hexpand(True)
    content.set_margin_start(lead_width + gap)
    if trailing is not None:
        content.set_margin_end(trailing_width + gap)
    overlay = Gtk.Overlay()
    overlay.set_child(content)
    lead.set_halign(Gtk.Align.START)
    lead.set_valign(Gtk.Align.FILL if fill else Gtk.Align.START)
    overlay.add_overlay(lead)
    if trailing is not None:
        trailing.set_halign(Gtk.Align.END)
        trailing.set_valign(Gtk.Align.START)
        overlay.add_overlay(trailing)
    return overlay


def with_stripe(content, stripe):
    """Faixa à esquerda por cima do conteúdo (Overlay mede só o texto: uma Box
    horizontal com texto quebrado faz o GTK reservar altura demais)."""
    overlay = Gtk.Overlay()
    overlay.set_child(content)
    stripe.set_halign(Gtk.Align.START)
    stripe.set_valign(Gtk.Align.FILL)
    overlay.add_overlay(stripe)
    return overlay


class Stripe(Gtk.DrawingArea):
    """Faixa vertical colorida (citações e avisos)."""

    def __init__(self, panel, tone=None):
        super().__init__()
        self.panel, self.tone = panel, tone
        self.set_content_width(3)
        self.set_draw_func(self.draw)

    def draw(self, _area, cr, width, height):
        r, g, b = self.tone or self.panel.accent
        rounded(cr, 0, 0, width, height, width / 2)
        cr.set_source_rgba(r, g, b, 0.95)
        cr.fill()


class Tinted(Gtk.Box):
    """Caixa com fundo levemente colorido (avisos), desenhado como o notch."""

    def __init__(self, panel, tone=None, **kwargs):
        super().__init__(**kwargs)
        self.panel, self.tone = panel, tone

    def do_snapshot(self, snapshot):
        width, height = self.get_width(), self.get_height()
        cr = snapshot.append_cairo(Graphene.Rect().init(0, 0, width, height))
        r, g, b = self.tone or self.panel.accent
        rounded(cr, 0, 0, width, height, 12)
        cr.set_source_rgba(r, g, b, 0.09)
        cr.fill()
        del cr
        snapshot_children(self, snapshot)


# ---------------- card ----------------

class Card(Gtk.Box):
    """Corpo do painel: desenha fundo, borda e brilho como o notch, com abertura em mola."""

    def __init__(self, panel):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.panel = panel
        self.add_css_class("np-card")
        for side in ("top", "bottom", "start", "end"):
            getattr(self, f"set_margin_{side}")(GLOW)

    def do_snapshot(self, snapshot):
        p = self.panel.open.value
        if p <= 0.003:
            return
        width, height = self.get_width(), self.get_height()
        opacity = min(max(p, 0.0), 1.0)
        snapshot.save()
        # Sai do notch: desce alguns pixels e cresce a partir do topo, com o "pulo" da mola
        scale = 0.92 + 0.08 * p
        snapshot.translate(Graphene.Point().init(width / 2, (1 - p) * -18))
        snapshot.scale(scale, scale)
        snapshot.translate(Graphene.Point().init(-width / 2, 0))
        snapshot.push_opacity(opacity)

        cr = snapshot.append_cairo(Graphene.Rect().init(-GLOW, -GLOW, width + 2 * GLOW, height + 2 * GLOW))
        r, g, b = self.panel.accent
        for i in range(7, 0, -1):
            grow = i * 2.4
            rounded(cr, -grow, -grow * 0.5, width + 2 * grow, height + grow * 1.5, RADIUS + grow)
            cr.set_source_rgba(r, g, b, 0.22 * 0.06 * (8 - i) / 7)
            cr.fill()
        rounded(cr, 0.5, 0.5, width - 1, height - 1, RADIUS)
        cr.set_source_rgba(0, 0, 0, 0.97)
        cr.fill_preserve()
        border = cairo.LinearGradient(0, 0, 0, height)
        border.add_color_stop_rgba(0.0, r, g, b, 0.45)
        border.add_color_stop_rgba(0.3, r, g, b, 0.12)
        border.add_color_stop_rgba(1.0, 1, 1, 1, 0.05)
        cr.set_source(border)
        cr.set_line_width(1.0)
        cr.stroke()
        # luz no topo, onde o painel "sai" do notch
        light = cairo.RadialGradient(width / 2, 0, 0, width / 2, 0, width * 0.5)
        light.add_color_stop_rgba(0, r, g, b, 0.15)
        light.add_color_stop_rgba(1, r, g, b, 0)
        rounded(cr, 0.5, 0.5, width - 1, height - 1, RADIUS)
        cr.set_source(light)
        cr.fill()
        rounded(cr, width / 2 - 24, 0, 48, 2.5, 1.25)
        cr.set_source_rgba(r, g, b, 0.9)
        cr.fill()
        del cr

        snapshot_children(self, snapshot)
        snapshot.pop()
        snapshot.restore()


class Panel:
    def __init__(self, app, monitor=None):
        self.app = app
        self.current = None
        self.timer = None
        self.hovered = False
        self.labels = {}
        self.accent = DEFAULT_ACCENT
        self.accent_target = DEFAULT_ACCENT
        self.open = Spring(0.0)
        self.animations = []
        self.orbs = []
        self.tick_id = None
        self.last_frame = None
        self.clock = 0.0
        self.closing = False

        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self._load_css()

        self.window = Gtk.Window(application=app)
        self.window.set_decorated(False)
        self.window.set_resizable(False)
        self.window.add_css_class("np-window")
        LayerShell.init_for_window(self.window)
        LayerShell.set_namespace(self.window, "notchly-panel")
        LayerShell.set_layer(self.window, LayerShell.Layer.OVERLAY)
        LayerShell.set_anchor(self.window, LayerShell.Edge.TOP, True)
        LayerShell.set_margin(self.window, LayerShell.Edge.TOP, TOP_MARGIN - GLOW)
        LayerShell.set_exclusive_zone(self.window, -1)
        # Clicar no painel dá foco a ele (necessário para copiar no Wayland)
        LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.ON_DEMAND)
        if monitor is not None:
            LayerShell.set_monitor(self.window, monitor)

        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self._hover(True))
        motion.connect("leave", lambda *_: self._hover(False))
        self.window.add_controller(motion)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.window.add_controller(keys)

    def _load_css(self):
        r, g, b = (round(c * 255) for c in self.accent_target)
        self.provider.load_from_string(f"@define-color np_accent rgb({r},{g},{b});\n"
                                       + CSS % {"font": FONT, "mono": MONO})

    def _update_input_region(self):
        """Só o card recebe cliques: a margem do brilho deixa o clique passar."""
        surface = self.window.get_surface()
        card = self.window.get_child()
        if surface is None or card is None:
            return False
        w, h = card.get_width(), card.get_height()
        if w > 0 and h > 0:
            surface.set_input_region(cairo.Region(cairo.RectangleInt(GLOW, GLOW, w, h)))
        return False

    # ---------- cor ----------

    def set_accent(self, rgb):
        """Cor do estado atual do notch; desliza até ela como no notch."""
        rgb = tuple(float(c) for c in rgb)
        if rgb == self.accent_target:
            return
        self.accent_target = rgb
        self._load_css()
        self._ensure_tick()

    # ---------- relógio de animação ----------

    def animate(self, animation):
        self.animations.append(animation)
        self._ensure_tick()

    def _ensure_tick(self):
        if self.tick_id is None and self.window.get_child() is not None:
            self.last_frame = None
            self.tick_id = self.window.add_tick_callback(self._tick)

    def _tick(self, _widget, clock):
        now = clock.get_frame_time() / 1_000_000
        dt = 1 / 60 if self.last_frame is None else min(max(now - self.last_frame, 0.0), 1 / 20)
        self.last_frame = now
        self.clock += dt
        steps = max(1, int(dt / (1 / 240)))
        for _ in range(steps):
            self.open.step(dt / steps)
        t = 1.0 - math.exp(-dt * 6.0)
        self.accent = tuple(mix(a, b, t) for a, b in zip(self.accent, self.accent_target))
        self.animations = [a for a in self.animations if a.step(dt)]
        card = self.window.get_child()
        if card is not None:
            card.queue_draw()
        for orb in self.orbs:
            orb.queue_draw()
        if self.closing and self.open.value < 0.02:
            self._finish_hide()
            return GLib.SOURCE_REMOVE
        color_done = all(abs(a - b) < 0.002 for a, b in zip(self.accent, self.accent_target))
        # O orbe pulsa enquanto o painel está aberto (como o do notch)
        if self.open.settled and not self.animations and color_done and not self.window.get_visible():
            self.tick_id = None
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    # ---------- ciclo de vida ----------

    def handle(self, message):
        if not message:
            self.hide(notify=False)
            return
        if "close" in message:
            if self.current is not None and message["close"] in ("", self.current.get("id")):
                self.hide(notify=False)
            return
        if message.get("update") and not (self.current is not None and not self.closing
                                          and self.window.get_visible()
                                          and self.current.get("id") == message.get("id")):
            return   # atualização atrasada (ex.: fotos) de um painel que já saiu da tela
        try:
            self.show(message)
        except Exception as error:   # conteúdo inesperado nunca derruba o notch
            print(f"[panel] {error}", file=sys.stderr, flush=True)

    @staticmethod
    def _has_confirm(data):
        return any(b.get("type") == "confirm" for b in (data or {}).get("blocks") or [])

    def show(self, data):
        same = (self.current is not None and not self.closing and self.window.get_visible()
                and self.current.get("id") == data.get("id"))
        if self.current is not None and not same and self._has_confirm(self.current):
            emit(self.current.get("id"), "closed")
        self.current = data
        self.closing = False
        self.labels = data.get("labels") or {}
        self.orbs = []
        if not same:
            self.animations = []
        width = WIDE if data.get("size") == "wide" else WIDTH

        card = Card(self)
        card.set_size_request(width, -1)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        inner.set_margin_top(14)
        inner.set_margin_bottom(14)
        inner.set_margin_start(16)
        inner.set_margin_end(16)
        card.append(inner)

        header = Gtk.Box(spacing=10)
        orb = Orb(self)
        self.orbs.append(orb)
        header.append(orb)
        title = label(data.get("title") or "", "np-title", wrap=True)
        title.set_hexpand(True)
        header.append(title)
        close = Gtk.Button(label="✕")
        close.add_css_class("np-close")
        close.set_tooltip_text(self.labels.get("close", "Close"))
        close.connect("clicked", lambda *_: self.dismiss())
        header.append(close)
        inner.append(header)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        footer = None
        index = 0
        for block in data.get("blocks") or []:
            builder = BUILDERS.get(block.get("type"))
            if builder is None:
                continue
            try:
                widget = builder(self, block, data)
            except Exception as error:
                print(f"[panel] bloco {block.get('type')}: {error}", file=sys.stderr, flush=True)
                continue
            if widget is None:
                continue
            wrapped = BlockWrap(widget, self, index, animate=not same)
            index += 1
            if block.get("type") == "confirm":
                footer = wrapped
            else:
                content.append(wrapped)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_height(True)
        scroll.set_max_content_height(MAX_HEIGHT)
        scroll.set_child(content)
        inner.append(scroll)
        if footer is not None:
            inner.append(footer)

        self.window.set_child(card)
        # A janela fica no tamanho mínimo: a rolagem só aparece se passar de MAX_HEIGHT.
        # Mede só agora, já dentro da janela (com o CSS aplicado), senão sobra espaço.
        natural = content.measure(Gtk.Orientation.VERTICAL, width - 32)[1]
        scroll.set_min_content_height(min(natural, MAX_HEIGHT))
        self.window.set_default_size(width + 2 * GLOW, 1)
        if not same:
            if not self.window.get_visible():
                self.open.value = 0.0
            self.open.velocity = 0.0
        self.open.target = 1.0
        self.window.present()
        GLib.idle_add(self._update_input_region)
        self._ensure_tick()
        self._arm_timer(data)

    def dismiss(self):
        """Usuário fechou (✕, Esc): numa confirmação, vale como recusar."""
        if self.current is not None and self._has_confirm(self.current):
            self.answer("deny")
        else:
            self.hide(notify=True)

    def hide(self, notify=True):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        if self.current is not None and notify:
            emit(self.current.get("id"), "closed")
        self.current = None
        if not self.window.get_visible():
            return
        self.closing = True
        self.open.target = 0.0
        self._ensure_tick()

    def _finish_hide(self):
        self.closing = False
        self.tick_id = None
        self.animations = []
        self.orbs = []
        self.window.set_visible(False)
        self.window.set_child(None)

    def _arm_timer(self, data):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        timeout = data.get("timeout", 0 if self._has_confirm(data) else DEFAULT_TIMEOUT)
        if timeout:
            self.remaining = int(timeout)
            self.timer = GLib.timeout_add_seconds(1, self._countdown)

    def _countdown(self):
        if not self.hovered:
            self.remaining -= 1
        if self.remaining <= 0:
            self.timer = None
            self.hide(notify=True)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _hover(self, inside):
        self.hovered = inside

    def _on_key(self, _controller, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape and self.current is not None:
            self.dismiss()
            return True
        return False

    def answer(self, action):
        if self.current is None:
            return
        panel_id = self.current.get("id")
        self.current = None   # já respondido: fechar não manda "closed"
        emit(panel_id, action)
        self.hide(notify=False)


# ---------------- blocos ----------------

def b_text(panel, block, data):
    css = {"body": "np-body", "title": "np-heading", "large": "np-large", "muted": "np-muted",
           "caption": "np-caption"}.get(block.get("style"), "np-body")
    return label(block["text"], css, wrap=True, selectable=bool(block.get("selectable")), use_markup=True)


def b_stats(panel, block, data):
    box = Gtk.Box(spacing=8, homogeneous=True)
    for item in block["items"]:
        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tile.add_css_class("np-tile")
        tile.append(label(item.get("label", ""), "np-muted", lines=1))
        row = Gtk.Box(spacing=6)
        row.append(label(item.get("value", ""), "np-stat-value", lines=1))
        if item.get("trend"):
            up = item["trend"] == "up"
            arrow = label("▲" if up else "▼", "np-up" if up else "np-down")
            arrow.set_valign(Gtk.Align.CENTER)
            row.append(arrow)
        tile.append(row)
        if item.get("hint"):
            tile.append(label(item["hint"], "np-caption", lines=1))
        box.append(tile)
    return box


def b_meter(panel, block, data):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    top = Gtk.Box(spacing=8)
    name = label(block.get("label", ""), "np-body", lines=1)
    name.set_hexpand(True)
    top.append(name)
    fraction = block["value"] / block["max"]
    top.append(label(block.get("display") or f"{100 * fraction:.0f}%", "np-value", xalign=1.0))
    box.append(top)
    box.append(Bar(panel, fraction))
    return box


def b_bars(panel, block, data):
    items = block["items"]
    peak = max(abs(i["value"]) for i in items) or 1
    grid = Gtk.Grid(column_spacing=10, row_spacing=9)
    for row, item in enumerate(items):
        name = label(item["label"], "np-body", lines=1)
        name.set_size_request(110, -1)
        grid.attach(name, 0, row, 1, 1)
        bar = Bar(panel, abs(item["value"]) / peak, delay=row * 0.06, height=10, levels=False)
        bar.set_valign(Gtk.Align.CENTER)
        grid.attach(bar, 1, row, 1, 1)
        grid.attach(label(fmt_number(item["value"], block.get("unit", "")), "np-value", xalign=1.0), 2, row, 1, 1)
    return grid


def b_chart(panel, block, data):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.append(Chart(panel, block))
    if len([s for s in block["series"] if s.get("name")]) > 1:
        legend = Gtk.Box(spacing=12)
        for color, series in zip(palette(panel.accent_target, len(block["series"])), block["series"]):
            item = Gtk.Box(spacing=5)
            dot = circle(panel, 8, color)
            dot.set_valign(Gtk.Align.CENTER)
            item.append(dot)
            item.append(label(series["name"], "np-caption"))
            legend.append(item)
        box.append(legend)
    return box


def b_list(panel, block, data):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    for i, item in enumerate(block["items"]):
        if block.get("ordered"):
            mark = label(f"{i + 1}", "np-host", xalign=1.0)
            mark.set_size_request(16, -1)
            width = 16
        else:
            mark = circle(panel, 6)
            mark.set_margin_top(7)
            width = 6
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.append(label(item["title"], "np-body", wrap=True, use_markup=True))
        if item.get("subtitle"):
            text.append(label(item["subtitle"], "np-muted", wrap=True))
        value = label(item["value"], "np-value", xalign=1.0) if item.get("value") else None
        value_width = int(len(item.get("value") or "") * 8.5) if value else 0
        box.append(lead_row(mark, text, width, trailing=value, trailing_width=value_width))
    return box


def b_steps(panel, block, data):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    items = block["items"]
    for i, item in enumerate(items):
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_margin_bottom(0 if i == len(items) - 1 else 12)
        text.set_size_request(-1, 22)   # espaço para o círculo inteiro
        text.append(label(item["title"], "np-muted" if item.get("done") else "np-body", wrap=True))
        if item.get("subtitle"):
            text.append(label(item["subtitle"], "np-caption", wrap=True))
        box.append(lead_row(StepMark(panel, item.get("done"), i == len(items) - 1), text, 22, fill=True))
    return box


def b_table(panel, block, data):
    grid = Gtk.Grid(column_spacing=14, row_spacing=7)
    columns = block.get("columns") or []
    start = 0
    if columns:
        for c, name in enumerate(columns):
            grid.attach(label(name, "np-caption", xalign=0.0 if c == 0 else 1.0), c, 0, 1, 1)
        sep = Gtk.Box()
        sep.add_css_class("np-row-sep")
        grid.attach(sep, 0, 1, len(columns), 1)
        start = 2
    for r, row in enumerate(block["rows"]):
        for c, cell in enumerate(row):
            widget = label(cell, "np-body" if c == 0 else "np-value", lines=1, xalign=0.0 if c == 0 else 1.0)
            if c == 0:
                widget.set_hexpand(True)
            grid.attach(widget, c, start + r, 1, 1)
    return grid


def b_kv(panel, block, data):
    grid = Gtk.Grid(column_spacing=14, row_spacing=7)
    for r, item in enumerate(block["items"]):
        key = label(item["label"], "np-muted")
        key.set_valign(Gtk.Align.START)
        grid.attach(key, 0, r, 1, 1)
        # sem quebra de linha: dentro do Grid o GTK reservaria altura demais
        value = label(item["value"], "np-body", xalign=1.0, selectable=True)
        value.set_ellipsize(Pango.EllipsizeMode.END)
        value.set_tooltip_text(item["value"])
        value.set_hexpand(True)
        grid.attach(value, 1, r, 1, 1)
    return grid


def b_chips(panel, block, data):
    # linhas de chips quebradas pela largura estimada do texto (o FlowBox do GTK mede
    # a altura mínima de forma inconsistente e deixa buracos no painel)
    room = (WIDE if data.get("size") == "wide" else WIDTH) - 2 * GLOW - 40
    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    row, used = None, room
    for item in block["items"]:
        width = len(item) * 7.5 + 30
        if row is None or used + width > room:
            row = Gtk.Box(spacing=6)
            column.append(row)
            used = 0
        row.append(label(item, "np-chip"))
        used += width + 6
    return column


def _copy_button(panel, text, data, css="np-mini", text_label=None):
    labels = panel.labels
    idle = text_label or labels.get("copy", "Copy")
    button = Gtk.Button(label=idle)
    if css:
        button.add_css_class(css)

    def on_copy(btn):
        copy_text(text)
        btn.set_label(labels.get("copied", "Copied ✓"))
        emit(data.get("id"), "copied")
        GLib.timeout_add(1600, lambda: btn.set_label(idle) or False)
    button.connect("clicked", on_copy)
    return button


def b_code(panel, block, data):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.add_css_class("np-code")
    copy = block.get("copy", True)
    if block.get("language") or copy:
        top = Gtk.Box(spacing=8)
        lang = label(block.get("language") or "", "np-caption")
        lang.set_hexpand(True)
        top.append(lang)
        if copy:
            top.append(_copy_button(panel, block["text"], data))
        box.append(top)
    box.append(label(block["text"], "np-mono", wrap=True, selectable=True))
    return box


def b_callout(panel, block, data):
    tone = TONES.get(block.get("tone"))
    row = Tinted(panel, tone, spacing=0)
    for side in ("top", "bottom", "start", "end"):
        getattr(row, f"set_margin_{side}")(0)
    text = label(block["text"], "np-body", wrap=True, use_markup=True)
    text.set_hexpand(True)
    text.set_margin_top(10)
    text.set_margin_bottom(10)
    text.set_margin_start(23)
    text.set_margin_end(12)
    stripe = Stripe(panel, tone)
    stripe.set_margin_top(10)
    stripe.set_margin_bottom(10)
    stripe.set_margin_start(10)
    row.append(with_stripe(text, stripe))
    return row


def b_quote(panel, block, data):
    text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    text.set_hexpand(True)
    text.set_margin_start(15)
    text.append(label(f"“{block['text']}”", "np-large", wrap=True))
    if block.get("author"):
        text.append(label(f"— {block['author']}", "np-muted"))
    return with_stripe(text, Stripe(panel))


def b_image(panel, block, data):
    texture = picture_texture(block.get("image"), (WIDE if data.get("size") == "wide" else WIDTH) - 32)
    if texture is None:
        return None
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    frame = Gtk.Box()
    frame.add_css_class("np-thumb")
    frame.set_overflow(Gtk.Overflow.HIDDEN)
    frame.append(Gtk.Picture.new_for_paintable(texture))
    box.append(frame)
    if block.get("caption"):
        box.append(label(block["caption"], "np-caption", wrap=True))
    return box


def b_links(panel, block, data):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    for item in block["items"]:
        url = item.get("url", "")
        button = Gtk.Button()
        button.add_css_class("np-link")
        button.set_tooltip_text(url)
        texture = picture_texture(item.get("image"), THUMB_W, THUMB_H)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        text.append(label(item.get("host") or urlparse(url).hostname or "", "np-host", lines=1))
        text.append(label(item.get("title", ""), "np-heading", lines=2))
        if item.get("snippet"):
            text.append(label(item["snippet"], "np-muted", lines=2))
        if texture is not None:
            frame = Gtk.Box()
            frame.add_css_class("np-thumb")
            frame.set_overflow(Gtk.Overflow.HIDDEN)
            frame.append(Gtk.Picture.new_for_paintable(texture))
            text.set_size_request(-1, THUMB_H)   # o card nunca fica mais baixo que a foto
            button.set_child(lead_row(frame, text, THUMB_W, gap=12))
        else:
            button.set_child(text)
        button.connect("clicked", lambda _b, link=url: (open_uri(link), emit(data.get("id"), "open", url=link)))
        box.append(button)
    return box


def b_buttons(panel, block, data):
    row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    for i, item in enumerate(block["items"]):
        css = "np-accent" if i == 0 else None
        if item["action"] == "copy":
            button = _copy_button(panel, item["value"], data, css=css, text_label=item.get("label"))
        else:
            button = Gtk.Button(label=item.get("label") or "↗")
            if css:
                button.add_css_class(css)
            button.connect("clicked", lambda _b, link=item["value"]: (open_uri(link),
                                                                      emit(data.get("id"), "open", url=link)))
        row.append(button)
    return row


def b_divider(panel, block, data):
    sep = Gtk.Box()
    sep.add_css_class("np-row-sep")
    return sep


def b_confirm(panel, block, data):
    footer = Gtk.Box(spacing=8)
    if block.get("hint"):
        hint = label(block["hint"], "np-caption", wrap=True)
        hint.set_hexpand(True)
        hint.set_valign(Gtk.Align.CENTER)
        footer.append(hint)
    else:
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)
    deny = Gtk.Button(label=block.get("deny") or panel.labels.get("deny", "Deny"))
    deny.set_valign(Gtk.Align.CENTER)
    deny.connect("clicked", lambda *_: panel.answer("deny"))
    approve = Gtk.Button(label=block.get("approve") or panel.labels.get("approve", "Approve"))
    approve.set_valign(Gtk.Align.CENTER)
    approve.add_css_class("np-danger" if block.get("danger") else "np-accent")
    approve.connect("clicked", lambda *_: panel.answer("approve"))
    footer.append(deny)
    footer.append(approve)
    return footer


BUILDERS = {
    "text": b_text, "stats": b_stats, "meter": b_meter, "bars": b_bars, "chart": b_chart, "list": b_list,
    "steps": b_steps, "table": b_table, "kv": b_kv, "chips": b_chips, "code": b_code, "callout": b_callout,
    "quote": b_quote, "image": b_image, "links": b_links, "buttons": b_buttons, "divider": b_divider,
    "confirm": b_confirm,
}
