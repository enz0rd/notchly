"""
Agenda num arquivo iCalendar (.ics) local.

Lê eventos de qualquer .ics (com as repetições mais comuns) e grava os novos sem
reescrever o resto do arquivo, para não perder o que outro programa colocou lá.
"""

import re
import uuid
from datetime import date, datetime, timedelta, timezone

from .dates import resolve_day
from .store import write_text

MAX_BYTES = 5_000_000
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
SUPPORTED_RULE = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "WKST"}
HEADER = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Notchly//Agenda//EN\r\n"
FOOTER = "END:VCALENDAR\r\n"
# Só o fim do arquivo ou uma linha inteira: um título com "BEGIN:VEVENT" no meio não conta
EVENT = re.compile(r"^BEGIN:VEVENT\r?$.*?^END:VEVENT\r?$\n?", re.M | re.S)


def _escape(text):
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _unescape(text):
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), text)


def _properties(block):
    """{NOME: [(parâmetros, valor)]} das linhas do próprio evento (alarmes de dentro não contam)."""
    unfolded = re.sub(r"\r?\n[ \t]", "", block)
    unfolded = re.sub(r"^BEGIN:VALARM.*?^END:VALARM\r?$", "", unfolded, flags=re.M | re.S)
    found = {}
    for line in unfolded.splitlines():
        head, colon, value = line.partition(":")
        if not colon:
            continue
        name, *params = head.split(";")
        pairs = dict(p.split("=", 1) for p in params if "=" in p)
        found.setdefault(name.upper(), []).append((pairs, value.strip()))
    return found


def _moment(params, value):
    """date (dia inteiro) ou datetime no horário local."""
    if len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").date()
    moment = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    zone = timezone.utc if value.endswith("Z") else None
    if zone is None and params.get("TZID"):
        try:
            from zoneinfo import ZoneInfo
            zone = ZoneInfo(params["TZID"].strip('"'))
        except Exception:     # fuso desconhecido (ou sem tzdata no Windows): trata como local
            zone = None
    return moment.replace(tzinfo=zone).astimezone().replace(tzinfo=None) if zone else moment


def _day(moment):
    return moment.date() if isinstance(moment, datetime) else moment


def _nth_weekday(day, spec):
    """"2MO" (segunda segunda-feira do mês) ou "-1FR" (última sexta)."""
    number, name = int(spec[:-2]), spec[-2:]
    if WEEKDAYS[day.weekday()] != name:
        return False
    if number > 0:
        return (day.day - 1) // 7 + 1 == number
    month_end = (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return -((month_end.day - day.day) // 7 + 1) == number


def _occurrences(start, rule, first, last):
    """Datas entre `first` e `last` em que o evento acontece."""
    begin = _day(start)
    parts = dict(p.split("=", 1) for p in rule.split(";") if "=" in p)
    frequency = parts.get("FREQ")
    weekdays = [d for d in parts.get("BYDAY", "").split(",") if d]
    month_days = [d for d in parts.get("BYMONTHDAY", "").split(",") if d]
    if frequency == "MONTHLY":
        days_ok = all(re.fullmatch(r"[+-]?[1-5](MO|TU|WE|TH|FR|SA|SU)", d) for d in weekdays) \
            and all(d.isdigit() for d in month_days) and not (weekdays and month_days)
    else:
        days_ok = all(d in WEEKDAYS for d in weekdays) and (frequency in ("DAILY", "WEEKLY") or not weekdays) \
            and not month_days
    supported = frequency in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") and set(parts) <= SUPPORTED_RULE and days_ok
    if not supported:          # sem repetição, ou uma regra que não sabemos expandir: só a primeira vez
        if first <= begin <= last:
            yield begin
        return
    interval = max(1, int(parts.get("INTERVAL") or 1))
    count = int(parts["COUNT"]) if parts.get("COUNT") else None
    until = _day(_moment({}, parts["UNTIL"])) if parts.get("UNTIL") else None
    end = min(last, until) if until else last
    day, seen = begin, 0
    while day <= end and (count is None or seen < count):
        if frequency == "DAILY":
            hit = (day - begin).days % interval == 0 and (not weekdays or WEEKDAYS[day.weekday()] in weekdays)
        elif frequency == "WEEKLY":
            weeks = ((day - timedelta(days=day.weekday())) - (begin - timedelta(days=begin.weekday()))).days // 7
            hit = weeks % interval == 0 and WEEKDAYS[day.weekday()] in (weekdays or [WEEKDAYS[begin.weekday()]])
        elif frequency == "MONTHLY":
            months = (day.year - begin.year) * 12 + day.month - begin.month
            if weekdays:
                matches = any(_nth_weekday(day, spec) for spec in weekdays)
            else:
                matches = day.day in ([int(d) for d in month_days] or [begin.day])
            hit = matches and months % interval == 0
        else:
            hit = (day.month, day.day) == (begin.month, begin.day) and (day.year - begin.year) % interval == 0
        if hit:
            seen += 1
            if day >= first:
                yield day
        day += timedelta(days=1)


def _read(path):
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("the calendar file is too large")
        return path.read_bytes().decode("utf-8-sig", errors="replace")
    except FileNotFoundError:
        return ""


def parse(text, first, days=1):
    """[{date, time ("" no dia inteiro), title, uid}] de `first` até `days` dias depois, em ordem."""
    last = first + timedelta(days=max(1, days) - 1)
    blocks = [_properties(match.group(0)) for match in EVENT.finditer(text)]
    # Ocorrências remarcadas ou canceladas de uma série substituem a data original
    moved = {}
    for properties in blocks:
        for params, value in properties.get("RECURRENCE-ID", []):
            try:
                original = _day(_moment(params, value))
            except ValueError:
                continue
            moved.setdefault(properties.get("UID", [({}, "")])[0][1], set()).add(original)
    found = []
    for properties in blocks:
        try:
            start = _moment(*properties["DTSTART"][0])
            rule = properties.get("RRULE", [({}, "")])[0][1]
            uid = properties.get("UID", [({}, "")])[0][1]
            skipped = {_day(_moment(params, value)) for params, values in properties.get("EXDATE", [])
                       for value in values.split(",")}
            override = "RECURRENCE-ID" in properties
            if not override:
                skipped |= moved.get(uid, set())
            if properties.get("STATUS", [({}, "")])[0][1] == "CANCELLED":
                continue
            days_found = [d for d in _occurrences(start, rule, first, last) if d not in skipped]
        except (KeyError, ValueError, OverflowError):
            continue
        title = _unescape(properties.get("SUMMARY", [({}, "")])[0][1])
        for day in days_found:
            found.append({"date": day, "title": title, "uid": uid, "repeats": bool(rule) or override,
                          "time": f"{start:%H:%M}" if isinstance(start, datetime) else ""})
    return sorted(found, key=lambda e: (e["date"], e["time"], e["title"]))


def events(path, first, days=1):
    return parse(_read(path), first, days)


def block(title, day, clock, minutes, uid, now=None, utc=False):
    """O VEVENT de um compromisso novo; `clock` é horário local (sem ele, o dia inteiro)."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    if clock is None:
        when = [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}"]
    else:
        start = datetime.combine(day, clock)
        suffix = ""
        if utc:
            start, suffix = start.astimezone(timezone.utc), "Z"
        end = start + timedelta(minutes=max(1, int(minutes)))
        when = [f"DTSTART:{start:%Y%m%dT%H%M%S}{suffix}", f"DTEND:{end:%Y%m%dT%H%M%S}{suffix}"]
    return "".join(line + "\r\n" for line in
                   ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", *when,
                    f"SUMMARY:{_escape(title)}", "END:VEVENT"])


def add(path, title, day, clock=None, minutes=60, now=None):
    """Acrescenta um compromisso (horário local; sem `clock`, o dia inteiro). Devolve o uid."""
    uid = f"{uuid.uuid4()}@notchly"
    event = block(title, day, clock, minutes, uid, now)
    text = _read(path)
    end = text.rfind("END:VCALENDAR")
    if not text.strip():
        text = HEADER + event + FOOTER
    elif end < 0:
        raise ValueError(f"{path} is not a calendar file")
    else:
        text = text[:end] + event + text[end:]
    write_text(path, text)
    return uid


def remove(path, uid):
    """Apaga o compromisso (a série inteira, se repetir)."""
    text = _read(path)
    removed = 0

    def drop(match):
        nonlocal removed
        if uid and _properties(match.group(0)).get("UID", [({}, "")])[0][1] == uid:
            removed += 1
            return ""
        return match.group(0)

    text = EVENT.sub(drop, text)
    if removed:
        write_text(path, text)
    return removed


def parse_date(text, today=None):
    today = today or date.today()
    text = str(text or "").strip()
    if not text:
        return today
    day = resolve_day(text, today)
    if day is None:
        raise ValueError("date must be YYYY-MM-DD, 'tomorrow' or a weekday name")
    return day


def parse_clock(text):
    text = str(text or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%H:%M").time()
    except ValueError:
        raise ValueError("time must be HH:MM (24-hour)") from None
