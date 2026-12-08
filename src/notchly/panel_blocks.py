"""
Blocos do painel abaixo do notch.

O painel é montado com blocos genéricos (números, barras, gráficos, tabelas,
listas, links, imagens, botões...). A IA compõe o que precisar com a ferramenta
show_panel; o Notchly usa os mesmos blocos para uso do sistema, pesquisa,
textos e confirmações.

Tudo que vem da IA passa por sanitize(): tipos desconhecidos são ignorados,
textos e listas têm limites, links só http(s), imagens são baixadas pelo motor
(só de endereços públicos) e botões só copiam texto ou abrem um link. O bloco
"confirm" (aprovar/recusar) é exclusivo do Notchly: a IA não consegue criar um.
"""

import math
from urllib.parse import urlparse

MAX_BLOCKS = 24
MAX_TEXT = 4000
MAX_SHORT = 160
MAX_ITEMS = 40
MAX_POINTS = 120
MAX_SERIES = 4
MAX_COLUMNS = 6
MAX_IMAGES = 6
TONES = ("info", "success", "warning", "danger")
TEXT_STYLES = ("body", "title", "muted", "caption", "large")
CHART_KINDS = ("line", "area", "bar")

# Descrição curta de cada bloco: vai para a descrição da ferramenta (o modelo lê)
BLOCK_HELP = {
    "text": 'text (+style: body|title|large|muted|caption). **bold** works',
    "stats": "items[{label, value, hint?, trend?: up|down}]: big numbers side by side",
    "meter": "label, value, max? (default 100), display? (e.g. '7.2 / 16 GB'): progress bar",
    "bars": "items[{label, value}], unit?: horizontal bar chart comparing values",
    "chart": "kind: line|area|bar, labels[], series[{name, values[]}], unit?: chart over time or categories",
    "list": "items[string or {title, subtitle?, value?}], ordered?: list",
    "steps": "items[{title, subtitle?, done?}]: checklist / step-by-step",
    "table": "columns[], rows[[...]]: table",
    "kv": "items[{label, value}]: key-value details",
    "chips": "items[string]: tags",
    "code": "text, language?: monospace block with a copy button",
    "callout": "text, tone: info|success|warning|danger: highlighted note",
    "quote": "text, author?: quotation",
    "image": "url (public https image), caption?",
    "links": "items[{title, url, snippet?, image?}]: clickable link cards",
    "buttons": "items[{label, action: copy|open, value}]: copy text or open an https link",
    "divider": "separator line",
}
MODEL_TYPES = set(BLOCK_HELP)
INTERNAL_TYPES = {"confirm"}     # só o motor cria (botões aprovar/recusar)


def _text(value, limit=MAX_SHORT):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = " ".join(str(value).split()) if limit <= MAX_SHORT else str(value).strip()
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _number(value):
    try:
        number = float(str(value).replace(",", ".")) if not isinstance(value, (int, float)) else float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _url(value):
    url = str(value or "").strip()
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https") and parsed.hostname:
        return url
    return None


def _items(value, limit=MAX_ITEMS):
    return list(value)[:limit] if isinstance(value, (list, tuple)) else []


def _clean_block(block, images):
    kind = str(block.get("type") or "").strip().lower()
    if kind == "text":
        text = _text(block.get("text"), MAX_TEXT)
        style = block.get("style") if block.get("style") in TEXT_STYLES else "body"
        return {"type": "text", "text": text, "style": style} if text else None
    if kind == "stats":
        items = []
        for item in _items(block.get("items"), 6):
            if isinstance(item, dict) and (item.get("label") or item.get("value") is not None):
                clean = {"label": _text(item.get("label")), "value": _text(item.get("value"), 40)}
                if item.get("hint"):
                    clean["hint"] = _text(item.get("hint"), 60)
                if item.get("trend") in ("up", "down"):
                    clean["trend"] = item["trend"]
                items.append(clean)
        return {"type": "stats", "items": items} if items else None
    if kind == "meter":
        value, maximum = _number(block.get("value")), _number(block.get("max", 100)) or 100.0
        if value is None or maximum <= 0:
            return None
        clean = {"type": "meter", "label": _text(block.get("label")), "value": value, "max": maximum}
        if block.get("display"):
            clean["display"] = _text(block.get("display"), 40)
        return clean
    if kind == "bars":
        items = [{"label": _text(i.get("label"), 60), "value": _number(i.get("value"))}
                 for i in _items(block.get("items"), 20) if isinstance(i, dict)]
        items = [i for i in items if i["value"] is not None]
        return {"type": "bars", "items": items, "unit": _text(block.get("unit"), 12)} if items else None
    if kind == "chart":
        series = []
        for item in _items(block.get("series"), MAX_SERIES):
            if not isinstance(item, dict):
                continue
            values = [_number(v) for v in _items(item.get("values"), MAX_POINTS)]
            values = [v for v in values if v is not None]
            if len(values) >= 2 or (values and block.get("kind") == "bar"):
                series.append({"name": _text(item.get("name"), 40), "values": values})
        if not series and isinstance(block.get("values"), list):   # atalho: uma série só
            values = [v for v in (_number(v) for v in block["values"][:MAX_POINTS]) if v is not None]
            if values:
                series = [{"name": "", "values": values}]
        if not series:
            return None
        labels = [_text(label, 24) for label in _items(block.get("labels"), MAX_POINTS)]
        return {"type": "chart", "kind": block.get("kind") if block.get("kind") in CHART_KINDS else "line",
                "labels": labels, "series": series, "unit": _text(block.get("unit"), 12)}
    if kind in ("list", "steps"):
        items = []
        for item in _items(block.get("items")):
            if isinstance(item, dict):
                clean = {"title": _text(item.get("title") or item.get("text"), 200)}
                if item.get("subtitle"):
                    clean["subtitle"] = _text(item.get("subtitle"), 300)
                if item.get("value") is not None and kind == "list":
                    clean["value"] = _text(item.get("value"), 40)
                if kind == "steps":
                    clean["done"] = bool(item.get("done"))
            else:
                clean = {"title": _text(item, 200)}
            if clean["title"]:
                items.append(clean)
        if not items:
            return None
        return {"type": kind, "items": items, "ordered": bool(block.get("ordered"))}
    if kind == "table":
        columns = [_text(c, 40) for c in _items(block.get("columns"), MAX_COLUMNS)]
        width = len(columns) or MAX_COLUMNS
        rows = [[_text(cell, 80) for cell in _items(row, width)]
                for row in _items(block.get("rows"), 30) if isinstance(row, (list, tuple))]
        return {"type": "table", "columns": columns, "rows": rows} if rows else None
    if kind == "kv":
        items = [{"label": _text(i.get("label"), 60), "value": _text(i.get("value"), 200)}
                 for i in _items(block.get("items"), 20) if isinstance(i, dict) and i.get("label")]
        return {"type": "kv", "items": items} if items else None
    if kind == "chips":
        items = [_text(i, 40) for i in _items(block.get("items"), 20) if _text(i, 40)]
        return {"type": "chips", "items": items} if items else None
    if kind == "code":
        text = str(block.get("text") or "").rstrip()[:MAX_TEXT]
        return {"type": "code", "text": text, "language": _text(block.get("language"), 20)} if text else None
    if kind == "callout":
        text = _text(block.get("text"), 1000)
        tone = block.get("tone") if block.get("tone") in TONES else "info"
        return {"type": "callout", "text": text, "tone": tone} if text else None
    if kind == "quote":
        text = _text(block.get("text"), 1000)
        return {"type": "quote", "text": text, "author": _text(block.get("author"), 80)} if text else None
    if kind == "image":
        url = _url(block.get("url"))
        if not url or len(images) >= MAX_IMAGES:
            return None
        clean = {"type": "image", "url": url, "caption": _text(block.get("caption"), 200)}
        images.append(clean)
        return clean
    if kind == "links":
        items = []
        for item in _items(block.get("items"), 10):
            if not isinstance(item, dict):
                continue
            url = _url(item.get("url"))
            if not url:
                continue
            clean = {"title": _text(item.get("title") or url, 200), "url": url,
                     "host": urlparse(url).hostname or "", "snippet": _text(item.get("snippet"), 300)}
            if _url(item.get("image")) and len(images) < MAX_IMAGES:
                clean["image_url"] = item["image"]
                images.append(clean)
            items.append(clean)
        return {"type": "links", "items": items} if items else None
    if kind == "buttons":
        items = []
        for item in _items(block.get("items"), 4):
            if not isinstance(item, dict):
                continue
            action = item.get("action")
            value = item.get("value")
            if action == "open":
                value = _url(value)
            elif action == "copy":
                value = str(value or "")[:MAX_TEXT] or None
            else:
                value = None
            if value:
                items.append({"label": _text(item.get("label"), 30) or action, "action": action, "value": value})
        return {"type": "buttons", "items": items} if items else None
    if kind == "divider":
        return {"type": "divider"}
    return None


def sanitize(blocks):
    """Blocos vindos da IA, prontos para o painel. Devolve (blocos, imagens a baixar).

    Cada item de `imagens` é o próprio dict do bloco: quem baixa grava o caminho
    local em ["image"] (o painel nunca acessa a rede)."""
    clean, images = [], []
    for block in _items(blocks, MAX_BLOCKS):
        if not isinstance(block, dict):
            continue
        if str(block.get("type", "")).lower() in INTERNAL_TYPES:
            continue
        result = _clean_block(block, images)
        if result is not None:
            clean.append(result)
    return clean, images


def tool_help():
    return "; ".join(f"{name}: {text}" for name, text in BLOCK_HELP.items())


# ---------- layouts do próprio Notchly ----------

def _gb(value):
    return f"{value / 2**30:.1f} GB"


def system_blocks(info, labels):
    blocks = []
    cpu = info.get("cpu") or {}
    stats = [{"label": labels["cpu"], "value": f"{cpu.get('percent', 0):.0f}%",
              "hint": f"{cpu['temp']:.0f} °C" if cpu.get("temp") else f"{cpu.get('cores', '')} threads"}]
    mem = info.get("memory") or {}
    if mem.get("total"):
        stats.append({"label": labels["memory"], "value": f"{100 * mem['used'] / mem['total']:.0f}%",
                      "hint": f"{_gb(mem['used'])} / {_gb(mem['total'])}"})
    for gpu in (info.get("gpus") or [])[:1]:
        stats.append({"label": "GPU", "value": f"{gpu.get('util', 0):.0f}%",
                      "hint": f"{gpu['temp']:.0f} °C" if gpu.get("temp") else ""})
    blocks.append({"type": "stats", "items": stats})
    if cpu.get("model"):
        blocks.append({"type": "text", "text": cpu["model"], "style": "caption"})
    if mem.get("total"):
        blocks.append({"type": "meter", "label": labels["memory"], "value": mem["used"], "max": mem["total"],
                       "display": f"{_gb(mem['used'])} / {_gb(mem['total'])}"})
    swap = info.get("swap") or {}
    if swap.get("total"):
        blocks.append({"type": "meter", "label": labels["swap"], "value": swap["used"], "max": swap["total"],
                       "display": f"{_gb(swap['used'])} / {_gb(swap['total'])}"})
    for gpu in info.get("gpus") or []:
        if gpu.get("mem_total"):
            blocks.append({"type": "meter", "label": f"{labels['vram']} · {gpu.get('name', 'GPU')}",
                           "value": gpu["mem_used"], "max": gpu["mem_total"],
                           "display": f"{_gb(gpu['mem_used'])} / {_gb(gpu['mem_total'])}"})
    for disk in info.get("disks") or []:
        if disk.get("total"):
            blocks.append({"type": "meter", "label": f"{labels['disk']} {disk['mount']}", "value": disk["used"],
                           "max": disk["total"], "display": f"{_gb(disk['used'])} / {_gb(disk['total'])}"})
    top = info.get("top") or []
    if top:
        blocks.append({"type": "text", "text": labels["top"], "style": "muted"})
        blocks.append({"type": "table", "columns": [labels["process"], "CPU", labels["memory"]],
                       "rows": [[p["name"], f"{p['cpu']:.0f}%", f"{p['rss'] / 2**20:.0f} MB"] for p in top]})
    footer = " · ".join(x for x in (f"{labels['uptime']} {info.get('uptime', '')}" if info.get("uptime") else "",
                                    f"{labels.get('load', 'Load')} {info['load']}" if info.get("load") else "")
                     if x)
    if footer:
        blocks.append({"type": "text", "text": footer, "style": "caption"})
    return blocks


def search_blocks(cards):
    return [{"type": "links", "items": cards}]


def text_blocks(text, labels):
    return [{"type": "text", "text": text, "style": "body", "selectable": True},
            {"type": "buttons", "items": [{"label": labels["copy"], "action": "copy", "value": text,
                                           "accent": True}]}]


def confirm_blocks(labels, question="", command="", detail="", hint="", danger=False):
    blocks = []
    if question:
        blocks.append({"type": "text", "text": question, "style": "body"})
    if command:
        blocks.append({"type": "code", "text": command, "copy": False})
    if detail:
        blocks.append({"type": "text", "text": detail, "style": "muted"})
    if danger:
        blocks.append({"type": "callout", "text": labels["danger"], "tone": "warning"})
    blocks.append({"type": "confirm", "hint": "" if danger else hint,
                   "approve": labels["approve"], "deny": labels["deny"], "danger": bool(danger)})
    return blocks
