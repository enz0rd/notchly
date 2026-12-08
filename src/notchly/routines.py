"""
Rotinas: uma frase dispara várias ações. Ficam num JSON que o usuário edita:

    {"modo foco": [{"tool": "set_volume", "arguments": {"mute": true}},
                   {"wait": 5},
                   {"tool": "open_app", "arguments": {"name": "editor"}}]}

Cada passo é uma ferramenta comum do assistente, com as mesmas confirmações.
"""

from .store import load_json, save_json

MAX_STEPS = 20
MAX_WAIT = 120
# "routine": uma rotina não chama outra; "computer": precisa do modelo olhando a tela
NOT_ALLOWED = {"routine", "computer"}

EXAMPLES = {
    "pt": {
        "modo foco": [{"tool": "close_app", "arguments": {"name": "Discord"}},
                      {"tool": "set_volume", "arguments": {"mute": True}}],
        "modo trabalho": [{"tool": "set_volume", "arguments": {"mute": False, "percent": 30}},
                          {"tool": "open_app", "arguments": {"name": "navegador"}},
                          {"wait": 3},
                          {"tool": "media_control", "arguments": {"action": "play_pause"}}],
    },
    "en": {
        "focus mode": [{"tool": "close_app", "arguments": {"name": "Discord"}},
                       {"tool": "set_volume", "arguments": {"mute": True}}],
        "work mode": [{"tool": "set_volume", "arguments": {"mute": False, "percent": 30}},
                      {"tool": "open_app", "arguments": {"name": "browser"}},
                      {"wait": 3},
                      {"tool": "media_control", "arguments": {"action": "play_pause"}}],
    },
}


def ensure_file(path, language):
    if not path.exists():
        save_json(path, EXAMPLES.get(language.split("-")[0], EXAMPLES["en"]))


def load(path):
    """{nome: [passos]}; também aceita {nome: {"steps": [...]}}."""
    found = {}
    for name, value in load_json(path, {}).items():
        steps = value.get("steps") if isinstance(value, dict) else value
        if isinstance(steps, list) and steps:
            found[str(name)] = steps
    return found


def find(routines, query, normalize=str.lower):
    wanted = normalize(query)
    if not wanted:
        return None
    for name in routines:
        if normalize(name) == wanted:
            return name
    close = [name for name in routines if wanted in normalize(name) or normalize(name) in wanted]
    return close[0] if len(close) == 1 else None


def run(steps, call, tools, sleep, cancelled=lambda: False):
    """Executa os passos e devolve o que aconteceu em cada um."""
    report = []
    for number, step in enumerate(steps[:MAX_STEPS], 1):
        if cancelled():
            report.append("Stopped by the user.")
            break
        if not isinstance(step, dict):
            report.append(f"{number}: skipped, not a step")
            continue
        if "wait" in step:
            try:
                remaining = min(max(float(step["wait"]), 0.0), MAX_WAIT)
            except (TypeError, ValueError):
                remaining = 0.0
            while remaining > 0 and not cancelled():
                sleep(min(0.2, remaining))
                remaining -= 0.2
            continue
        name, arguments = str(step.get("tool") or ""), step.get("arguments") or {}
        if name in NOT_ALLOWED or name not in tools or not isinstance(arguments, dict):
            report.append(f"{number}: skipped, '{name}' cannot be used in a routine")
            continue
        output = call(name, arguments)
        text = output.get("message", "") if isinstance(output, dict) else str(output)
        report.append(f"{number} {name}: {text[:160]}")
    return report
