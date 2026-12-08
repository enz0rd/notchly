"""
Textos, estado e itens do menu da bandeja, sem toolkit: usados pela bandeja
em D-Bus (tray.py, Linux) e pela bandeja em Qt (tray_qt.py).
"""

TEXT = {
    "pt": {"listening": "{name} está ouvindo — diga “{phrase}”", "paused": "{name} está pausado",
           "pause": "Pausar escuta", "resume": "Retomar escuta",
           "quick": "Alterar nome e idioma…", "settings": "Todas as configurações…", "quit": "Sair",
           "manage": "Rotinas e agendas…",
           "auto": "Modo automático (comandos seguros sem perguntar)"},
    "en": {"listening": "{name} is listening — say “{phrase}”", "paused": "{name} is paused",
           "pause": "Pause listening", "resume": "Resume listening",
           "quick": "Change name and language…", "settings": "All settings…", "quit": "Quit",
           "manage": "Routines and calendars…",
           "auto": "Automatic mode (safe commands without asking)"},
    "es": {"listening": "{name} está escuchando — di “{phrase}”", "paused": "{name} está en pausa",
           "pause": "Pausar", "resume": "Reanudar",
           "quick": "Cambiar nombre e idioma…", "settings": "Todos los ajustes…", "quit": "Salir",
           "manage": "Rutinas y calendarios…",
           "auto": "Modo automático (comandos seguros sin preguntar)"},
}

DEFAULT_STATE = {"name": "Notchly", "phrase": "", "paused": False, "lang": "pt-BR", "auto": False}


def update_state(state, message):
    state.update({k: v for k, v in message.items() if k in state})


def texts(state):
    return TEXT.get(str(state["lang"]).split("-")[0], TEXT["en"])


def status_line(state):
    key = "paused" if state["paused"] else "listening"
    return texts(state)[key].format(name=state["name"], phrase=state["phrase"])


def title(state):
    return f"Notchly — {state['name']}"


def menu(state):
    """Itens na ordem do menu; None é um separador."""
    t = texts(state)
    paused = state["paused"]
    return [
        {"key": "status", "label": status_line(state), "enabled": False},
        None,
        {"key": "toggle", "label": t["resume"] if paused else t["pause"],
         "icon": "media-playback-start" if paused else "media-playback-pause"},
        {"key": "auto", "label": t.get("auto", TEXT["en"]["auto"]), "checked": bool(state["auto"])},
        {"key": "manage", "label": t["manage"], "icon": "view-calendar"},
        {"key": "quick", "label": t["quick"], "icon": "preferences-desktop-locale"},
        {"key": "settings", "label": t["settings"], "icon": "configure"},
        None,
        {"key": "quit", "label": t["quit"], "icon": "application-exit"},
    ]


def action_for(key, state):
    """Ação enviada ao motor quando o item é clicado."""
    if key == "toggle":
        return "resume" if state["paused"] else "pause"
    if key == "auto":
        # Ligar pede confirmação no painel do notch; desligar é imediato
        return "auto_mode_off" if state["auto"] else "auto_mode_on"
    return {"manage": "manage", "quick": "quick_settings", "settings": "settings", "quit": "quit"}.get(key)
