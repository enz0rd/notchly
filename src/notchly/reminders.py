"""
Lembretes e timers, guardados em arquivo para sobreviver a reinicializações.

A thread só compara o relógio e avisa o motor (`on_due`); quem fala é o laço
principal do motor, entre um pedido e outro.
"""

import re
import threading
from datetime import datetime, timedelta

from .dates import resolve_day, weekday
from .store import load_json, save_json

TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
LATE_AFTER = timedelta(seconds=90)   # além disso o aviso é "atrasado" (o computador estava desligado)
MAX_ITEMS = 200
MAX_TEXT = 300
# "+10m", "in 2 hours", "30 segundos": um atraso escrito num texto só
DELAY = re.compile(r"(?:\+|in |em |daqui a )?\s*(\d+(?:[.,]\d+)?)\s*"
                   r"(s|secs?|seconds?|segundos?|m|mins?|minutes?|minutos?|h|hrs?|hours?|horas?|d|days?|dias?)", re.I)
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


class ReminderError(ValueError):
    pass


def parse_when(in_seconds=None, in_minutes=None, at=None, now=None):
    """(quando, é_timer). `at`: "AAAA-MM-DD HH:MM", "friday 15:00" ou só "HH:MM" (hoje, ou amanhã se já passou)."""
    now = (now or datetime.now()).replace(microsecond=0)
    delay = DELAY.fullmatch(str(at or "").strip())
    if delay:
        unit = delay.group(2)[0].lower()
        in_seconds, in_minutes = float(delay.group(1).replace(",", ".")) * UNIT_SECONDS[unit], None
    if in_seconds not in (None, "") or in_minutes not in (None, ""):
        try:
            seconds = float(in_seconds or 0) + 60 * float(in_minutes or 0)
            due = now + timedelta(seconds=round(seconds))
        except (TypeError, ValueError, OverflowError):
            raise ReminderError("in_minutes and in_seconds must be numbers") from None
        if seconds <= 0:
            raise ReminderError("the delay must be greater than zero")
        return due, True
    text = re.sub(r"(\d{4}-\d{2}-\d{2})T", r"\1 ", str(at or "").strip())   # só o "T" do formato ISO
    if not text:
        raise ReminderError("say when: in_minutes, in_seconds or at")
    day_text, _, clock_text = text.rpartition(" ")
    for pattern in ("%H:%M", "%H:%M:%S"):
        try:
            clock = datetime.strptime(clock_text, pattern).time()
            break
        except ValueError:
            continue
    else:
        raise ReminderError("at must end with the time as HH:MM (24-hour)")
    day = resolve_day(day_text, now.date()) if day_text else now.date()
    if day is None:
        raise ReminderError("at must be 'YYYY-MM-DD HH:MM', '<weekday> HH:MM' or 'HH:MM'")
    due = datetime.combine(day, clock)
    if due <= now:
        if not day_text:
            due += timedelta(days=1)
        elif weekday(day_text) is not None:     # "terça às 9h" dito na terça à tarde
            due += timedelta(days=7)
    if due < now.replace(second=0):
        raise ReminderError(f"{due:%Y-%m-%d %H:%M} is in the past (now is {now:%Y-%m-%d %H:%M})")
    return due, False


class Reminders:

    def __init__(self, path, now=datetime.now):
        self.path = path
        self.now = now
        self.lock = threading.RLock()
        self.items = [item for item in load_json(path, []) if self._valid(item)]
        self.stopped = threading.Event()
        self.on_change = lambda: None   # o motor atualiza a contagem no notch

    @staticmethod
    def _valid(item):
        try:
            datetime.strptime(item["due"], TIME_FORMAT)
            return isinstance(item["id"], int) and isinstance(item["text"], str)
        except (KeyError, TypeError, ValueError):
            return False

    @staticmethod
    def due_of(item):
        return datetime.strptime(item["due"], TIME_FORMAT)

    def _save(self):
        save_json(self.path, self.items)
        self.on_change()

    def timers(self):
        """[{ends (época), label}] para a contagem regressiva na tela."""
        return [{"ends": self.due_of(i).timestamp(), "label": i["text"]}
                for i in self.pending() if i["kind"] == "timer"]

    def add(self, text, due, timer=False):
        with self.lock:
            if len(self.items) >= MAX_ITEMS:
                raise ReminderError("there are too many reminders; cancel some first")
            item = {"id": max((i["id"] for i in self.items), default=0) + 1,
                    "text": " ".join(str(text or "").split())[:MAX_TEXT],
                    "due": due.strftime(TIME_FORMAT), "kind": "timer" if timer else "reminder"}
            self.items.append(item)
            self._save()
            return dict(item)

    def pending(self):
        with self.lock:
            return sorted((dict(i) for i in self.items), key=lambda i: i["due"])

    def find(self, query, normalize=str.lower):
        """Pelo número ou por um trecho do texto. Sem nada, o único que existir."""
        items = self.pending()
        text = str(query if query is not None else "").strip()
        if not text:
            return items if len(items) == 1 else []
        if text.lstrip("#").isdigit():
            return [i for i in items if i["id"] == int(text.lstrip("#"))]
        wanted = normalize(text)
        return [i for i in items if wanted and wanted in normalize(i["text"])]

    def remove(self, ids):
        with self.lock:
            before = len(self.items)
            self.items = [i for i in self.items if i["id"] not in set(ids)]
            if len(self.items) != before:
                self._save()
            return before - len(self.items)

    def update(self, ident, text=None, due=None):
        with self.lock:
            for item in self.items:
                if item["id"] == ident:
                    if text:
                        item["text"] = " ".join(str(text).split())[:MAX_TEXT]
                    if due is not None:
                        item["due"] = due.strftime(TIME_FORMAT)
                    self._save()
                    return dict(item)
            return None

    def take_due(self):
        """Tira da lista o que venceu; "late" marca o que venceu com o Notchly fechado."""
        with self.lock:
            now = self.now()
            due = [i for i in self.items if self.due_of(i) <= now]
            if not due:
                return []
            self.items = [i for i in self.items if self.due_of(i) > now]
            self._save()
            return [dict(i, late=now - self.due_of(i) > LATE_AFTER)
                    for i in sorted(due, key=lambda i: i["due"])]

    def start(self, on_due, log=print, interval=1.0):
        def loop():
            while not self.stopped.is_set():
                try:
                    for item in self.take_due():
                        on_due(item)
                except Exception as error:     # um disco cheio não pode matar os próximos avisos
                    log(f"Erro nos lembretes: {error}")
                self.stopped.wait(interval)

        self.stopped.clear()
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self.stopped.set()
