"""Registro do que o assistente fez (uma linha JSON por ação), para conferir depois."""

import json
import os
import threading
from datetime import datetime

MAX_BYTES = 1_000_000
KEEP_LINES = 2000
_lock = threading.Lock()


def record(path, action, result):
    first = str(result).strip().split("\n", 1)[0][:160]   # nunca o conteúdo de arquivos ou páginas
    entry = {"time": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "action": action, "result": first}
    with _lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > MAX_BYTES:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-KEEP_LINES:]
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as file:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass      # o registro nunca atrapalha a ação


def recent(path, limit=10):
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    entries = []
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
        if len(entries) >= limit:
            break
    return entries[::-1]
