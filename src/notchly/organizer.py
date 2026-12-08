"""
Ferramentas de organização: lembretes, agenda, notas, preferências, rotinas,
alertas e o registro de ações. Cada uma é uma ferramenta só com `action`, para
não encher o contexto do modelo com dezenas delas.

O motor chama setup(); sem isso nada é lido nem gravado.
"""

import time
from datetime import datetime, timedelta
from pathlib import Path

from . import agenda, cloudcal, config, history, memory, notes, routines
from .dates import WEEKDAY_NAMES, trust_spoken_day
from .reminders import ReminderError, Reminders, parse_when

actions = None             # o módulo actions, que se registra aqui ao ser importado (evita ciclo)
reminder_store = None      # reminders.Reminders
memory_store = None        # memory.Memory (None quando o cérebro é um serviço externo)
settings = {}              # a configuração do motor (a mesma dict, alterada na hora)
routines_file = None
calendar_file = None
calendar_accounts = None   # cloudcal.Accounts (Google, Outlook, iCloud)
notes_folder = None
cancelled = lambda: False  # noqa: E731  o usuário chamou o assistente de novo


def setup(cfg, allow_memory=True, data_dir=None, config_dir=None, state_dir=None):
    global reminder_store, memory_store, settings, routines_file, calendar_file, calendar_accounts, notes_folder
    data_dir = Path(data_dir or config.DATA_DIR)
    settings = cfg
    reminder_store = Reminders(data_dir / "reminders.json")
    memory_store = memory.Memory(data_dir / "memory.json") if allow_memory else None
    routines_file = Path(config_dir or config.CONFIG_DIR) / "routines.json"
    calendar_file = Path(cfg.get("calendar_file") or data_dir / "agenda.ics").expanduser()
    calendar_accounts = cloudcal.Accounts(data_dir / "calendar_accounts.json")
    notes_folder = Path(cfg["notes_folder"]).expanduser() if cfg.get("notes_folder") else None
    actions.history_file = Path(state_dir or config.STATE_DIR) / "actions.jsonl"


def _notes_folder():
    return notes_folder or actions.xdg_user_dir("DOCUMENTS") / "Notchly"


def _when_text(moment, now=None):
    now = now or datetime.now()
    days = (moment.date() - now.date()).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else f"{moment:%A %Y-%m-%d}"
    return f"{day} at {moment:%H:%M}"


def _panel(title_key, items):
    labels = actions._labels()
    actions._show(labels[title_key], [{"type": "list", "items": items[:40]}])


def _events(first, days=1, remote=True, remote_days=None):
    """(compromissos da agenda local e das contas conectadas, [contas que falharam])."""
    found = agenda.events(calendar_file, first, days) if calendar_file else []
    problems = []
    if remote and calendar_accounts is not None and calendar_accounts.all():
        online, problems = cloudcal.events(calendar_accounts, first, min(days, remote_days or days))
        if online:
            actions.untrusted_seen = True      # convites trazem texto escrito por terceiros
        found = sorted(found + online, key=lambda e: (e["date"], e["time"], e["title"]))
    return found, problems


def _source(event):
    return cloudcal.NAMES.get(event.get("account"), "")


def _unreachable(problems):
    return ("\nCould not read: " + "; ".join(problems) + ". Tell the user." if problems else "")


def _agenda_panel(day, new=None, remote=True):
    """O dia na agenda (compromissos e lembretes juntos), com o que acabou de ser criado marcado.
    `new` é o uid do compromisso ou o número do lembrete."""
    labels = actions._labels()
    code = settings.get("language", "en-US").split("-")[0]
    rows = []
    try:
        for e in _events(day, remote=remote)[0]:
            subtitle = " · ".join(filter(None, [e["time"] or labels["all_day"], _source(e)]))
            rows.append((e["time"], e["title"], subtitle, e["uid"]))
    except (OSError, ValueError):
        pass       # a agenda é só visual aqui: a criação já deu certo
    for i in reminder_store.pending() if reminder_store else []:
        due = reminder_store.due_of(i)
        if due.date() == day and i["kind"] != "timer":
            rows.append((f"{due:%H:%M}", i["text"] or "⏰", f"{due:%H:%M} · {labels['reminder_item']}", i["id"]))
    items = [{"title": title, "subtitle": subtitle, **({"value": "✓ " + labels["new_item"]} if key == new else {})}
             for _, title, subtitle, key in sorted(rows, key=lambda r: (r[0], r[1]))]
    weekday_name = WEEKDAY_NAMES.get(code, WEEKDAY_NAMES["en"])[day.weekday()].capitalize()
    blocks = [{"type": "text", "text": f"{weekday_name}, {day:%d/%m}", "style": "large"}]
    blocks.append({"type": "list", "items": items[:20]} if items else
                  {"type": "text", "text": labels["empty_day"], "style": "muted"})
    actions._show(labels["agenda_title"], blocks)


def _confirm_delete(what):
    return actions._confirm(actions.strings["confirm_delete"].format(what=what), kind="delete", command=what)


# ---------- lembretes e timers ----------

def reminder(action, text=None, when=None, which=None, in_minutes=None, in_seconds=None, at=None):
    if reminder_store is None:
        return "Reminders are not available."
    # Modelos pequenos preenchem o que não usam com "None", "" ou 0
    empty = (None, "", 0, "0", "None", "null")
    in_minutes, in_seconds, at = (None if v in empty else v for v in (in_minutes, in_seconds, when or at))
    if at:      # o horário dito vale mais que uma conta de minutos feita pelo modelo
        in_minutes = in_seconds = None
    at = trust_spoken_day(at, actions.user_text)
    try:
        if action == "create":
            due, timer = parse_when(in_seconds, in_minutes, at)
            item = reminder_store.add(text, due, timer)
            label = f"'{item['text']}'" if item["text"] else "(no text)"
            if not timer:       # o timer aparece como contagem no notch
                _agenda_panel(due.date(), item["id"], remote=False)
            return f"Set {item['kind']} #{item['id']} {label} for {_when_text(due)}."
        if action == "list":
            items = reminder_store.pending()
            if not items:
                return "There are no pending reminders or timers."
            _panel("reminders_title", [{"title": i["text"] or "⏱", "subtitle":
                                        f"{reminder_store.due_of(i):%d/%m %H:%M}", "value": f"#{i['id']}"}
                                       for i in items])
            return "Pending:\n" + "\n".join(
                f"#{i['id']} {i['text'] or 'timer'}: {_when_text(reminder_store.due_of(i))}" for i in items)
        if action in ("cancel", "edit"):
            everything = action == "cancel" and actions.normalize(which or "") in ("all", "tudo", "todos")
            found = reminder_store.pending() if everything else reminder_store.find(which, actions.normalize)
            if not found:
                return "No reminder matched. Call reminder action=list to see them."
            if everything:
                if len(found) > 1 and not _confirm_delete(f"{len(found)} reminders"):
                    return "The user did not confirm; nothing was cancelled."
                return f"Cancelled {reminder_store.remove([i['id'] for i in found])} reminders."
            if len(found) > 1:
                return "Several reminders match; ask which one: " + "; ".join(
                    f"#{i['id']} {i['text']}" for i in found)
            item = found[0]
            if action == "cancel":
                reminder_store.remove([item["id"]])
                return f"Cancelled #{item['id']} '{item['text']}'."
            due = None
            if in_minutes or in_seconds or at:
                due = parse_when(in_seconds, in_minutes, at)[0]
            item = reminder_store.update(item["id"], text, due)
            if item["kind"] != "timer":
                _agenda_panel(reminder_store.due_of(item).date(), item["id"], remote=False)
            return f"Updated #{item['id']} '{item['text']}': {_when_text(reminder_store.due_of(item))}."
    except ReminderError as error:
        return f"Not done: {error}."
    return f"Unknown reminder action: {action}"


# ---------- agenda ----------

def calendar(action, title=None, date=None, time=None, duration_minutes=60, days=1):
    if calendar_file is None:
        return "The calendar is not available."
    date = trust_spoken_day(date, actions.user_text)
    try:
        if action == "list":
            first = agenda.parse_date(date)
            span = min(max(int(days or 1), 1), 366)
            found, problems = _events(first, span)
            if not found:
                return f"Nothing in the calendar from {first} for {span} day(s)." + _unreachable(problems)
            _panel("agenda_title", [{"title": e["title"], "subtitle": " · ".join(filter(None, [
                f"{e['date']:%d/%m} {e['time']}".strip(), _source(e)]))} for e in found])
            return "Events:\n" + "\n".join(
                f"{e['date']:%A %Y-%m-%d} {e['time'] or '(all day)'}: {e['title']}"
                for e in found[:40]) + _unreachable(problems)
        if action == "add":
            if not str(title or "").strip() or not date:
                return "title and date are required to add an event."
            day, clock = agenda.parse_date(date), agenda.parse_clock(time)
            title = str(title).strip()[:200]
            target = calendar_accounts.write_target() if calendar_accounts is not None else "local"
            note = ""
            if target != "local":
                try:
                    uid = cloudcal.add(calendar_accounts, target, title, day, clock, duration_minutes or 60)
                    note = f" in {cloudcal.NAMES[target]}"
                except cloudcal.CalendarError as error:
                    # O compromisso não pode se perder: fica local e o usuário é avisado
                    note = (f" in the local calendar only, because {cloudcal.NAMES[target]} failed: {error}. "
                            "Tell the user")
                    target = "local"
            if target == "local":
                uid = agenda.add(calendar_file, title, day, clock, duration_minutes or 60)
            _agenda_panel(day, uid)
            return (f"Added '{title}' on {day:%A %Y-%m-%d}" + (f" at {clock:%H:%M}" if clock else " (all day)")
                    + note + ".")
        if action == "remove":
            first = agenda.parse_date(date)
            wanted = actions.normalize(title or "")
            if not wanted:
                return "title is required to remove an event."
            found = {}
            # sem data, as contas online são procuradas só nos próximos dois meses
            events, problems = _events(first, 1 if date else 366, remote_days=62)
            for event in events:
                if wanted in actions.normalize(event["title"]):
                    found.setdefault((event.get("account"), event["uid"]), event)
            if not found:
                far = "" if date or not calendar_accounts.all() else \
                    " Online calendars were searched 62 days ahead; ask for the date if it is later."
                return "No event matched." + far + _unreachable(problems)
            if len(found) > 1:
                return "Several events match; ask which date: " + "; ".join(
                    f"{e['title']} on {e['date']}" for e in list(found.values())[:10])
            event = next(iter(found.values()))
            what = " · ".join(filter(None, [f"{event['title']} ({event['date']:%d/%m})", _source(event)])) \
                + (" ↻" if event["repeats"] else "")
            if not _confirm_delete(what):
                return "The user did not confirm; nothing was removed."
            if event.get("account"):
                cloudcal.remove(calendar_accounts, event)
            elif not agenda.remove(calendar_file, event["uid"]):
                return "It could not be removed."
            _agenda_panel(event["date"])
            return "Removed."
    except (ValueError, OSError, cloudcal.CalendarError) as error:
        return f"Not done: {error}."
    return f"Unknown calendar action: {action}"


# ---------- notas ----------

def notes_tool(action, text=None, title=None, query=None):
    try:
        folder = _notes_folder()
        if action == "add":
            path = notes.add(folder, text, title)
            labels = actions._labels()
            heading, _, body = notes.read(path).partition("\n\n")
            actions._show(labels["note_saved"], [
                {"type": "text", "text": heading.lstrip("# "), "style": "title"},
                {"type": "text", "text": body.strip()[:1500], "style": "body"},
                {"type": "divider"},
                {"type": "text", "text": f"{folder.name}/{path.name}", "style": "caption"}])
            return f"Note saved: {path}"
        if action in ("search", "list"):
            found = notes.search(folder, query or "" if action == "search" else "", actions.normalize)
            if not found:
                return f"No notes found in {folder}."
            _panel("notes_title", [{"title": path.stem, "subtitle": " ".join(body.split())[:140]}
                                   for path, body in found])
            actions.untrusted_seen = True      # uma nota pode ter texto copiado de qualquer lugar
            return f"Notes in {folder}:\n" + "\n".join(
                f"- {path.name}: {' '.join(body.split())[:300]}" for path, body in found)
    except (ValueError, OSError) as error:
        return f"Not done: {error}."
    return f"Unknown notes action: {action}"


# ---------- preferências ----------

def preferences(action, key=None, value=None):
    if memory_store is None:
        return ("Memory is turned off while Claude Code is the AI, so that nothing about the user is stored "
                "and sent to an external service.")
    try:
        if action == "remember":
            fact = f"{key}: {value}"
            # Depois de ler páginas ou arquivos, o pedido de guardar pode ter vindo deles
            if actions.untrusted_seen and not actions._confirm(
                    actions.strings["confirm_remember"].format(text=fact), kind="memory", command=fact):
                return "The user did not confirm; nothing was stored."
            key, value = memory_store.remember(key, value)
            return f"Remembered {key}: {value}."
        if action == "list":
            data = memory_store.all()
            if not data:
                return "Nothing is memorized."
            _panel("memory_title", [{"title": k, "subtitle": v} for k, v in data.items()])
            return "Memorized:\n" + "\n".join(f"- {k}: {v}" for k, v in data.items())
        if action == "forget":
            if actions.normalize(key or "") in ("all", "tudo", "everything"):
                keys = list(memory_store.all())
                if keys and not _confirm_delete(f"{len(keys)} memories"):
                    return "The user did not confirm; nothing was forgotten."
            else:
                keys = memory_store.matching(key or "", actions.normalize)
            removed = memory_store.forget(keys)
            return f"Forgot: {', '.join(removed)}." if removed else "Nothing matched."
    except (ValueError, OSError) as error:
        return f"Not done: {error}."
    return f"Unknown preferences action: {action}"


def memory_prompt():
    try:
        return memory_store.prompt() if memory_store is not None else ""
    except OSError:
        return ""


# ---------- rotinas ----------

def routine(name=None, action=None):
    if routines_file is None:
        return "Routines are not available."
    try:
        routines.ensure_file(routines_file, settings.get("language", "en-US"))
        found = routines.load(routines_file)
    except OSError as error:
        return f"Could not read the routines: {error}."
    if action == "list" or not name:
        if not found:
            return f"No routines are defined. They are edited in {routines_file}."
        _panel("routines_title", [{"title": n, "subtitle": ", ".join(
            str(s.get("tool") or f"wait {s.get('wait')}s") for s in steps if isinstance(s, dict))}
            for n, steps in found.items()])
        return f"Routines (edited in {routines_file}): " + ", ".join(found)
    chosen = routines.find(found, name, actions.normalize)
    if chosen is None:
        return f"No routine called '{name}'. Available: {', '.join(found) or 'none'}."

    def call(tool, arguments):
        actions.CALL_CACHE.clear()     # passos iguais são para repetir mesmo
        return actions.call(tool, arguments)

    report = routines.run(found[chosen], call, set(actions.FUNCTIONS), time.sleep, cancelled)
    return f"Ran '{chosen}'. " + "\n".join(report)


# ---------- alertas ----------

def alerts(enabled=None, memory_percent=None, disk_percent=None, temperature=None):
    changes = {}
    if enabled is not None:
        changes["monitor_alerts"] = bool(enabled) and str(enabled).lower() != "false"
    try:
        for key, value, low, high in (("alert_memory", memory_percent, 50, 99),
                                      ("alert_disk", disk_percent, 50, 99), ("alert_temp", temperature, 60, 105)):
            if value not in (None, ""):
                changes[key] = int(min(max(float(value), low), high))
    except (TypeError, ValueError):
        return "The limits must be numbers."
    if changes:
        settings.update(changes)
        try:
            saved = config.load()
            saved.update(changes)
            config.save(saved)
        except OSError as error:
            return f"Changed for now, but could not be saved: {error}."
    state = "on" if settings.get("monitor_alerts", True) else "off"
    return (f"Computer alerts are {state}: memory above {settings.get('alert_memory', 90)}%, disk above "
            f"{settings.get('alert_disk', 95)}%, temperature above {settings.get('alert_temp', 95)} °C.")


def action_history(limit=10):
    path = actions.history_file
    try:
        entries = history.recent(path, min(max(int(limit or 10), 1), 40)) if path else []
    except (TypeError, ValueError):
        return "limit must be a number."
    if not entries:
        return "No actions recorded yet."
    _panel("history_title", [{"title": e.get("action", ""), "subtitle": f"{e.get('time', '')}  {e.get('result', '')}"}
                             for e in entries])
    return "Recent actions:\n" + "\n".join(f"{e.get('time')} {e.get('action')}: {e.get('result')}" for e in entries)


# ---------- definições ----------

FUNCTIONS = {"reminder": reminder, "calendar": calendar, "notes": notes_tool, "preferences": preferences,
             "routine": routine, "alerts": alerts, "action_history": action_history}


def tools(tool):
    """Definições para o modelo; `tool` é actions._tool."""
    string, integer = {"type": "string"}, {"type": "integer"}

    def action(*values):
        return {"type": "string", "enum": list(values)}

    result = [
        tool("reminder", "Timers and reminders, announced by voice and notification. create: when is what the "
                         "user said, never calculated by you. cancel/edit: which = number or words of the "
                         "reminder ('all' to cancel every one).",
             {"action": action("create", "list", "cancel", "edit"),
              "text": {"type": "string", "description": "What to remind about (empty for a plain timer)"},
              "when": {"type": "string", "description": "A delay ('+10m', '+2h') or the day and time said: "
                                                        "'tomorrow 09:00', 'monday 08:30', '18:30', "
                                                        "'YYYY-MM-DD HH:MM'"},
              "which": string}, ["action"]),
        tool("calendar", "The user's calendar (local and connected accounts): appointments and meetings. list: date (default today) and "
                         "days (7 for the week). add: title, date, time (omit for all day). remove: title.",
             {"action": action("list", "add", "remove"), "title": string,
              "date": {"type": "string", "description": "YYYY-MM-DD, or the weekday the user named, "
                                                       "e.g. monday"},
              "time": {"type": "string", "description": "HH:MM, 24-hour"},
              "duration_minutes": integer, "days": integer}, ["action"]),
        tool("notes", "Quick notes saved as Markdown files. add: jot down an idea. search: find notes by words. "
                      "list: the latest ones.",
             {"action": action("add", "search", "list"), "text": string, "title": string, "query": string},
             ["action"]),
        tool("routine", "Run one of the user's routines (several actions at once). When they just say something "
                        "like 'focus mode' or 'work mode', call this with that name. Omit name only to list them.",
             {"name": string}),
        tool("alerts", "See or change the warnings about high memory, full disk and high temperature.",
             {"enabled": {"type": "boolean"}, "memory_percent": integer, "disk_percent": integer,
              "temperature": integer}),
        tool("action_history", "What you did on the computer recently, when the user asks.", {"limit": integer}),
    ]
    if memory_store is not None:
        result.append(tool(
            "preferences", "Facts the user wants remembered between conversations (city, name, favourite apps). "
                           "remember only when they ask or state a lasting preference; never passwords or codes. "
                           "forget: key, or 'all'.",
            {"action": action("remember", "list", "forget"), "key": string, "value": string}, ["action"]))
    return result


def date_lines(language="en-US", now=None):
    """Data de hoje e dos próximos dias, com o nome do dia no idioma do usuário:
    modelos pequenos erram "sexta que vem" sem isso."""
    now = now or datetime.now()
    code = language.split("-")[0]
    names = WEEKDAY_NAMES.get(code) if code != "en" else None

    def label(day):
        return f"{day:%A}" + (f" ({names[day.weekday()]})" if names else "") + f" = {day:%Y-%m-%d}"

    upcoming = "; ".join(label(now.date() + timedelta(days=n)) for n in range(1, 8))
    return f"Current date and time: {label(now.date())} {now:%H:%M}.\nNext days: {upcoming}."
