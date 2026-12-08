#!/usr/bin/python3
"""
Notch do assistente — overlay estilo iPhone no topo da tela.

Roda com o Python do sistema (GTK4 + gtk4-layer-shell), separado do
processo de voz. Recebe eventos JSON, um por linha, pela entrada padrão:

    {"state": "wake" | "listening" | "thinking" | "speaking" | "idle",
     "text": "rótulo opcional"}
    {"level": 0.034}          # RMS do áudio (microfone ou voz do Jarvis)
    {"detail": "$ ls -la"}    # ação em andamento, mostrada embaixo do notch ("" esconde)

Precisa de LD_PRELOAD apontando para libgtk4-layer-shell (o motor define).
Teste visual do notch e cursor:  ./notch.py --demo (não envia cliques reais)
"""

import json
import math
import os
import random
import sys
import threading
from collections import deque

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402


# Área fixa da superfície. O notch é desenhado dentro dela; a superfície
# nunca é redimensionada, para que a animação não trema.
SURFACE_W = 560
SURFACE_H = 130

BARS = 30
CURSOR_COLOR = (0.30, 0.85, 1.00)

# Alvos de cada estado: largura, altura, opacidade, cor de destaque (r, g, b)
STATES = {
    "idle":      dict(w=160, h=0,  a=0.0, color=(0.35, 0.80, 1.00), label=""),
    "wake":      dict(w=240, h=40, a=1.0, color=(0.35, 0.80, 1.00), label=""),
    "listening": dict(w=400, h=60, a=1.0, color=(0.30, 0.85, 1.00), label="Ouvindo"),
    "thinking":  dict(w=310, h=50, a=1.0, color=(0.70, 0.55, 1.00), label="Pensando"),
    "speaking":  dict(w=420, h=60, a=1.0, color=(0.45, 1.00, 0.75), label="Falando"),
}


def mix(a, b, t):
    return a + (b - a) * t


class Spring:
    """Mola amortecida: dá o movimento elástico estilo iOS."""

    def __init__(self, value, omega=13.0, zeta=0.72):
        self.value = value
        self.target = value
        self.velocity = 0.0
        self.omega = omega
        self.zeta = zeta

    def step(self, dt):
        k = self.omega * self.omega
        c = 2.0 * self.zeta * self.omega
        accel = k * (self.target - self.value) - c * self.velocity
        self.velocity += accel * dt
        self.value += self.velocity * dt

    @property
    def settled(self):
        return (
            abs(self.target - self.value) < 0.05
            and abs(self.velocity) < 0.05
        )


class Notch(Gtk.DrawingArea):

    def __init__(self):
        super().__init__()
        self.set_content_width(SURFACE_W)
        self.set_content_height(SURFACE_H)
        self.set_draw_func(self.draw)

        self.state = "idle"
        self.label = ""
        self.detail = ""
        self.detail_alpha = Spring(0.0, omega=12.0, zeta=1.0)

        self.w = Spring(STATES["idle"]["w"])
        self.h = Spring(0.0)
        self.alpha = Spring(0.0, omega=10.0, zeta=1.0)
        self.content = Spring(0.0, omega=9.0, zeta=1.0)
        self.color = [list(STATES["idle"]["color"]), list(STATES["idle"]["color"])]

        # Nível de áudio: alvo bruto e valor suavizado
        self.level_target = 0.0
        self.level = 0.0

        self.bars = [0.0] * BARS
        self.phases = [random.uniform(0, math.tau) for _ in range(BARS)]
        self.freqs = [random.uniform(5.0, 9.0) for _ in range(BARS)]

        self.time = 0.0
        self.last_frame = None
        self.tick_running = False
        self.wake()

    def wake(self):
        """Liga a animação. Escondido, o notch não pede quadros (antes eram 60/s parado)."""
        if not self.tick_running:
            self.tick_running = True
            self.last_frame = None
            self.add_tick_callback(self.on_tick)

    # ---------------- eventos ----------------

    def set_state(self, state, text=None):
        if state not in STATES:
            return
        self.state = state
        cfg = STATES[state]
        self.label = text if text is not None else cfg["label"]
        self.w.target = cfg["w"]
        self.h.target = cfg["h"]
        self.alpha.target = cfg["a"]
        self.content.target = 0.0 if state in ("idle", "wake") else 1.0
        self.color[1] = list(cfg["color"])
        if state in ("idle", "thinking"):
            self.level_target = 0.0
        # Pequeno "chute" para o notch saltar ao mudar de forma
        self.h.velocity += 40.0 if cfg["h"] > self.h.value else 0.0
        self.wake()

    def set_detail(self, text):
        text = " ".join(str(text or "").split())
        if text:
            self.detail = text
        self.detail_alpha.target = 1.0 if text else 0.0
        self.wake()

    def set_level(self, rms):
        # RMS -> 0..1 em escala de decibéis (fala normal fica no meio)
        db = 20.0 * math.log10(max(float(rms), 1e-6))
        self.level_target = min(max((db + 52.0) / 38.0, 0.0), 1.0)
        if self.state != "idle":
            self.wake()

    # ---------------- animação ----------------

    def on_tick(self, widget, clock):
        now = clock.get_frame_time() / 1_000_000
        dt = 1 / 60 if self.last_frame is None else now - self.last_frame
        self.last_frame = now
        dt = min(max(dt, 0.0), 1 / 20)
        self.time += dt

        # Sub-passos mantêm a mola estável mesmo com quedas de quadro
        steps = max(1, int(dt / (1 / 240)))
        sub = dt / steps
        for _ in range(steps):
            for spring in (self.w, self.h, self.alpha, self.content, self.detail_alpha):
                spring.step(sub)
        # Cor desliza para a cor do estado
        t = 1.0 - math.exp(-dt * 6.0)
        self.color[0] = [mix(a, b, t) for a, b in zip(*self.color)]

        # Nível: sobe rápido, desce devagar
        rate = 18.0 if self.level_target > self.level else 5.0
        self.level += (self.level_target - self.level) * (1.0 - math.exp(-dt * rate))
        # O alvo decai sozinho caso as mensagens parem de chegar
        self.level_target *= math.exp(-dt * 2.5)

        for i in range(BARS):
            pos = (i + 0.5) / BARS
            envelope = math.exp(-((pos - 0.5) ** 2) / 0.07)   # mais alto no centro
            wobble = 0.55 + 0.45 * math.sin(self.time * self.freqs[i] + self.phases[i])
            idle = 0.06 + 0.04 * math.sin(self.time * 2.2 + i * 0.45)
            target = idle + self.level * envelope * wobble
            if self.state == "thinking":
                target = 0.05
            k = 1.0 - math.exp(-dt * 22.0)
            self.bars[i] += (target - self.bars[i]) * k

        hidden = (
            self.state == "idle"
            and self.alpha.settled
            and self.alpha.value < 0.01
            and self.detail_alpha.value < 0.01
        )
        self.queue_draw()   # escondido: um último quadro limpa a janela
        if hidden and all(spring.settled for spring in (self.w, self.h, self.content, self.detail_alpha)):
            self.tick_running = False
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    # ---------------- desenho ----------------

    def notch_path(self, cr, cx, w, h):
        """Notch preso à borda superior, com 'ombros' côncavos nas pontas."""
        r = min(h * 0.48, w / 2)
        s = min(12.0, h * 0.35)  # raio dos ombros
        left = cx - w / 2
        right = cx + w / 2

        cr.new_path()
        cr.move_to(left - s, 0)
        cr.arc(left - s, s, s, -math.pi / 2, 0)
        cr.line_to(left, h - r)
        cr.arc_negative(left + r, h - r, r, math.pi, math.pi / 2)
        cr.line_to(right - r, h)
        cr.arc_negative(right - r, h - r, r, math.pi / 2, 0)
        cr.line_to(right, s)
        cr.arc(right + s, s, s, math.pi, math.pi * 1.5)
        cr.close_path()

    def draw(self, area, cr, width, height):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        alpha = min(max(self.alpha.value, 0.0), 1.0)
        h = max(self.h.value, 0.0)
        w = max(self.w.value, 0.0)
        if alpha < 0.005 or h < 0.5:
            return

        cx = width / 2
        r, g, b = self.color[0]

        # Brilho externo, pulsa com a voz
        glow = (0.18 + 0.5 * self.level) * alpha * self.content.value
        for i in range(6, 0, -1):
            grow = i * 2.2
            self.notch_path(cr, cx, w + grow * 2, h + grow)
            cr.set_source_rgba(r, g, b, glow * 0.07 * (7 - i) / 6)
            cr.fill()

        # Corpo preto
        self.notch_path(cr, cx, w, h)
        cr.set_source_rgba(0, 0, 0, 0.97 * alpha)
        cr.fill_preserve()
        border = cairo.LinearGradient(0, 0, 0, h)
        border.add_color_stop_rgba(0.0, 1, 1, 1, 0.0)
        border.add_color_stop_rgba(1.0, r, g, b, 0.22 * alpha)
        cr.set_source(border)
        cr.set_line_width(1.0)
        cr.stroke()

        self.draw_detail(cr, cx, h, alpha, r, g, b)

        content = min(max(self.content.value, 0.0), 1.0) * alpha
        if content < 0.01:
            # Durante o "wake" mostra só o orbe crescendo
            if self.state == "wake":
                self.draw_orb(cr, cx, h / 2, h * 0.22, alpha, r, g, b)
            return

        left = cx - w / 2
        mid = h / 2

        # Orbe à esquerda
        orb_r = h * 0.2 * (1.0 + 0.25 * self.level)
        self.draw_orb(cr, left + h * 0.55, mid, orb_r, content, r, g, b)

        # Rótulo à direita
        text_right = cx + w / 2 - h * 0.45
        text_w = self.draw_label(cr, text_right, mid, content)

        # Área central: ondas ou pontinhos
        x0 = left + h * 1.05
        x1 = text_right - text_w - h * 0.35
        if self.state == "thinking":
            self.draw_dots(cr, (x0 + x1) / 2, mid, h, content, r, g, b)
        else:
            self.draw_wave(cr, x0, x1, mid, h, content, r, g, b)

    def draw_orb(self, cr, x, y, radius, alpha, r, g, b):
        if radius <= 0.5:
            return
        pulse = 0.5 + 0.5 * math.sin(self.time * 3.0)
        halo = cairo.RadialGradient(x, y, 0, x, y, radius * 2.2)
        halo.add_color_stop_rgba(0, r, g, b, 0.35 * alpha * (0.6 + 0.4 * pulse))
        halo.add_color_stop_rgba(1, r, g, b, 0)
        cr.set_source(halo)
        cr.arc(x, y, radius * 2.2, 0, math.tau)
        cr.fill()

        core = cairo.RadialGradient(
            x - radius * 0.35, y - radius * 0.35, 0, x, y, radius
        )
        core.add_color_stop_rgba(0, 1, 1, 1, alpha)
        core.add_color_stop_rgba(0.45, r, g, b, alpha)
        core.add_color_stop_rgba(1, r * 0.3, g * 0.3, b * 0.5, alpha)
        cr.set_source(core)
        cr.arc(x, y, radius, 0, math.tau)
        cr.fill()

    def draw_label(self, cr, right, mid, alpha):
        if not self.label:
            return 0
        layout = PangoCairo.create_layout(cr)
        font = Pango.FontDescription.from_string("Inter, Cantarell, Sans Semi-Bold 11")
        layout.set_font_description(font)
        layout.set_text(self.label, -1)
        tw, th = layout.get_pixel_size()
        cr.move_to(right - tw, mid - th / 2)
        cr.set_source_rgba(1, 1, 1, 0.9 * alpha)
        PangoCairo.show_layout(cr, layout)
        return tw

    def draw_detail(self, cr, cx, h, alpha, r, g, b):
        """Pílula embaixo do notch com a ação que está sendo executada."""
        fade = min(max(self.detail_alpha.value, 0.0), 1.0) * alpha
        if fade < 0.01 or not self.detail:
            return
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string("JetBrains Mono, Monospace 9.5"))
        layout.set_text(self.detail, -1)
        pad_x, pad_y = 12, 5
        layout.set_width(int((SURFACE_W - 24 - pad_x * 2) * Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_single_paragraph_mode(True)
        tw, th = layout.get_pixel_size()
        pw, ph = tw + pad_x * 2, th + pad_y * 2
        x, y = cx - pw / 2, h + 8 - (1.0 - fade) * 6   # desce um pouco ao aparecer
        rad = ph / 2
        cr.new_sub_path()
        cr.arc(x + rad, y + rad, rad, math.pi / 2, math.pi * 1.5)
        cr.arc(x + pw - rad, y + rad, rad, -math.pi / 2, math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0, 0, 0, 0.9 * fade)
        cr.fill_preserve()
        cr.set_source_rgba(r, g, b, 0.35 * fade)
        cr.set_line_width(1.0)
        cr.stroke()
        cr.move_to(x + pad_x, y + pad_y)
        cr.set_source_rgba(mix(r, 1, 0.6), mix(g, 1, 0.6), mix(b, 1, 0.6), 0.95 * fade)
        PangoCairo.show_layout(cr, layout)

    def draw_wave(self, cr, x0, x1, mid, h, alpha, r, g, b):
        span = x1 - x0
        if span < 20:
            return
        step = span / BARS
        bar_w = max(step * 0.5, 2.0)
        max_h = h * 0.62

        grad = cairo.LinearGradient(x0, 0, x1, 0)
        grad.add_color_stop_rgba(0.0, r, g, b, 0.55 * alpha)
        grad.add_color_stop_rgba(0.5, mix(r, 1, 0.5), mix(g, 1, 0.5), mix(b, 1, 0.5), alpha)
        grad.add_color_stop_rgba(1.0, r, g, b, 0.55 * alpha)
        cr.set_source(grad)

        for i, value in enumerate(self.bars):
            bh = max(bar_w, min(value, 1.0) * max_h)
            x = x0 + i * step + (step - bar_w) / 2
            y = mid - bh / 2
            rad = bar_w / 2
            cr.new_sub_path()
            cr.arc(x + rad, y + rad, rad, math.pi, 0)
            cr.arc(x + rad, y + bh - rad, rad, 0, math.pi)
            cr.close_path()
        cr.fill()

    def draw_dots(self, cr, cx, mid, h, alpha, r, g, b):
        size = h * 0.075
        gap = size * 3.2
        for i in range(3):
            phase = self.time * 5.0 - i * 0.7
            lift = max(0.0, math.sin(phase)) * h * 0.14
            shade = 0.45 + 0.55 * max(0.0, math.sin(phase))
            cr.set_source_rgba(
                mix(r, 1, 0.3), mix(g, 1, 0.3), mix(b, 1, 0.3), alpha * shade
            )
            cr.arc(cx + (i - 1) * gap, mid - lift, size, 0, math.tau)
            cr.fill()


class CursorOverlay(Gtk.DrawingArea):

    def __init__(self):
        super().__init__()
        self.set_content_width(1)
        self.set_content_height(1)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self.draw)
        self.x = Spring(0.22, omega=8.0, zeta=0.82)
        self.y = Spring(0.20, omega=8.0, zeta=0.82)
        self.alpha = Spring(0.0, omega=14.0, zeta=1.0)
        self.events = deque()
        self.action = "move"
        self.label = "Notchly"
        self.pulse = 0.0
        self.last_frame = None
        self.tick_running = False

    def set_cursor(self, message):
        action = message.get("action", "move")
        self.label = message.get("name", self.label)
        if action == "hide":
            self.events.append((self.x.target, self.y.target, action))
        else:
            x = min(max(float(message.get("x", 0.5)), 0.0), 1.0)
            y = min(max(float(message.get("y", 0.5)), 0.0), 1.0)
            self.events.append((x, y, action))
        if not self.tick_running:
            self.tick_running = True
            self.last_frame = None
            self.add_tick_callback(self.on_tick)

    def on_tick(self, widget, clock):
        now = clock.get_frame_time() / 1_000_000
        dt = 1 / 60 if self.last_frame is None else now - self.last_frame
        self.last_frame = now
        dt = min(max(dt, 0.0), 1 / 20)
        steps = max(1, int(dt / (1 / 240)))
        for _ in range(steps):
            sub = dt / steps
            self.x.step(sub)
            self.y.step(sub)
            self.alpha.step(sub)
        self.pulse *= math.exp(-dt * 3.8)

        arrived = (abs(self.x.target - self.x.value) < 0.003
                   and abs(self.y.target - self.y.value) < 0.003
                   and abs(self.x.velocity) < 0.005
                   and abs(self.y.velocity) < 0.005)
        if self.events and arrived and self.pulse < 0.12:
            x, y, action = self.events.popleft()
            if action == "hide":
                self.alpha.target = 0.0
            else:
                self.x.target = x
                self.y.target = y
                self.action = action
                self.alpha.target = 1.0
                self.pulse = 1.0 if action in ("click", "type") else 0.0

        active = (bool(self.events) or self.alpha.target > 0.005 or
                  self.alpha.value > 0.005 or self.pulse > 0.01)
        if not active:
            self.tick_running = False
            return GLib.SOURCE_REMOVE
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def draw(self, area, cr, width, height):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        alpha = min(max(self.alpha.value, 0.0), 1.0)
        if alpha < 0.01:
            return
        cr.save()
        cr.translate(self.x.value * width, self.y.value * height)
        if self.pulse > 0.01:
            radius = 5 + 9 * (1 - self.pulse)
            cr.set_source_rgba(*CURSOR_COLOR, 0.45 * self.pulse * alpha)
            cr.set_line_width(1.3)
            cr.arc(6, 7, radius, 0, math.tau)
            cr.stroke()

        cr.move_to(2, 1)
        cr.curve_to(2, 0, 3.5, 0, 4.5, 1)
        cr.line_to(17, 11)
        cr.curve_to(19, 12.5, 18, 15, 16, 15)
        cr.line_to(10.5, 15)
        cr.line_to(13.5, 21)
        cr.curve_to(14.5, 23, 12.5, 25, 10.5, 24)
        cr.curve_to(9.5, 23.5, 9.2, 22.8, 8.7, 22)
        cr.line_to(5.5, 16)
        cr.line_to(3.2, 18.5)
        cr.curve_to(1.5, 20, 0, 19, 0, 17)
        cr.close_path()
        cr.set_source_rgba(0.02, 0.04, 0.06, 0.92 * alpha)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(1.6)
        cr.stroke_preserve()
        cr.set_source_rgba(*CURSOR_COLOR, alpha)
        cr.fill()

        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string("Cantarell Semi-Bold 9"))
        layout.set_text(self.label, -1)
        text_width, text_height = layout.get_pixel_size()
        chip_x, chip_y = 22, -5
        chip_width, chip_height, radius = text_width + 16, max(21, text_height + 8), 6
        cr.new_path()
        cr.arc(chip_x + chip_width - radius, chip_y + radius, radius, -math.pi / 2, 0)
        cr.arc(chip_x + chip_width - radius, chip_y + chip_height - radius, radius, 0, math.pi / 2)
        cr.arc(chip_x + radius, chip_y + chip_height - radius, radius, math.pi / 2, math.pi)
        cr.arc(chip_x + radius, chip_y + radius, radius, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(0.035, 0.045, 0.06, 0.94 * alpha)
        cr.fill_preserve()
        cr.set_source_rgba(*CURSOR_COLOR, 0.68 * alpha)
        cr.set_line_width(1.0)
        cr.stroke()
        cr.move_to(chip_x + 8, chip_y + (chip_height - text_height) / 2)
        cr.set_source_rgba(0.94, 0.97, 1.0, alpha)
        PangoCairo.show_layout(cr, layout)
        cr.restore()


class NotchApp(Gtk.Application):

    def __init__(self, demo):
        super().__init__(
            application_id="local.notchly.notch",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.demo = demo
        self.notch = None
        self.cursor = None
        self.panel = None

    def do_activate(self):
        window = Gtk.Window(application=self)
        window.set_default_size(SURFACE_W, SURFACE_H)
        window.set_resizable(False)
        window.set_decorated(False)

        if not LayerShell.is_supported():
            # Ex.: GNOME ou X11. Sem layer-shell o notch viraria uma janela
            # comum, então é melhor não mostrar nada.
            print("[notch] compositor sem suporte a layer-shell; notch desativado.",
                  file=sys.stderr, flush=True)
            self.quit()
            return

        LayerShell.init_for_window(window)
        LayerShell.set_namespace(window, "notchly-notch")
        LayerShell.set_layer(window, LayerShell.Layer.OVERLAY)
        LayerShell.set_anchor(window, LayerShell.Edge.TOP, True)
        LayerShell.set_margin(window, LayerShell.Edge.TOP, 0)
        LayerShell.set_exclusive_zone(window, -1)
        LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.NONE)

        selected_monitor = None
        monitor_name = os.environ.get("NOTCHLY_NOTCH_MONITOR")
        if monitor_name:
            monitors = Gdk.Display.get_default().get_monitors()
            for i in range(monitors.get_n_items()):
                monitor = monitors.get_item(i)
                if monitor.get_connector() == monitor_name:
                    selected_monitor = monitor
                    LayerShell.set_monitor(window, selected_monitor)
                    break

        css = Gtk.CssProvider()
        css.load_from_string("window, window > * { background: transparent; }")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self.notch = Notch()
        window.set_child(self.notch)

        self.cursor = CursorOverlay()
        cursor_window = Gtk.Window(application=self)
        cursor_window.set_default_size(1, 1)
        cursor_window.set_decorated(False)
        LayerShell.init_for_window(cursor_window)
        LayerShell.set_namespace(cursor_window, "notchly-cursor")
        LayerShell.set_layer(cursor_window, LayerShell.Layer.OVERLAY)
        for edge in (LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM,
                     LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(cursor_window, edge, True)
        LayerShell.set_exclusive_zone(cursor_window, -1)
        LayerShell.set_keyboard_mode(cursor_window, LayerShell.KeyboardMode.NONE)
        if selected_monitor is not None:
            LayerShell.set_monitor(cursor_window, selected_monitor)
        cursor_window.set_child(self.cursor)

        # Cliques e teclado atravessam os dois overlays
        def on_realize(win):
            win.get_surface().set_input_region(cairo.Region())
        window.connect("realize", on_realize)
        cursor_window.connect("realize", on_realize)

        window.present()
        cursor_window.present()

        try:
            from panel import Panel
            self.panel = Panel(self, selected_monitor)
        except Exception as error:   # sem o painel o notch continua funcionando
            print(f"[notch] painel indisponível: {error}", file=sys.stderr, flush=True)
            self.panel = None

        if self.demo:
            self.run_demo()
        else:
            threading.Thread(target=self.read_stdin, daemon=True).start()

    # ---------------- entrada ----------------

    def handle(self, message):
        if "state" in message:
            self.notch.set_state(message["state"], message.get("text"))
            if getattr(self, "panel", None) is not None and message["state"] in STATES:
                # o painel acompanha a cor do notch (ouvindo, pensando, falando)
                self.panel.set_accent(STATES[message["state"]]["color"])
        if "level" in message:
            self.notch.set_level(message["level"])
        if "detail" in message:
            self.notch.set_detail(message["detail"])
        if "cursor" in message:
            self.cursor.set_cursor(message["cursor"])
        if "panel" in message and getattr(self, "panel", None) is not None:
            self.panel.handle(message["panel"])
        return GLib.SOURCE_REMOVE

    def read_stdin(self):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if message.get("quit"):
                break
            GLib.idle_add(self.handle, message)
        # Processo do Jarvis encerrou: fecha o notch
        GLib.idle_add(self.quit)

    # ---------------- demonstração ----------------

    def run_demo(self):
        script = [
            (0.6, "wake"), (0.5, "listening"), (3.5, "thinking"),
            (2.5, "speaking"), (3.5, "idle"), (1.5, None),
        ]
        index = [0]

        def next_state():
            delay, state = script[index[0] % len(script)]
            index[0] += 1
            if state:
                self.notch.set_state(state)
                self.notch.set_detail("$ df -h /home" if state == "thinking" else "")
            GLib.timeout_add(int(delay * 1000), next_state)
            return GLib.SOURCE_REMOVE

        def fake_level():
            if self.notch.state in ("listening", "speaking"):
                t = GLib.get_monotonic_time() / 1e6
                syllables = max(0.0, math.sin(t * 9.0)) * max(0.0, math.sin(t * 1.7))
                self.notch.set_level(0.004 + 0.09 * syllables * random.uniform(0.6, 1.0))
            return GLib.SOURCE_CONTINUE

        cursor_script = [
            {"x": 0.20, "y": 0.25, "action": "move"},
            {"x": 0.34, "y": 0.27, "action": "type"},
            {"x": 0.56, "y": 0.44, "action": "move"},
            {"x": 0.62, "y": 0.47, "action": "click"},
            {"x": 0.42, "y": 0.70, "action": "move"},
            {"x": 0.35, "y": 0.72, "action": "type"},
            {"action": "hide"},
        ]
        cursor_index = [0]

        def fake_cursor():
            self.cursor.set_cursor(cursor_script[cursor_index[0]])
            cursor_index[0] = (cursor_index[0] + 1) % len(cursor_script)
            GLib.timeout_add(900, fake_cursor)
            return GLib.SOURCE_REMOVE

        next_state()
        GLib.timeout_add(33, fake_level)
        fake_cursor()


def main():
    app = NotchApp(demo="--demo" in sys.argv)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
