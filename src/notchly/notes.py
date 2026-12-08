"""Notas rápidas em Markdown, uma por arquivo, numa pasta do usuário."""

import re
from datetime import datetime

MAX_NOTE = 20_000
MAX_BYTES = 200_000
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def _title(title, text):
    chosen = " ".join(str(title or "").split()) or " ".join(str(text).split()[:6])
    return FORBIDDEN.sub(" ", chosen).strip(" .")[:60].strip(" .") or "note"


def add(folder, text, title="", now=None):
    text = str(text or "").strip()
    if not text:
        raise ValueError("the note is empty")
    if len(text) > MAX_NOTE:
        raise ValueError("the note is too long")
    now = now or datetime.now()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{now:%Y-%m-%d %H%M} {_title(title, text)}"
    path, number = folder / f"{name}.md", 1
    while True:
        try:
            with path.open("x", encoding="utf-8") as file:
                file.write(f"# {_title(title, text)}\n\n{text}\n")
            return path
        except FileExistsError:
            number += 1
            path = folder / f"{name} ({number}).md"


def _files(folder):
    """Do mais novo para o mais antigo. Links são ignorados: podem apontar para fora da pasta."""
    if not folder.is_dir():
        return []
    found = [p for p in folder.glob("*.md") if p.is_file() and not p.is_symlink()
             and p.stat().st_size <= MAX_BYTES]
    return sorted(found, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def search(folder, query="", normalize=str.lower, limit=8):
    """[(arquivo, texto)] com todas as palavras buscadas; sem busca, as mais recentes."""
    words = normalize(query).split()
    found = []
    for path in _files(folder):
        text = read(path)
        haystack = normalize(f"{path.stem} {text}")
        if all(word in haystack for word in words):
            found.append((path, text))
            if len(found) >= limit:
                break
    return found
