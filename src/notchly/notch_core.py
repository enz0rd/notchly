"""
Estado e animação do notch, sem toolkit gráfico: usado pelo notch GTK (notch.py)
e pelo notch Qt (notch_qt.py). Cada um só desenha o que está aqui.
"""

import math
import random
import time
from collections import deque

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


class NotchModel:

    def __init__(self):
        self.state = "idle"
        self.label = ""
        self.detail = ""
        self.detail_alpha = Spring(0.0, omega=12.0, zeta=1.0)
        self.timers = []          # [(fim em segundos da época, rótulo)], o mais próximo primeiro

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

    def wake(self):
        """Cada interface liga aqui o seu relógio de quadros."""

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

    def set_timers(self, timers):
        found = []
        for item in timers if isinstance(timers, list) else []:
            try:
                found.append((float(item["ends"]), " ".join(str(item.get("label") or "").split())))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        self.timers = sorted(found)
        self.wake()

    def timer_text(self, now=None):
        """"04:59 · chá  +1" do timer que acaba primeiro; "" sem timers."""
        if not self.timers:
            return ""
        ends, label = self.timers[0]
        left = max(0, math.ceil(ends - (time.time() if now is None else now)))
        hours, rest = divmod(left, 3600)
        text = f"{rest // 60:02d}:{rest % 60:02d}"
        if hours:
            text = f"{hours}:{text}"
        if label:
            text += " · " + (label if len(label) <= 28 else label[:27] + "…")
        if len(self.timers) > 1:
            text += f"  +{len(self.timers) - 1}"
        return text

    def set_level(self, rms):
        # RMS -> 0..1 em escala de decibéis (fala normal fica no meio)
        db = 20.0 * math.log10(max(float(rms), 1e-6))
        self.level_target = min(max((db + 52.0) / 38.0, 0.0), 1.0)
        if self.state != "idle":
            self.wake()

    # ---------------- animação ----------------

    def step(self, dt):
        """Avança a animação; devolve False quando não há mais o que animar."""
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
        if hidden and all(spring.settled for spring in (self.w, self.h, self.content, self.detail_alpha)):
            return False
        return True


class CursorModel:

    def __init__(self):
        self.x = Spring(0.22, omega=8.0, zeta=0.82)
        self.y = Spring(0.20, omega=8.0, zeta=0.82)
        self.alpha = Spring(0.0, omega=14.0, zeta=1.0)
        self.events = deque()
        self.action = "move"
        self.label = "Notchly"
        self.pulse = 0.0
        self.last_frame = None
        self.tick_running = False

    def wake(self):
        """Cada interface liga aqui o seu relógio de quadros."""

    def set_cursor(self, message):
        action = message.get("action", "move")
        self.label = message.get("name", self.label)
        if action == "hide":
            self.events.append((self.x.target, self.y.target, action))
        else:
            x = min(max(float(message.get("x", 0.5)), 0.0), 1.0)
            y = min(max(float(message.get("y", 0.5)), 0.0), 1.0)
            self.events.append((x, y, action))
        self.wake()

    def step(self, dt):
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
            return False
        return True


# Roteiro da demonstração (--demo): (segundos até o próximo, estado)
DEMO_STATES = [
    (0.6, "wake"), (0.5, "listening"), (3.5, "thinking"),
    (2.5, "speaking"), (3.5, "idle"), (1.5, None),
]
DEMO_CURSOR = [
    {"x": 0.20, "y": 0.25, "action": "move"},
    {"x": 0.34, "y": 0.27, "action": "type"},
    {"x": 0.56, "y": 0.44, "action": "move"},
    {"x": 0.62, "y": 0.47, "action": "click"},
    {"x": 0.42, "y": 0.70, "action": "move"},
    {"x": 0.35, "y": 0.72, "action": "type"},
    {"action": "hide"},
]


def demo_level(t):
    """RMS falso, com cara de fala."""
    syllables = max(0.0, math.sin(t * 9.0)) * max(0.0, math.sin(t * 1.7))
    return 0.004 + 0.09 * syllables * random.uniform(0.6, 1.0)
