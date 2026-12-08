"""
Agendas online: Google Calendar, Outlook (Microsoft Graph) e iCloud (CalDAV).

Google e Microsoft entram por OAuth no navegador (código + PKCE, voltando para
127.0.0.1); o iCloud, com o Apple ID e uma senha de app. Os tokens ficam num JSON
só do usuário (permissão 600) e nunca vão para o log nem para o modelo.

Só biblioteca padrão. Todo acesso à rede passa por _request().
"""

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ElementTree
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import agenda
from .store import load_json, save_json

PROVIDERS = ("google", "outlook", "icloud")
NAMES = {"google": "Google", "outlook": "Outlook", "icloud": "iCloud"}
TIMEOUT = 12
MAX_BYTES = 8_000_000
MAX_PAGES = 10
DEADLINE = 7       # quanto um pedido falado espera pelas agendas online

GOOGLE_API = "https://www.googleapis.com/calendar/v3"
GRAPH_API = "https://graph.microsoft.com/v1.0"
ICLOUD_URL = "https://caldav.icloud.com/"
OAUTH = {
    "google": {
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/calendar.events "
                 "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
        "redirect": "http://127.0.0.1:{port}",
        "extra": {"access_type": "offline", "prompt": "consent"},
    },
    "outlook": {
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scope": "offline_access https://graph.microsoft.com/Calendars.ReadWrite",
        "redirect": "http://localhost:{port}",
        "extra": {"prompt": "select_account"},
    },
}


class CalendarError(Exception):
    """`code`: "auth" (conectar de novo), "gone", "network", "cancelled" ou "failed"."""

    def __init__(self, message, code="failed"):
        super().__init__(message)
        self.code = code


# ---------- rede ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _request(method, url, headers=None, body=None):
    """(status, cabeçalhos, bytes). Não segue redirecionamentos: a senha não vai a outro lugar sozinha."""
    if not url.startswith("https://"):
        raise CalendarError("refusing a connection without TLS")
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        # criado aqui, e não no import: o contexto TLS tem de vir depois do ajuste de certificados
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as response:
            return response.status, response.headers, response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read(100_000)
    except (urllib.error.URLError, OSError) as error:
        raise CalendarError(f"could not reach {urllib.parse.urlsplit(url).netloc}: "
                            f"{getattr(error, 'reason', error)}", "network") from None


def _check(status, data):
    if status in (401, 403):
        raise CalendarError(f"access refused ({status}): {_reason(data)}", "auth")
    if status in (404, 410):
        raise CalendarError(f"not found ({status}): {_reason(data)}", "gone")
    if status >= 300:
        raise CalendarError(f"the server answered {status}: {_reason(data)}")
    if len(data) > MAX_BYTES:
        raise CalendarError("the answer is too large")


def _reason(data):
    try:
        error = json.loads(data)["error"]
        return str(error.get("message") if isinstance(error, dict) else error)[:200]
    except (ValueError, KeyError, TypeError):
        return ""


# ---------- contas guardadas ----------

class Accounts:
    """{"accounts": {provedor: conta}, "write": "local" ou provedor}, relido a cada uso
    porque a tela de configuração e o assistente mexem no mesmo arquivo."""

    def __init__(self, path):
        self.path = path

    def _data(self):
        data = load_json(self.path, {})
        data.setdefault("accounts", {})
        return data

    def all(self):
        found = self._data()["accounts"]
        return {name: found[name] for name in PROVIDERS if name in found}

    def get(self, provider):
        return self._data()["accounts"].get(provider)

    def put(self, provider, account):
        data = self._data()
        data["accounts"][provider] = account
        save_json(self.path, data)

    def remove(self, provider):
        data = self._data()
        data["accounts"].pop(provider, None)
        if data.get("write") == provider:
            data["write"] = "local"
        save_json(self.path, data)

    def write_target(self):
        data = self._data()
        target = data.get("write", "local")
        return target if target in data["accounts"] else "local"

    def set_write_target(self, target):
        data = self._data()
        data["write"] = target
        save_json(self.path, data)


# ---------- login OAuth ----------

def _pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _wait_for_code(server, state, timeout, cancelled):
    """Atende o redirecionamento do navegador até vir o código desta tentativa."""
    result = {}

    class Handler(BaseHTTPRequestHandler):
        # O navegador pode abrir uma conexão e não mandar nada: sem limite, a de verdade nunca é atendida
        timeout = 3

        def do_GET(self):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            ours = secrets.compare_digest(query.get("state", "").encode(), state.encode())
            if ours:
                result.update(query)
            self.send_response(200 if ours else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if ours:
                mark = "✓" if "code" in query else "✕"
                self.wfile.write(f"<!doctype html><title>Notchly</title><body style='font:24px sans-serif;"
                                 f"text-align:center;margin-top:20vh'>{mark} Notchly".encode())

        def log_message(self, *args):      # o endereço tem o código de autorização
            pass

    server.RequestHandlerClass = Handler
    server.timeout = 0.5
    deadline = time.monotonic() + timeout
    while not result:
        if cancelled():
            raise CalendarError("cancelled", "cancelled")
        if time.monotonic() > deadline:
            raise CalendarError("the sign-in took too long", "cancelled")
        server.handle_request()
    if "code" not in result:
        raise CalendarError(f"sign-in refused: {result.get('error', 'no code')}", "auth")
    return result["code"]


def _token(provider, fields):
    status, _, data = _request("POST", OAUTH[provider]["token"],
                               {"Content-Type": "application/x-www-form-urlencoded"},
                               urllib.parse.urlencode(fields).encode())
    try:
        answer = json.loads(data)
    except ValueError:
        answer = {}
    if status != 200 or "access_token" not in answer:
        detail = answer.get("error_description") or answer.get("error") or status
        raise CalendarError(f"sign-in failed: {str(detail)[:200]}", "auth")
    return answer


def _store_tokens(account, answer):
    account["access_token"] = answer["access_token"]
    account["expires"] = time.time() + int(answer.get("expires_in") or 3600)
    if answer.get("refresh_token"):      # a Microsoft troca o refresh token a cada uso
        account["refresh_token"] = answer["refresh_token"]


def connect_oauth(provider, client_id, client_secret, open_browser, timeout=300, cancelled=lambda: False):
    """Abre o login no navegador e devolve a conta já com a lista de agendas."""
    client_id, client_secret = str(client_id or "").strip(), str(client_secret or "").strip()
    if not client_id:
        raise CalendarError("the client ID is missing", "auth")
    spec = OAUTH[provider]
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)
    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    try:
        redirect = spec["redirect"].format(port=server.server_address[1])
        query = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code",
                 "scope": spec["scope"], "state": state, "code_challenge": challenge,
                 "code_challenge_method": "S256", **spec["extra"]}
        open_browser(spec["authorize"] + "?" + urllib.parse.urlencode(query))
        code = _wait_for_code(server, state, timeout, cancelled)
    finally:
        server.server_close()
    fields = {"client_id": client_id, "code": code, "code_verifier": verifier,
              "grant_type": "authorization_code", "redirect_uri": redirect}
    if client_secret:
        fields["client_secret"] = client_secret
    account = {"client_id": client_id, "client_secret": client_secret}
    _store_tokens(account, _token(provider, fields))
    refresh_calendars(provider, account)
    return account


def _access_token(provider, account, accounts):
    if account.get("expires", 0) - 60 > time.time():
        return account["access_token"]
    fields = {"client_id": account["client_id"], "grant_type": "refresh_token",
              "refresh_token": account.get("refresh_token", "")}
    if account.get("client_secret"):
        fields["client_secret"] = account["client_secret"]
    _store_tokens(account, _token(provider, fields))
    if accounts is not None and accounts.get(provider):
        accounts.put(provider, account)
    return account["access_token"]


def _api(provider, account, accounts, method, url, body=None, headers=None):
    """Chamada JSON autenticada; devolve o dicionário da resposta."""
    headers = dict(headers or {})
    headers["Authorization"] = "Bearer " + _access_token(provider, account, accounts)
    if body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    status, _, data = _request(method, url, headers, body)
    _check(status, data)
    try:
        return json.loads(data) if data.strip() else {}
    except ValueError:
        raise CalendarError("the server sent something unexpected") from None


def _local(moment):
    """datetime com fuso -> horário local sem fuso."""
    return moment.astimezone().replace(tzinfo=None)


def _event(provider, calendar, ident, title, day, clock, repeats=False):
    return {"date": day, "time": clock, "title": title, "uid": ident, "repeats": repeats,
            "account": provider, "calendar": calendar}


def _span_days(provider, calendar, ident, title, start, end, first, last):
    """Um evento de dia inteiro aparece em cada dia que ocupa (`end` é o dia seguinte ao último)."""
    day = max(start, first)
    while day <= min(max(end - timedelta(days=1), start), last):
        yield _event(provider, calendar, ident, title, day, "")
        day += timedelta(days=1)


# ---------- Google ----------

def _google_calendars(account, accounts):
    answer = _api("google", account, accounts, "GET", GOOGLE_API + "/users/me/calendarList?maxResults=250")
    return [{"id": item["id"], "name": item.get("summaryOverride") or item.get("summary") or item["id"],
             "writable": item.get("accessRole") in ("owner", "writer"),
             "shown": bool(item.get("selected") or item.get("primary")),
             "primary": bool(item.get("primary"))} for item in answer.get("items", [])]


def _google_events(account, accounts, calendar, first, last):
    base = f"{GOOGLE_API}/calendars/{urllib.parse.quote(calendar, safe='')}/events"
    query = {"singleEvents": "true", "orderBy": "startTime", "maxResults": 250,
             "timeMin": datetime.combine(first, datetime.min.time()).astimezone().isoformat(),
             "timeMax": datetime.combine(last + timedelta(days=1), datetime.min.time()).astimezone().isoformat()}
    for _ in range(MAX_PAGES):
        answer = _api("google", account, accounts, "GET", base + "?" + urllib.parse.urlencode(query))
        for item in answer.get("items", []):
            start, end = item.get("start", {}), item.get("end", {})
            title = item.get("summary") or "—"
            if item.get("status") == "cancelled":
                continue
            if start.get("date"):
                yield from _span_days("google", calendar, item["id"], title, date.fromisoformat(start["date"]),
                                      date.fromisoformat(end.get("date") or start["date"]), first, last)
            elif start.get("dateTime"):
                moment = _local(datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00")))
                if first <= moment.date() <= last:
                    yield _event("google", calendar, item["id"], title, moment.date(), f"{moment:%H:%M}")
        if not answer.get("nextPageToken"):
            break
        query["pageToken"] = answer["nextPageToken"]


def _google_add(account, accounts, calendar, title, day, clock, minutes):
    if clock is None:
        body = {"summary": title, "start": {"date": day.isoformat()},
                "end": {"date": (day + timedelta(days=1)).isoformat()}}
    else:
        start = datetime.combine(day, clock).astimezone()
        body = {"summary": title, "start": {"dateTime": start.isoformat()},
                "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat()}}
    base = f"{GOOGLE_API}/calendars/{urllib.parse.quote(calendar, safe='')}/events"
    return _api("google", account, accounts, "POST", base, body)["id"]


def _google_remove(account, accounts, event):
    _api("google", account, accounts, "DELETE",
         f"{GOOGLE_API}/calendars/{urllib.parse.quote(event['calendar'], safe='')}"
         f"/events/{urllib.parse.quote(event['uid'], safe='')}")


# ---------- Outlook ----------

def _outlook_calendars(account, accounts):
    answer = _api("outlook", account, accounts, "GET", GRAPH_API + "/me/calendars?$top=100")
    return [{"id": item["id"], "name": item.get("name") or "—", "writable": bool(item.get("canEdit")),
             "shown": True, "primary": bool(item.get("isDefaultCalendar"))} for item in answer.get("value", [])]


def _graph_moment(value):
    """"2026-12-11T18:00:00.0000000" em UTC -> datetime com fuso."""
    return datetime.strptime(value["dateTime"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)


def _outlook_events(account, accounts, calendar, first, last):
    query = urllib.parse.urlencode({
        "startDateTime": datetime.combine(first, datetime.min.time()).astimezone().isoformat(),
        "endDateTime": datetime.combine(last + timedelta(days=1), datetime.min.time()).astimezone().isoformat(),
        "$select": "id,subject,start,end,isAllDay,isCancelled", "$top": 200})
    url = f"{GRAPH_API}/me/calendars/{urllib.parse.quote(calendar, safe='')}/calendarView?{query}"
    for _ in range(MAX_PAGES):
        answer = _api("outlook", account, accounts, "GET", url, headers={"Prefer": 'outlook.timezone="UTC"'})
        for item in answer.get("value", []):
            if item.get("isCancelled"):
                continue
            title = item.get("subject") or "—"
            start = _graph_moment(item["start"])
            if item.get("isAllDay"):
                # Meia-noite do fuso de quem criou, convertida para UTC: o dia é o mais próximo
                shift = timedelta(hours=12)
                yield from _span_days("outlook", calendar, item["id"], title, (start + shift).date(),
                                      (_graph_moment(item["end"]) + shift).date(), first, last)
                continue
            moment = _local(start)
            if first <= moment.date() <= last:
                yield _event("outlook", calendar, item["id"], title, moment.date(), f"{moment:%H:%M}")
        url = answer.get("@odata.nextLink", "")
        if not url.startswith(GRAPH_API + "/"):
            break


def _outlook_add(account, accounts, calendar, title, day, clock, minutes):
    def stamp(moment):
        return {"dateTime": f"{moment:%Y-%m-%dT%H:%M:%S}", "timeZone": "UTC"}

    if clock is None:
        start = datetime.combine(day, datetime.min.time())
        body = {"subject": title, "isAllDay": True, "start": stamp(start), "end": stamp(start + timedelta(days=1))}
    else:
        start = datetime.combine(day, clock).astimezone(timezone.utc)
        body = {"subject": title, "start": stamp(start), "end": stamp(start + timedelta(minutes=minutes))}
    url = f"{GRAPH_API}/me/calendars/{urllib.parse.quote(calendar, safe='')}/events"
    return _api("outlook", account, accounts, "POST", url, body)["id"]


def _outlook_remove(account, accounts, event):
    _api("outlook", account, accounts, "DELETE", f"{GRAPH_API}/me/events/{urllib.parse.quote(event['uid'], safe='')}")


# ---------- iCloud (CalDAV) ----------

NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav"}


def _icloud_host(url):
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host == "icloud.com" or host.endswith(".icloud.com"))


def _dav(account, method, url, body=None, depth=None, headers=None):
    """Pedido ao iCloud; segue redirecionamentos só dentro de icloud.com. Devolve (url final, bytes)."""
    token = base64.b64encode(f"{account['username']}:{account['password']}".encode()).decode()
    headers = {"Authorization": "Basic " + token, "Content-Type": "application/xml; charset=utf-8",
               **(headers or {})}
    if depth is not None:
        headers["Depth"] = str(depth)
    for _ in range(4):
        if not _icloud_host(url):
            raise CalendarError("the server pointed outside iCloud")
        status, response, data = _request(method, url, headers, body.encode() if body else None)
        if status in (301, 302, 307, 308) and response.get("Location"):
            url = urllib.parse.urljoin(url, response["Location"])
            continue
        _check(status, data)
        return url, data
    raise CalendarError("too many redirects")


def _xml(data):
    try:
        return ElementTree.fromstring(data)
    except ElementTree.ParseError:
        raise CalendarError("the server sent something unexpected") from None


def _propfind(account, url, props, depth):
    body = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
            f"<d:prop>{props}</d:prop></d:propfind>")
    url, data = _dav(account, "PROPFIND", url, body, depth)
    return url, _xml(data)


def _href(account, url, prop):
    """O endereço que a propriedade `prop` aponta."""
    url, tree = _propfind(account, url, f"<{prop}/>", 0)
    found = tree.find(f".//{prop}/d:href", NS)
    if found is None or not found.text:
        raise CalendarError("iCloud did not say where the calendars are")
    return urllib.parse.urljoin(url, found.text)


def _icloud_calendars(account, accounts=None):
    principal = _href(account, ICLOUD_URL, "d:current-user-principal")
    home = _href(account, principal, "c:calendar-home-set")
    home, tree = _propfind(account, home, "<d:displayname/><d:resourcetype/><d:current-user-privilege-set/>"
                                          "<c:supported-calendar-component-set/>", 1)
    found = []
    for response in tree.findall("d:response", NS):
        if response.find(".//d:resourcetype/c:calendar", NS) is None:
            continue
        components = [c.get("name") for c in response.findall(".//c:comp", NS)]
        if components and "VEVENT" not in components:      # listas de lembretes
            continue
        privileges = {child.tag.split("}")[-1] for node in response.findall(".//d:privilege", NS) for child in node}
        name = response.findtext(".//d:displayname", "", NS) or "—"
        found.append({"id": urllib.parse.urljoin(home, response.findtext("d:href", "", NS)), "name": name,
                      "writable": not privileges or bool(privileges & {"write", "write-content", "bind", "all"}),
                      "shown": True, "primary": False})
    return found


def _icloud_events(account, accounts, calendar, first, last):
    # Um dia de folga de cada lado: o filtro é em UTC
    def edge(day):
        return f"{day:%Y%m%d}T000000Z"

    body = ('<?xml version="1.0"?><c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
            '<d:prop><c:calendar-data/></d:prop><c:filter><c:comp-filter name="VCALENDAR">'
            f'<c:comp-filter name="VEVENT"><c:time-range start="{edge(first - timedelta(days=1))}" '
            f'end="{edge(last + timedelta(days=2))}"/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
    url, data = _dav(account, "REPORT", calendar, body, 1)
    for response in _xml(data).findall("d:response", NS):
        href = urllib.parse.urljoin(url, response.findtext("d:href", "", NS))
        text = response.findtext(".//c:calendar-data", "", NS)
        for item in agenda.parse(text, first, (last - first).days + 1):
            # Apagar remove o arquivo inteiro, ou seja, a série toda
            yield _event("icloud", calendar, href, item["title"] or "—", item["date"], item["time"], item["repeats"])


def _icloud_add(account, accounts, calendar, title, day, clock, minutes):
    uid = str(uuid.uuid4())
    url = calendar.rstrip("/") + f"/{uid}.ics"
    body = agenda.HEADER + agenda.block(title, day, clock, minutes, uid, utc=True) + agenda.FOOTER
    _dav(account, "PUT", url, body, headers={"Content-Type": "text/calendar; charset=utf-8", "If-None-Match": "*"})
    return url


def _icloud_remove(account, accounts, event):
    _dav(account, "DELETE", event["uid"])


def connect_icloud(username, password):
    username, password = str(username or "").strip(), str(password or "").strip()
    if not username or not password:
        raise CalendarError("the Apple ID and the app-specific password are required", "auth")
    account = {"username": username, "password": password}
    refresh_calendars("icloud", account)
    return account


# ---------- o mesmo para os três ----------

_BACKENDS = {
    "google": (_google_calendars, _google_events, _google_add, _google_remove),
    "outlook": (_outlook_calendars, _outlook_events, _outlook_add, _outlook_remove),
    "icloud": (_icloud_calendars, _icloud_events, _icloud_add, _icloud_remove),
}


def refresh_calendars(provider, account, accounts=None):
    """Atualiza account["calendars"], mantendo a escolha de onde gravar."""
    calendars = _BACKENDS[provider][0](account, accounts)
    account["calendars"] = calendars
    writable = [c for c in calendars if c["writable"]]
    if account.get("write_calendar") not in {c["id"] for c in writable}:
        best = next((c for c in writable if c["primary"]), writable[0] if writable else None)
        account["write_calendar"] = best["id"] if best else ""
    return calendars


def _problem(error):
    if isinstance(error, CalendarError):
        return str(error)
    return f"unexpected answer ({type(error).__name__})"


def events(accounts, first, days=1, deadline=DEADLINE):
    """(compromissos de todas as contas, [erros]). As agendas são lidas em paralelo e uma
    com problema (ou lenta) não esconde as outras."""
    last = first + timedelta(days=max(1, days) - 1)
    found, problems, jobs = [], [], []
    for provider, account in accounts.all().items():
        try:
            if provider in OAUTH:      # renova uma vez só, antes das leituras em paralelo
                _access_token(provider, account, accounts)
        except (CalendarError, KeyError, ValueError, TypeError) as error:
            problems.append(f"{NAMES[provider]}: {_problem(error)}")
            continue
        jobs += [(provider, account, c) for c in account.get("calendars", []) if c.get("shown", True)]

    results = [None] * len(jobs)

    def read(number, provider, account, calendar):
        try:
            results[number] = list(_BACKENDS[provider][1](account, accounts, calendar["id"], first, last))
        except Exception as error:
            results[number] = error

    threads = [threading.Thread(target=read, args=(number, *job), daemon=True) for number, job in enumerate(jobs)]
    for thread in threads:
        thread.start()
    limit = time.monotonic() + deadline
    for thread in threads:
        thread.join(max(0.0, limit - time.monotonic()))

    gone = {}
    for (provider, account, calendar), result in zip(jobs, results):
        if isinstance(result, list):
            found.extend(result)
        elif isinstance(result, CalendarError) and result.code == "gone":
            gone[provider] = account      # a agenda foi apagada ou deixada: atualiza a lista
        else:
            reason = "took too long" if result is None else _problem(result)
            problems.append(f"{NAMES[provider]} ({calendar['name']}): {reason}")
    for provider, account in gone.items():
        try:
            refresh_calendars(provider, account, accounts)
            if accounts.get(provider):
                accounts.put(provider, account)
        except Exception as error:
            problems.append(f"{NAMES[provider]}: {_problem(error)}")
    return found, problems


def add(accounts, provider, title, day, clock=None, minutes=60):
    account = accounts.get(provider)
    if not account:
        raise CalendarError(f"{NAMES.get(provider, provider)} is not connected", "auth")
    if not account.get("write_calendar"):
        raise CalendarError(f"{NAMES[provider]} has no calendar that accepts new events")
    try:
        return _BACKENDS[provider][2](account, accounts, account["write_calendar"], title, day, clock,
                                      max(1, int(minutes)))
    except KeyError:
        raise CalendarError("the server sent something unexpected") from None


def remove(accounts, event):
    provider = event["account"]
    account = accounts.get(provider)
    if not account:
        raise CalendarError(f"{NAMES.get(provider, provider)} is not connected", "auth")
    _BACKENDS[provider][3](account, accounts, event)
