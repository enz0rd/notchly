"""Arquivos JSON pequenos do usuário (lembretes, preferências...), gravados de uma vez só."""

import json
import os


def load_json(path, default):
    """Conteúdo do arquivo, ou `default` se não existir. Um arquivo estragado é
    guardado ao lado (.bad) em vez de ser sobrescrito na próxima gravação."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        data = None
    if not isinstance(data, type(default)):
        try:
            os.replace(path, path.with_suffix(path.suffix + ".bad"))
        except OSError:
            pass
        return default
    return data


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.chmod(0o600)
    tmp.replace(path)


def save_json(path, data):
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
