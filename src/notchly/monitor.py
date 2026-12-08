"""
Alertas de memória, disco e temperatura, numa verificação periódica e leve.

Cada alerta dispara uma vez e só volta depois que o valor baixar (com folga) e
passar o intervalo mínimo.
"""

import threading
import time

from . import system

INTERVAL = 60 if system.LINUX else 120
COOLDOWN = 30 * 60
MARGIN = 5             # pontos abaixo do limite para rearmar
MEMORY_CHECKS = 2      # a memória precisa continuar alta: picos curtos não contam
DEFAULTS = {"memory": 90, "disk": 95, "temp": 95}


class Monitor:

    def __init__(self, settings, read, on_alert, log=print, clock=time.monotonic):
        """settings() -> config atual; read() -> sysinfo.vitals()."""
        self.settings = settings
        self.read = read
        self.on_alert = on_alert
        self.log = log
        self.clock = clock
        self.stopped = threading.Event()
        self.reset()

    def reset(self):
        self.active = set()     # já avisados e ainda altos
        self.last = {}          # chave -> quando avisou
        self.high = {}          # chave -> verificações seguidas acima do limite

    def check(self, vitals):
        cfg = self.settings()
        limits = {kind: float(cfg.get(f"alert_{kind}") or default) for kind, default in DEFAULTS.items()}
        readings = []
        if vitals.get("memory") is not None:
            readings.append(("memory", "", vitals["memory"], MEMORY_CHECKS))
        readings += [("disk", name, value, 1) for name, value in vitals.get("disks", [])]
        readings += [("temp", name, value, 2) for name, value in vitals.get("temps", [])]
        alerts = []
        now = self.clock()
        for kind, name, value, needed in readings:
            key = (kind, name)
            if value < limits[kind]:
                self.high[key] = 0
                if value < limits[kind] - MARGIN:
                    self.active.discard(key)
                continue
            self.high[key] = self.high.get(key, 0) + 1
            if self.high[key] < needed or key in self.active:
                continue
            if key in self.last and now - self.last[key] < COOLDOWN:
                continue
            self.active.add(key)
            self.last[key] = now
            alerts.append({"kind": kind, "name": name, "value": round(value)})
        return alerts

    def start(self, interval=INTERVAL):
        def loop():
            while not self.stopped.wait(interval):
                if not self.settings().get("monitor_alerts", True):
                    continue
                try:
                    for alert in self.check(self.read()):
                        self.on_alert(alert)
                except Exception as error:
                    self.log(f"Erro no monitoramento: {error}")

        self.stopped.clear()
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self.stopped.set()
