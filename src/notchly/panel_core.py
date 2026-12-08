"""
Parte do painel sem toolkit gráfico: medidas, cores, eixos e números (usados
pelo painel GTK e pelo Qt) e a preparação dos blocos para o painel em QML.
"""

import colorsys
import html
import math
import re
from pathlib import Path
from urllib.parse import urlparse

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
THUMB_W, THUMB_H = 92, 70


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


def chart_axis(kind, series):
    """(mínimo, máximo, divisões) do eixo vertical de um gráfico."""
    values = [v for s in series for v in s["values"]]
    low, high = min(values), max(values)
    if kind == "bar" or (low >= 0 and low < 0.35 * high):
        low = min(low, 0.0)          # barras (e séries perto de zero) partem do zero
    else:
        low -= (high - low) * 0.25   # linha/área: foca na variação, sem achatar a curva
    if high == low:
        high = low + 1
    return min((nice_range(low, high, n) + (n,) for n in (2, 3, 4, 5)),
               key=lambda r: (r[1] - r[0], r[2]))   # a faixa redonda mais justa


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


def has_confirm(data):
    return any(b.get("type") == "confirm" for b in (data or {}).get("blocks") or [])


# ---------------- QML ----------------

def rich_text(text, mono="monospace"):
    """HTML seguro para o Qt: escapa tudo e só então aplica **negrito** e `código`."""
    safe = html.escape(str(text), quote=False)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)
    safe = re.sub(r"`([^`]+)`", rf"<span style=\"font-family:'{mono}'\">\1</span>", safe)
    return f'<div style="white-space:pre-wrap">{safe}</div>'


def _prepare_block(block, data, mono):
    block = dict(block)
    kind = block.get("type")
    labels = data.get("labels") or {}
    if kind in ("text", "callout"):
        block["rich"] = rich_text(block["text"], mono)
    if kind == "meter":
        fraction = block["value"] / block["max"]
        block["fraction"] = min(max(fraction, 0.0), 1.0)
        block["display"] = block.get("display") or f"{100 * fraction:.0f}%"
    elif kind == "bars":
        peak = max(abs(i["value"]) for i in block["items"]) or 1
        block["items"] = [dict(i, fraction=abs(i["value"]) / peak,
                               display=fmt_number(i["value"], block.get("unit", ""))) for i in block["items"]]
    elif kind == "chart":
        names = [s.get("name") for s in block["series"]]
        block["legend"] = names if len([n for n in names if n]) > 1 else []
    elif kind == "list":
        block["items"] = [dict(i, rich=rich_text(i["title"], mono)) for i in block["items"]]
    elif kind == "table":
        columns = block.get("columns") or []
        width = len(columns) or max(len(row) for row in block["rows"])
        block["width"] = max(width, 1)
        block["cells"] = [row[c] if c < len(row) else "" for row in block["rows"] for c in range(width)]
    elif kind == "image":
        path = block.get("image")
        block["source"] = Path(path).absolute().as_uri() if path else ""
    elif kind == "links":
        block["items"] = [dict(i, host=i.get("host") or urlparse(i.get("url", "")).hostname or "")
                          for i in block["items"]]
    elif kind == "confirm":
        block["approve"] = block.get("approve") or labels.get("approve", "Approve")
        block["deny"] = block.get("deny") or labels.get("deny", "Deny")
    return block


def prepare(data, mono="monospace"):
    """Dados do motor prontos para o QML: contas e textos resolvidos, confirmação à parte.
    Um bloco com problema é ignorado; os outros aparecem."""
    blocks, footer = [], None
    for block in data.get("blocks") or []:
        try:
            ready = _prepare_block(block, data, mono)
        except (KeyError, TypeError, ValueError, ZeroDivisionError, AttributeError):
            continue
        if ready.get("type") == "confirm":
            footer = ready
        else:
            blocks.append(ready)
    labels = data.get("labels") or {}
    return {"title": str(data.get("title") or ""), "width": WIDE if data.get("size") == "wide" else WIDTH,
            "blocks": blocks, "footer": footer,
            "labels": {"copy": labels.get("copy", "Copy"), "copied": labels.get("copied", "Copied ✓")}}
