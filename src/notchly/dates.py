"""
Dias falados -> datas. O modelo erra a conta de "sexta que vem", então ele pode
passar o próprio dia ("friday", "segunda", "tomorrow") e a data é calculada aqui.
"""

import re
import unicodedata
from datetime import date, datetime, timedelta

# segunda a domingo
WEEKDAY_NAMES = {
    "en": ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
    "pt": ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"),
    "es": ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"),
    "fr": ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"),
    "de": ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"),
    "it": ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"),
}
RELATIVE = {
    0: ("today", "hoje", "hoy", "aujourd hui", "heute", "oggi"),
    1: ("tomorrow", "amanha", "manana", "demain", "morgen", "domani"),
}


def _plain(text):
    text = unicodedata.normalize("NFKD", str(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


_WEEKDAYS = {}
for _names in WEEKDAY_NAMES.values():
    for _number, _name in enumerate(_names):
        _WEEKDAYS[_plain(_name)] = _number
        _WEEKDAYS[_plain(_name).removesuffix(" feira")] = _number


def weekday(text):
    """0 (segunda) a 6, ou None. Aceita "next friday", "sexta que vem"."""
    plain = re.sub(r"\b(next|proxim[ao]|que vem|this|ess[ae]|nest[ae]|on|na|no)\b", " ", _plain(text))
    return _WEEKDAYS.get(" ".join(plain.split()))


def resolve_day(text, today=None):
    """date a partir de "AAAA-MM-DD", "tomorrow" ou um dia da semana (hoje vale); None se não entender."""
    today = today or date.today()
    plain = _plain(text)
    for offset, words in RELATIVE.items():
        if plain in words:
            return today + timedelta(days=offset)
    number = weekday(text)
    if number is not None:
        return today + timedelta(days=(number - today.weekday()) % 7)
    try:
        return datetime.strptime(str(text).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


# Em português, "segunda", "quarta"... também são "second", "fourth": só contam com contexto de data
ORDINALS = {"segunda", "terca", "quarta", "quinta", "sexta"}
BEFORE = r"(?:na|nesta|essa|esta|proxima|pra|para|de|em|ate)"
AFTER = r"(?:feira|as \d|a \d|que vem|de manha|a tarde|a noite)"


def spoken_weekday(utterance):
    """O dia da semana dito no pedido (0 a 6), se for um só e sem dúvida; senão None."""
    plain = _plain(utterance)
    found = set()
    for name, number in _WEEKDAYS.items():
        if " " in name or not re.search(rf"\b{name}\b", plain):
            continue
        if name in ORDINALS and not re.search(rf"\b{BEFORE} {name}\b|\b{name} {AFTER}", plain):
            continue
        found.add(number)
    return found.pop() if len(found) == 1 else None


def trust_spoken_day(value, utterance):
    """Troca a data calculada pelo modelo quando ela cai num dia diferente do que o usuário disse."""
    said = spoken_weekday(utterance)
    match = re.match(r"\s*(\d{4}-\d{2}-\d{2})", str(value or ""))
    if said is None or not match:
        return value
    day = resolve_day(match.group(1))
    if day is None or day.weekday() == said:
        return value
    return WEEKDAY_NAMES["en"][said] + str(value)[match.end():].replace("T", " ")
