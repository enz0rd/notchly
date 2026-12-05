#!/usr/bin/python3
"""
Notch do assistente — overlay estilo iPhone no topo da tela.

Roda com o Python do sistema (GTK4 + gtk4-layer-shell), separado do
processo de voz. Recebe eventos JSON, um por linha, pela entrada padrão:

    {"state": "wake" | "listening" | "thinking" | "speaking" | "idle",
     "text": "rótulo opcional"}
    {"level": 0.034}          # RMS do áudio (microfone ou voz do Jarvis)

Precisa de LD_PRELOAD apontando para libgtk4-layer-shell (o motor define).
Teste visual sem microfone:  ./notch.py --demo
"""

import json
import math
import os
import random
import sys
import threading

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

    def set_level(self, rms):
        # RMS -> 0..1 em escala de decibéis (fala normal fica no meio)
        db = 20.0 * math.log10(max(float(rms), 1e-6))
        self.level_target = min(max((db + 52.0) / 38.0, 0.0), 1.0)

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
            for spring in (self.w, self.h, self.alpha, self.content):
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
        )
        if not hidden:
            self.queue_draw()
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


class NotchApp(Gtk.Application):

    def __init__(self, demo):
        super().__init__(
            application_id="local.notchly.notch",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.demo = demo
        self.notch = None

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

        monitor_name = os.environ.get("NOTCHLY_NOTCH_MONITOR")
        if monitor_name:
            monitors = Gdk.Display.get_default().get_monitors()
            for i in range(monitors.get_n_items()):
                monitor = monitors.get_item(i)
                if monitor.get_connector() == monitor_name:
                    LayerShell.set_monitor(window, monitor)
                    break

        css = Gtk.CssProvider()
        css.load_from_string("window, window > * { background: transparent; }")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self.notch = Notch()
        window.set_child(self.notch)

        # Cliques atravessam o notch
        def on_realize(win):
            win.get_surface().set_input_region(cairo.Region())
        window.connect("realize", on_realize)

        window.present()

        if self.demo:
            self.run_demo()
        else:
            threading.Thread(target=self.read_stdin, daemon=True).start()

    # ---------------- entrada ----------------

    def handle(self, message):
        if "state" in message:
            self.notch.set_state(message["state"], message.get("text"))
        if "level" in message:
            self.notch.set_level(message["level"])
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
            GLib.timeout_add(int(delay * 1000), next_state)
            return GLib.SOURCE_REMOVE

        def fake_level():
            if self.notch.state in ("listening", "speaking"):
                t = GLib.get_monotonic_time() / 1e6
                syllables = max(0.0, math.sin(t * 9.0)) * max(0.0, math.sin(t * 1.7))
                self.notch.set_level(0.004 + 0.09 * syllables * random.uniform(0.6, 1.0))
            return GLib.SOURCE_CONTINUE

        next_state()
        GLib.timeout_add(33, fake_level)


def main():
    app = NotchApp(demo="--demo" in sys.argv)
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
