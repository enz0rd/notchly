"""
Prepara o texto para a voz: escreve por extenso números, valores, porcentagens,
graus, horas e datas no idioma da resposta ("R$ 49,90" -> "quarenta e nove
reais e noventa centavos"). O Supertonic lê o texto como está; sem isso ele
soletra ou pula dígitos e símbolos.
"""

import re

from num2words import num2words

N2W_LANG = {"pt": "pt_BR", "en": "en", "es": "es", "fr": "fr", "de": "de", "it": "it"}

WORDS = {
    "pt": {"percent": "por cento", "degree": ("grau", "graus"), "and": "e", "of": "de",
           "to": "a", "minus": "menos", "hour": ("hora", "horas"),
           "months": ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
                      "agosto", "setembro", "outubro", "novembro", "dezembro"]},
    "en": {"percent": "percent", "degree": ("degree", "degrees"), "and": "and", "of": "",
           "to": "to", "minus": "minus", "hour": ("o'clock", "o'clock"),
           "months": ["January", "February", "March", "April", "May", "June", "July",
                      "August", "September", "October", "November", "December"]},
    "es": {"percent": "por ciento", "degree": ("grado", "grados"), "and": "con", "of": "de",
           "to": "a", "minus": "menos", "hour": ("en punto", "en punto"),
           "months": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                      "agosto", "septiembre", "octubre", "noviembre", "diciembre"]},
    "fr": {"percent": "pour cent", "degree": ("degré", "degrés"), "and": "et", "of": "de",
           "to": "à", "minus": "moins", "hour": ("heure", "heures"),
           "months": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
                      "août", "septembre", "octobre", "novembre", "décembre"]},
    "de": {"percent": "Prozent", "degree": ("Grad", "Grad"), "and": "und", "of": "",
           "to": "bis", "minus": "minus", "hour": ("Uhr", "Uhr"),
           "months": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
                      "August", "September", "Oktober", "November", "Dezember"]},
    "it": {"percent": "per cento", "degree": ("grado", "gradi"), "and": "e", "of": "di",
           "to": "a", "minus": "meno", "hour": ("", ""),
           "months": ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
                      "agosto", "settembre", "ottobre", "novembre", "dicembre"]},
}

# (singular, plural) da moeda e do centavo em cada idioma
CURRENCIES = {
    "BRL": {"pt": ("real", "reais", "centavo", "centavos"), "en": ("real", "reais", "cent", "cents"),
            "es": ("real", "reales", "centavo", "centavos"), "fr": ("réal", "reais", "centime", "centimes"),
            "de": ("Real", "Reais", "Centavo", "Centavos"), "it": ("real", "reais", "centesimo", "centesimi")},
    "USD": {"pt": ("dólar", "dólares", "centavo", "centavos"), "en": ("dollar", "dollars", "cent", "cents"),
            "es": ("dólar", "dólares", "centavo", "centavos"), "fr": ("dollar", "dollars", "cent", "cents"),
            "de": ("Dollar", "Dollar", "Cent", "Cent"), "it": ("dollaro", "dollari", "centesimo", "centesimi")},
    "EUR": {"pt": ("euro", "euros", "cêntimo", "cêntimos"), "en": ("euro", "euros", "cent", "cents"),
            "es": ("euro", "euros", "céntimo", "céntimos"), "fr": ("euro", "euros", "centime", "centimes"),
            "de": ("Euro", "Euro", "Cent", "Cent"), "it": ("euro", "euro", "centesimo", "centesimi")},
    "GBP": {"pt": ("libra", "libras", "pêni", "pence"), "en": ("pound", "pounds", "penny", "pence"),
            "es": ("libra", "libras", "penique", "peniques"), "fr": ("livre", "livres", "penny", "pence"),
            "de": ("Pfund", "Pfund", "Penny", "Pence"), "it": ("sterlina", "sterline", "penny", "pence")},
}
SYMBOLS = {"R$": "BRL", "US$": "USD", "$": "USD", "€": "EUR", "£": "GBP"}

SCALES = r"mil|milhão|milhões|bilhão|bilhões|trilhão|trilhões|thousand|million|millions|billion|billions|" \
         r"trillion|millón|millones|mil millones|billón|billones|mille|millions?|milliards?|" \
         r"Tausend|Millionen?|Milliarden?|mila|milion[ei]|miliard[oi]"

# Número com separador de milhar opcional e decimais: 1.234,56 / 1,234.56 / 49,90 / 3.5
NUM = r"\d{1,3}(?:[.,  ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"


def _parse(raw, lang):
    """Texto do número -> (inteiro, decimais como texto ou None)."""
    raw = raw.replace(" ", " ")
    decimal = "." if lang == "en" else ","
    group = "," if lang == "en" else "."
    # Separador "trocado" seguido de exatamente 3 dígitos no fim é milhar; senão é decimal
    raw = raw.replace(" ", "")
    if decimal in raw:
        whole, frac = raw.rsplit(decimal, 1)
    elif group in raw and not re.search(rf"\{group}\d{{3}}$", raw):
        whole, frac = raw.rsplit(group, 1)
    else:
        whole, frac = raw, None
    whole = re.sub(r"[.,]", "", whole)
    return int(whole or 0), frac


def _cardinal(n, lang, feminine=False):
    words = num2words(n, lang=N2W_LANG[lang])
    if lang in ("pt", "en"):
        words = words.replace(",", "")
    if feminine and lang == "pt":
        words = re.sub(r"\bum\b", "uma", words)
        words = re.sub(r"\bdois\b", "duas", words)
        words = re.sub(r"(\w)entos\b", r"\1entas", words)
    return words


def _number(raw, lang, sign=""):
    whole, frac = _parse(raw, lang)
    words = _cardinal(whole, lang)
    if frac:
        point = {"pt": "vírgula", "en": "point", "es": "coma", "fr": "virgule",
                 "de": "Komma", "it": "virgola"}[lang]
        # "2,05" -> "dois vírgula zero cinco"; "2,5" -> "dois vírgula cinco"; "2,25" -> "vinte e cinco"
        if frac.startswith("0") or len(frac) > 2:
            words += f" {point} " + " ".join(_cardinal(int(d), lang) for d in frac)
        else:
            words += f" {point} " + _cardinal(int(frac), lang)
    if sign:
        words = f"{WORDS[lang]['minus']} {words}"
    return words


def _money(code, raw, lang, scale=""):
    one, many, cent_one, cent_many = CURRENCIES[code][lang]
    whole, frac = _parse(raw, lang)
    if scale:
        of = WORDS[lang]["of"]
        return f"{_number(raw, lang)} {scale} {of + ' ' if of else ''}{many}"
    if frac and len(frac) > 2:  # "R$ 37,485": lê o número inteiro, sem arredondar
        return f"{_number(raw, lang)} {many}"
    cents = int(frac.ljust(2, "0")) if frac else 0
    parts = []
    if whole or not cents:
        parts.append(f"{_cardinal(whole, lang)} {one if whole == 1 else many}")
    if cents:
        parts.append(f"{_cardinal(cents, lang)} {cent_one if cents == 1 else cent_many}")
    joiner = f" {WORDS[lang]['and']} " if lang != "en" else ", "
    return joiner.join(parts)


def _time(h, m, lang):
    h, m = int(h), int(m or 0)
    hour_one, hour_many = WORDS[lang]["hour"]
    hours = _cardinal(h, lang, feminine=True)
    if lang == "en":
        h12 = h % 12 or 12
        if m == 0:
            return f"{_cardinal(h12, lang)} o'clock"
        minutes = f"oh {_cardinal(m, lang)}" if m < 10 else _cardinal(m, lang)
        return f"{_cardinal(h12, lang)} {minutes}"
    if m == 0:
        unit = hour_one if h == 1 else hour_many
        return f"{hours} {unit}".strip()
    if lang == "fr":
        return f"{hours} {hour_one if h == 1 else hour_many} {_cardinal(m, lang)}"
    if lang == "de":
        return f"{hours} Uhr {_cardinal(m, lang)}"
    joiner = {"pt": "e", "es": "y", "it": "e"}[lang]
    return f"{hours} {joiner} {_cardinal(m, lang)}"


def _date(d, mo, y, lang):
    d, mo = int(d), int(mo)
    if not (1 <= d <= 31 and 1 <= mo <= 12):
        return None
    month = WORDS[lang]["months"][mo - 1]
    year = ""
    if y:
        y = int(y) + (2000 if len(y) == 2 else 0)
        year = num2words(y, lang=N2W_LANG[lang], to="year")
    if lang == "en":
        text = f"{month} {num2words(d, lang='en', to='ordinal')}"
        return f"{text}, {year}" if year else text
    day = num2words(d, lang=N2W_LANG[lang], to="ordinal") if d == 1 and lang in ("pt", "es", "fr", "it") \
        else _cardinal(d, lang)
    if lang == "de":
        day = num2words(d, lang="de", to="ordinal")
    of = WORDS[lang]["of"] if lang in ("pt", "es") else ""
    parts = [day, f"{of} {month}".strip()]
    if year:
        parts.append(f"{of} {year}".strip())
    return " ".join(parts)


def normalize(text, lang):
    """Escreve números e símbolos por extenso no idioma (pt, en, es, fr, de, it)."""
    lang = lang if lang in WORDS else "en"
    w = WORDS[lang]

    # Datas: 07/12/2026, 7/12, 2026-12-07 (em inglês, mês/dia)
    def iso(m):
        return _date(m[3], m[2], m[1], lang) or m[0]

    def slash(m):
        a, b, y = m[1], m[2], m[3]
        if lang == "en":
            a, b = b, a
        return _date(a, b, y, lang) or m[0]

    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", iso, text)
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b", slash, text)
    if lang == "de":
        text = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})?(?!\d)",
                      lambda m: _date(m[1], m[2], m[3], lang) or m[0], text)

    # Horas: 14:30, 9h, 14h30
    text = re.sub(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?:\s?Uhr\b)?", lambda m: _time(m[1], m[2], lang), text)
    if lang == "en":
        text = re.sub(r"\b([ap])\.?m\.?(?=\W|$)", lambda m: f"{m[1].upper()} M", text, flags=re.I)
    if lang == "pt":
        text = re.sub(r"\b(\d+)(\s+horas?\b)", lambda m: _cardinal(int(m[1]), lang, feminine=True) + m[2], text)
    if lang != "en":
        text = re.sub(r"\b([01]?\d|2[0-3])h([0-5]\d)?\b", lambda m: _time(m[1], m[2], lang), text)

    # Dinheiro: R$ 49,90 / US$ 10 / € 5 / 20 € / $ 2 milhões
    sym = r"R\$|US\$|\$|€|£"
    text = re.sub(rf"({sym})\s?(-?)({NUM})(?:\s+({SCALES})\b)?",
                  lambda m: (f"{w['minus']} " if m[2] else "") + _money(SYMBOLS[m[1]], m[3], lang, m[4] or ""),
                  text)
    text = re.sub(rf"(?<![\w.,])({NUM})\s?(€|£)",
                  lambda m: _money(SYMBOLS[m[2]], m[1], lang), text)

    # Sinal de menos só quando não está colado a uma palavra (COVID-19 continua igual)
    neg = r"(?:(?<=^)|(?<=[\s(]))(-|−)?"

    # Porcentagem
    text = re.sub(rf"{neg}({NUM})\s?%",
                  lambda m: f"{_number(m[2], lang, m[1] or '')} {w['percent']}", text)

    # Ordinais: 1º, 2ª (pt/es/it), 1st, 2nd (en), 1er, 2e (fr)
    if lang in ("pt", "es", "it"):
        def ordinal(m):
            word = num2words(int(m[1]), lang=N2W_LANG[lang], to="ordinal")
            if m[2] in ("ª", "a"):
                word = re.sub(r"o\b", "a", word)
            return word
        text = re.sub(r"\b(\d+)\s?([ºª])(?!\s?[CF]\b)", ordinal, text)
    elif lang == "en":
        text = re.sub(r"\b(\d+)(st|nd|rd|th)\b",
                      lambda m: num2words(int(m[1]), lang="en", to="ordinal"), text)
    elif lang == "fr":
        text = re.sub(r"\b(\d+)(er|re|e|ème)\b",
                      lambda m: num2words(int(m[1]), lang="fr", to="ordinal"), text)

    # Graus: 28 °C, 28ºC, 72°F, 30°
    def degrees(m):
        whole, frac = _parse(m[2], lang)
        unit = w["degree"][0] if whole == 1 and not frac and not m[1] else w["degree"][1]
        scale = {"C": "Celsius", "F": "Fahrenheit"}.get((m[3] or "").upper(), "")
        return f"{_number(m[2], lang, m[1] or '')} {unit} {scale}".strip()

    text = re.sub(rf"{neg}({NUM})\s?(?:°|º)\s?([CF])?\b", degrees, text)
    text = re.sub(rf"{neg}({NUM})\s?°", degrees, text)

    # Placar: 3x0 -> "três a zero"
    text = re.sub(r"\b(\d+)\s?x\s?(\d+)\b",
                  lambda m: f"{_cardinal(int(m[1]), lang)} {w['to']} {_cardinal(int(m[2]), lang)}", text)

    # Intervalos: 10-20 -> "dez a vinte"
    text = re.sub(rf"(?<![\w-])({NUM})\s?[-–]\s?({NUM})(?![\w-])",
                  lambda m: f"{_number(m[1], lang)} {w['to']} {_number(m[2], lang)}", text)

    # Anos isolados em inglês: 2026 -> "twenty twenty-six"
    if lang == "en":
        text = re.sub(r"(?<![\w.,$])(1[1-9]\d\d|20\d\d)(?![\w.,%°])",
                      lambda m: num2words(int(m[1]), lang="en", to="year"), text)

    # Demais números
    text = re.sub(rf"{neg}(?<![\w])({NUM})(?!\w)", lambda m: _number(m[2], lang, m[1] or ""), text)

    # Símbolos soltos que sobraram
    text = text.replace("%", f" {w['percent']}").replace("&", f" {w['and'] if lang != 'es' else 'y'} ")
    return re.sub(r"\s+", " ", text).strip()
