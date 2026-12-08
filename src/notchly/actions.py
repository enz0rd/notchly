"""
Ações no computador, expostas ao Ollama como ferramentas.

Os resultados voltam para o modelo (em inglês, ele traduz ao responder).
Comandos de terminal e fechar apps pedem confirmação por voz.
"""

import configparser
import io
import csv
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import history, mac, organizer, system, web, windows
from .catalog import GENERIC_APPS
from .config import clean_env

HOME = Path.home()

# Preenchidos pelo motor na inicialização
confirm = None          # função(pergunta) -> bool
confirm_card = None     # função(pergunta, card) -> bool: pergunta por voz e no painel (botão aprovar)
panel = None            # função(title, blocks, id=None, **extra) -> id: painel abaixo do notch
panel_labels = {}       # textos do painel no idioma do usuário (catalog.PANEL_STRINGS)
panel_language = "English"   # idioma em que a IA escreve o conteúdo do painel
auto_mode = False       # modo automático: comandos seguros e escritas na home sem confirmar
ask_directory = None    # função(pergunta) -> diretório dito pelo usuário
desktop = None          # vdesk.VirtualDesktop: a área de trabalho própria da IA
strings = {}            # textos do idioma escolhido
allow_commands = True
allow_computer = True
TMP = Path(tempfile.gettempdir())
history_file = None     # registro das ações (organizer.setup)
untrusted_seen = False  # o pedido atual leu páginas, arquivos ou telas
user_text = ""          # o que o usuário disse no pedido atual
# Ferramentas que trazem texto de fora para dentro da conversa
UNTRUSTED_SOURCES = {"web_search", "read_page", "read_file", "take_screenshot", "computer", "run_command"}


class DesktopError(RuntimeError):
    pass


def _confirm(question, **card):
    """Pede confirmação: com o painel, mostra um card com botão para aprovar na hora."""
    if confirm_card is not None:
        return bool(confirm_card(question, card))
    return confirm is not None and bool(confirm(question))


def _show(title, blocks, **extra):
    if panel is None:
        return None
    try:
        return panel(title, blocks, **extra)
    except Exception:
        return None   # o painel é só visual: falhar nele nunca atrapalha a ação


def _labels():
    from .catalog import panel_strings
    return {**panel_strings("en"), **panel_labels}


def _load_images(panel_id, title, blocks, targets, extra=None):
    """Baixa as imagens (só de endereços públicos) e atualiza o mesmo painel."""
    if not targets:
        return

    def run():
        folder = TMP / "previews"
        folder.mkdir(parents=True, exist_ok=True)
        jobs = {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            for i, target in enumerate(targets):
                # image_url: a própria imagem; image_page: página de onde tirar a og:image
                thumb = target.get("image_url") or (target.get("url") if target.get("type") == "image" else None)
                page = target.get("image_page") or ""
                if not thumb and not page:
                    continue
                jobs[pool.submit(web.preview_image, page, folder / f"{panel_id}-{i}", thumb)] = target
            for job in as_completed(jobs):
                try:
                    path = job.result()
                except Exception:
                    path = None
                if path:
                    jobs[job]["image"] = str(path)
        if any(target.get("image") for target in targets):
            _show(title, blocks, id=panel_id, update=True, **(extra or {}))
    threading.Thread(target=run, daemon=True).start()


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def native():
    """As ações do sistema fora do Linux (mesmos nomes de funções nos dois)."""
    return windows if system.WINDOWS else mac


def launch(argv):
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=clean_env(), **windows.hidden())


def open_in_system(target):
    """Abre um site ou uma pasta no programa padrão do usuário."""
    target = str(target)
    if system.LINUX:
        launch(["xdg-open", target])
    elif not (target.startswith(("http://", "https://")) or os.path.isdir(target)):
        # No Windows e no macOS, "abrir" um arquivo pode executá-lo
        raise ValueError("only web pages and folders can be opened")
    elif system.WINDOWS:
        os.startfile(target)
    else:
        launch(["open", target])


def run(argv, timeout=10):
    result = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout,
                            env=clean_env())
    return result.returncode, (result.stdout + result.stderr).strip()


def have(program):
    return shutil.which(program) is not None


# ==========================================
# APLICATIVOS
# ==========================================

def app_dirs():
    data_home = os.environ.get("XDG_DATA_HOME") or str(HOME / ".local/share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [data_home, str(HOME / ".local/share/flatpak/exports/share"),
            "/var/lib/flatpak/exports/share", *data_dirs.split(":")]
    seen, result = set(), []
    for d in dirs:
        path = Path(d) / "applications"
        if path.is_dir() and path not in seen:
            seen.add(path)
            result.append(path)
    return result


_apps = None


def list_apps():
    global _apps
    if _apps is not None:
        return _apps
    if not system.LINUX:
        found = native().list_apps(normalize)
        if found:       # uma consulta que falhou é tentada de novo na próxima vez
            _apps = found
        return found
    apps = {}
    for directory in app_dirs():
        for path in directory.rglob("*.desktop"):
            app_id = path.stem
            if app_id in apps:
                continue
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(path, encoding="utf-8")
                entry = parser["Desktop Entry"]
            except Exception:
                continue
            if entry.get("NoDisplay", "false").lower() == "true" or \
                    entry.get("Hidden", "false").lower() == "true" or \
                    entry.get("Type", "Application") != "Application":
                continue
            localized = [v for k, v in entry.items() if k.startswith(("name[", "genericname[", "keywords["))]
            words = [entry.get("Name", ""), entry.get("GenericName", ""),
                     entry.get("Keywords", ""), *localized, app_id.split(".")[-1]]
            apps[app_id] = {
                "id": app_id,
                "path": str(path),
                "name": entry.get("Name", app_id),
                "title": normalize(entry.get("Name", "")),
                "words": normalize(" ".join(words)),
                "categories": entry.get("Categories", "").split(";"),
            }
    _apps = apps
    return apps


def find_app(query):
    query = normalize(query)
    generic = strings.get("aliases", {}).get(query)
    apps = list_apps().values()

    if generic in GENERIC_APPS:
        wanted = set(GENERIC_APPS[generic])
        matches = [a for a in apps if wanted & set(a["categories"])]
        if generic == "browser":
            preferred = default_browser()
            matches.sort(key=lambda a: a["id"] != preferred)
        elif generic == "settings":
            panels = ("systemsettings", "kdesystemsettings", "org.gnome.Settings",
                      "gnome-control-center", "xfce-settings-manager", "cinnamon-settings")
            matches.sort(key=lambda a: not any(p.lower() in a["id"].lower() for p in panels))
        if matches:
            return matches[0]

    if not query:
        return None
    best, best_score = None, 0
    terms = query.split()
    for app in apps:
        if app["title"] == query:
            score = 100
        elif app["title"].startswith(query):
            score = 80
        elif query in app["title"]:
            score = 60
        elif query in app["words"]:
            score = 40
        else:
            score = 20 * sum(t in app["words"].split() for t in terms) / len(terms)
        if score > best_score:
            best, best_score = app, score
    return best if best_score >= 20 else None


def default_browser():
    if system.MAC:
        return mac.default_browser()
    if system.WINDOWS:
        return windows.default_browser(list_apps())
    if not have("xdg-settings"):
        return ""
    _, out = run(["xdg-settings", "get", "default-web-browser"])
    return out.strip().removesuffix(".desktop")


def open_app(name):
    app = find_app(name)
    if app is None:
        return (f"No installed application matching '{name}' was found. "
                f"If '{name}' is a website, call open_url with its address instead.")
    if not system.LINUX:
        opened, error = native().open_application(app["path"])
        return f"Opened {app['name']}." if opened else f"Could not open {app['name']}: {error}"
    if have("gio"):
        launch(["gio", "launch", app["path"]])
    elif have("gtk-launch"):
        launch(["gtk-launch", app["id"]])
    elif have("kioclient"):
        launch(["kioclient", "exec", app["path"]])
    else:
        return "No launcher tool (gio, gtk-launch, kioclient) available."
    return f"Opened {app['name']}."


def close_app(name):
    app = find_app(name)
    label = app["name"] if app else name
    if (confirm or confirm_card) and not _confirm(strings["confirm_close"].format(app=label),
                                                  title=label, kind="close"):
        return "The user did not confirm; nothing was closed."
    if not system.LINUX:
        if app is None:
            return f"No installed application matching '{name}' was found; nothing was closed."
        return f"Closed {label}." if native().close_application(app) else f"{label} was not running."
    target = app["id"].split(".")[-1] if app else name
    code, _ = run(["pkill", "-i", "-f", target])
    return f"Closed {label}." if code == 0 else f"{label} was not running."


# ==========================================
# INTERNET
# ==========================================

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/140.0"


def open_url(url, browser=None):
    url = url.strip()
    if not re.match(r"^[a-z]+://", url):
        url = "https://" + url
    parsed = urlparse(url)
    # "youtube" -> "youtube.com"
    if "." not in parsed.netloc and parsed.netloc not in ("localhost",):
        url = url.replace(parsed.netloc, parsed.netloc + ".com", 1)
    host = urlparse(url).netloc

    if browser:
        app = find_app(browser)
        if app is None:
            return f"No installed browser matching '{browser}' was found; the site was not opened."
        if not system.LINUX:
            if "WebBrowser" not in app["categories"] or urlparse(url).scheme not in ("http", "https"):
                return f"{app['name']} is not a known browser; the site was not opened."
            extra = {"name": app["name"]} if system.WINDOWS else {}
            opened, error = native().open_application(app["path"], url, **extra)
            if not opened:
                return f"Could not open {app['name']}: {error}"
        elif have("gio"):
            launch(["gio", "launch", app["path"], url])
        elif have("gtk-launch"):
            launch(["gtk-launch", app["id"], url])
        else:
            return "No launcher tool (gio or gtk-launch) available to choose the browser."
        return f"Opened {host} in {app['name']} on the user's screen.{SCREEN_NOTE}"

    open_in_system(url)
    return f"Opened {host} in the default browser on the user's screen.{SCREEN_NOTE}"


SCREEN_NOTE = (" You cannot see or read pages opened on the user's screen; to read a page yourself, use "
               "read_page with its URL.")
USER_OPENS = set()      # buscas/pastas já abertas na tela do usuário neste pedido
CALL_CACHE = {}         # chamadas idênticas no mesmo pedido não são refeitas
CACHEABLE = {"web_search", "open_folder", "open_url", "open_app", "read_file", "read_page"}


def _text(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


search_config = {}     # {"searxng_url", "brave_api_key", "language"}: preenchido pelo motor
SEARCH_RESULTS = 5
BRAVE_API = "https://api.search.brave.com/res/v1/web/search"
BRAVE_LANGUAGES = {"pt-BR": ("pt-br", "BR"), "pt-PT": ("pt-pt", "PT"), "en-US": ("en", "US"),
                   "es-ES": ("es", "ES"), "fr-FR": ("fr", "FR"), "de-DE": ("de", "DE"), "it-IT": ("it", "IT")}


class SearchBlocked(RuntimeError):
    """O buscador pediu verificação humana (não tentamos contornar)."""


def _get_json(url, headers=None):
    request = Request(url, headers={"User-Agent": "Notchly", "Accept": "application/json", **(headers or {})})
    with urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode("utf-8", errors="replace"))


def search_searxng(query, base_url, language=""):
    """SearXNG (próprio ou público) com format=json habilitado na instância."""
    base_url = base_url.strip().rstrip("/")
    if not re.match(r"^https?://", base_url):
        base_url = "https://" + base_url
    url = f"{base_url}/search?q={quote_plus(query)}&format=json"
    if language:
        url += "&language=" + quote_plus(language)
    try:
        data = _get_json(url)
    except HTTPError as error:
        if error.code in (403, 429):
            raise RuntimeError(f"SearXNG refused the search (HTTP {error.code}; the instance must allow "
                               "format=json)") from None
        raise
    return [(_text(r.get("title", "")), r.get("url", ""), _text(r.get("content") or ""),
             r.get("thumbnail") or r.get("img_src") or None)
            for r in data.get("results", []) if r.get("url")]


def search_brave(query, api_key, language=""):
    """API do Brave Search (chave gratuita em api-dashboard.search.brave.com)."""
    lang, country = BRAVE_LANGUAGES.get(language, ("", ""))
    url = f"{BRAVE_API}?q={quote_plus(query)}&count={SEARCH_RESULTS}"
    if lang:
        url += f"&search_lang={lang}&country={country}"
    data = _get_json(url, {"X-Subscription-Token": api_key.strip()})
    return [(_text(r.get("title", "")), r.get("url", ""), _text(r.get("description") or ""),
             (r.get("thumbnail") or {}).get("src") or None)
            for r in (data.get("web") or {}).get("results", []) if r.get("url")]


def search_duckduckgo(query, language=""):
    request = Request("https://html.duckduckgo.com/html/?q=" + quote_plus(query),
                      headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=12) as response:
        page = response.read().decode("utf-8", errors="replace")
    if "anomaly" in page and "result__a" not in page:
        raise SearchBlocked()
    titles = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S)
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', page, re.S)
    results = []
    for i, (href, title) in enumerate(titles):
        link = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        if "duckduckgo.com/y.js" in link or "ad_domain=" in link:
            continue   # anúncio
        results.append((_text(title), link, _text(snippets[i]) if i < len(snippets) else ""))
    return results


def search_backends():
    """[(nome, função)] na ordem: SearXNG e Brave (se configurados), DuckDuckGo de reserva."""
    language = search_config.get("language", "")
    backends = []
    if (search_config.get("searxng_url") or "").strip():
        backends.append(("SearXNG", lambda q: search_searxng(q, search_config["searxng_url"], language)))
    if (search_config.get("brave_api_key") or "").strip():
        backends.append(("Brave", lambda q: search_brave(q, search_config["brave_api_key"], language)))
    backends.append(("DuckDuckGo", lambda q: search_duckduckgo(q, language)))
    return backends


def web_search(query, open_browser=False, browser=None):
    opened = ""
    if open_browser and "search" in USER_OPENS:
        # Modelos pequenos pedem open_browser em toda busca e enchem o navegador de abas
        opened = "(The search was already shown to the user in this request; results only.)"
    elif open_browser:
        USER_OPENS.add("search")
        search_url = "https://duckduckgo.com/?q=" + quote_plus(query)
        if browser:
            opened = open_url(search_url, browser)
        else:
            open_in_system(search_url)
            opened = "Opened the search in the default browser on the user's screen."
    prefix = f"{opened} " if opened else ""

    errors, blocked, found = [], False, None
    for name, backend in search_backends():
        try:
            found = backend(query)
            break
        except SearchBlocked:
            blocked = True
        except Exception as error:
            errors.append(f"{name}: {error}")
    if found is None:
        if blocked:
            hint = (" Search with the browser on your own desktop instead "
                    f"(computer action=open_url, url=https://duckduckgo.com/?q={quote_plus(query)}); "
                    "if that page also asks for human verification, stop and tell the user."
                    if desktop is not None and allow_computer else "")
            return prefix + "The search engine is asking for human verification right now, so no results." + hint
        return prefix + "Search failed: " + "; ".join(errors)

    found = [tuple(item) + (None,) * (4 - len(item)) for item in found[:SEARCH_RESULTS]]
    results = [f"{i + 1}. {title} — {link}\n   {snippet}"
               for i, (title, link, snippet, _image) in enumerate(found)]
    if not results:
        return prefix + "The search returned no results."
    _show_search(query, found)
    return (prefix + "Results:\n" + "\n".join(results)
            + "\nTo get details from a result (prices, specs, text), call read_page with its URL.")


def _show_search(query, found):
    """Cards dos resultados no painel; as fotos chegam depois, em segundo plano."""
    from .panel_blocks import search_blocks

    cards = []
    for title, link, snippet, image in found:
        card = {"title": title, "url": link, "snippet": snippet, "host": urlparse(link).hostname or "",
                "image_page": link}
        if image:
            card["image_url"] = image
        cards.append(card)
    blocks = search_blocks(cards)
    panel_id = _show(query, blocks)
    if panel_id is not None:
        _load_images(panel_id, query, blocks, cards)


def read_page(url, query=None):
    """Texto de uma página pública por HTTP (sem abrir nada na tela)."""
    language = search_config.get("language", "pt")
    try:
        return web.fetch_page(url, query, language)
    except web.PageError as error:
        hint = (" Open it in the browser on your own desktop (computer action=open_url) and then use "
                "computer action=read to get its text."
                if desktop is not None and allow_computer else "")
        if "human verification" in str(error):
            hint = " Do not try to get around it; use another result" + \
                   (" or open it on your own desktop; if it asks there too, tell the user." if hint else ".")
        return f"Could not read the page: {error}.{hint}"


# ==========================================
# SISTEMA
# ==========================================

XDG_FOLDERS = {
    "download": "DOWNLOAD", "downloads": "DOWNLOAD", "baixados": "DOWNLOAD", "descargas": "DOWNLOAD",
    "documents": "DOCUMENTS", "documentos": "DOCUMENTS", "dokumente": "DOCUMENTS",
    "pictures": "PICTURES", "imagens": "PICTURES", "fotos": "PICTURES", "imagenes": "PICTURES",
    "music": "MUSIC", "musicas": "MUSIC", "musica": "MUSIC",
    "videos": "VIDEOS", "video": "VIDEOS",
    "desktop": "DESKTOP", "area de trabalho": "DESKTOP", "escritorio": "DESKTOP",
}


def xdg_user_dir(kind):
    if system.WINDOWS:
        found = windows.known_folder(kind)
        if found and found.is_dir():
            return found
    if not system.LINUX:
        # Nomes em disco no Windows e no macOS são em inglês, seja qual for o idioma
        names = {"DOWNLOAD": "Downloads", "DOCUMENTS": "Documents", "PICTURES": "Pictures",
                 "MUSIC": "Music", "VIDEOS": "Movies" if system.MAC else "Videos", "DESKTOP": "Desktop"}
        folder = HOME / names.get(kind, "")
        return folder if folder.is_dir() else HOME
    if have("xdg-user-dir"):
        _, out = run(["xdg-user-dir", kind])
        if out:
            return Path(out)
    return HOME


def open_folder(path):
    key = normalize(path)
    if key in XDG_FOLDERS:
        target = xdg_user_dir(XDG_FOLDERS[key])
    elif key in ("home", "pasta pessoal", "inicio", "casa"):
        target = HOME
    else:
        target = Path(os.path.expanduser(path))
        if not target.is_absolute():
            target = HOME / target
    if not target.exists():
        return f"The folder {target} does not exist."
    if str(target) in USER_OPENS:
        return f"The folder {target} is already open on the user's screen."
    USER_OPENS.add(str(target))
    open_in_system(target)
    return (f"Opened folder {target} on the user's screen. To see or change files there yourself, "
            "use read_file and write_file.")


# ==========================================
# ARQUIVOS (planilhas CSV, textos)
# ==========================================

READ_LIMIT = 20_000          # caracteres devolvidos ao modelo
READ_MAX_BYTES = 2_000_000
WRITE_MAX_CHARS = 200_000
WRITABLE = {".csv", ".tsv", ".txt", ".md", ".json"}
SEARCH_DIRS = ("DOWNLOAD", "DOCUMENTS", "DESKTOP")


def _user_path(path, must_exist=False):
    """Resolve um caminho falado ("downloads/x.csv", "~/Documentos/y.txt") dentro da pasta pessoal.

    Pastas ocultas (.ssh, chaveiros, perfis de navegador...) ficam fora de alcance.
    """
    raw = str(path or "").strip()
    if raw == "~" or raw.startswith("~/"):
        raw = str(HOME) + raw[1:]
    if not raw:
        return None, "A file path is required."
    target = Path(raw)
    parts = [part for part in target.parts if part != "/"]
    if parts and normalize(parts[0]) in XDG_FOLDERS and not target.exists():
        target = xdg_user_dir(XDG_FOLDERS[normalize(parts[0])]).joinpath(*parts[1:])
    elif not target.is_absolute():
        target = HOME / target
    if must_exist and not target.exists() and len(parts) == 1:
        # Só o nome: procura nas pastas mais comuns
        for kind in SEARCH_DIRS:
            candidate = xdg_user_dir(kind) / parts[0]
            if candidate.exists():
                target = candidate
                break
    home = HOME.resolve()
    resolved = target.resolve()
    if resolved != home and home not in resolved.parents:
        return None, f"{target} is outside the user's home folder; files there are off limits."
    if system.private_parts(resolved.relative_to(home).parts):
        return None, f"{target} is in a hidden folder; files there are off limits."
    if must_exist and not resolved.is_file():
        return None, f"The file {target} does not exist."
    return resolved, None


def read_file(path):
    target, error = _user_path(path, must_exist=True)
    if error:
        return error
    if target.stat().st_size > READ_MAX_BYTES:
        return f"{target} is too large to read ({target.stat().st_size // 1024} KB)."
    data = target.read_bytes()
    if b"\0" in data[:8192]:
        return f"{target} is not a text file (spreadsheets must be CSV to be read)."
    text = data.decode("utf-8", errors="replace")
    note = ""
    if len(text) > READ_LIMIT:
        text, note = text[:READ_LIMIT], f"\n[Only the first {READ_LIMIT} characters are shown.]"
    return f"Contents of {target}:\n{text}{note}"


def write_file(path, content):
    target, error = _user_path(path)
    if error:
        return error
    if not isinstance(content, str) or len(content) > WRITE_MAX_CHARS:
        return "The content must be text of at most 200000 characters."
    if target.suffix.lower() not in WRITABLE:
        return f"Only text files can be written ({', '.join(sorted(WRITABLE))})."
    if target.is_symlink() or (target.exists() and not target.is_file()):
        return f"Refusing to write to {target}: it is not a regular file."
    if not auto_mode and not _confirm(strings["confirm_edit"].format(files=target.name, path=target.parent),
                                      kind="file", command=str(target), detail=_preview(content)):
        return "The user did not confirm; the file was not written."
    existed = target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    for key in [k for k in CALL_CACHE if k.startswith("read_file")]:
        del CALL_CACHE[key]
    return (f"{'Updated' if existed else 'Created'} {target} ({len(content.splitlines())} lines)."
            + _csv_warning(target, content))


def _csv_warning(target, content):
    """Avisa quando as linhas da planilha têm números diferentes de colunas (vírgula sem aspas)."""
    if target.suffix.lower() not in (".csv", ".tsv"):
        return ""
    delimiter = "\t" if target.suffix.lower() == ".tsv" else ","
    try:
        rows = [row for row in csv.reader(io.StringIO(content), delimiter=delimiter) if row]
    except csv.Error as error:
        return f" Warning: the spreadsheet is malformed ({error}); fix it and write it again."
    if rows and len({len(row) for row in rows}) > 1:
        header = len(rows[0])
        bad = [i + 1 for i, row in enumerate(rows) if len(row) != header][:5]
        return (f" Warning: lines {bad} do not have {header} columns like the header. Values containing "
                "commas (like R$ 4.399,90) must be wrapped in double quotes. Fix it and write the file again.")
    return ""


def _validate_code_files(files):
    if not isinstance(files, list) or not 1 <= len(files) <= 40:
        return None, "A code change must contain between 1 and 40 files."

    validated = []
    seen = set()
    total_size = 0
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or \
                not isinstance(item.get("content"), str):
            return None, "Each file must have a relative path and text content."
        relative = item["path"]
        path = Path(relative)
        if not relative or not path.parts or path.is_absolute() or ".." in path.parts or \
            "\\" in relative or "\0" in relative:
            return None, f"Unsafe project file path: {relative!r}."
        if path.parts[0] == ".git":
            return None, "Project files cannot write inside .git."
        normalized = path.as_posix()
        if normalized in seen:
            return None, f"Duplicate project file: {normalized}."
        if any(normalized.startswith(existing + "/") or existing.startswith(normalized + "/")
               for existing in seen):
            return None, f"Conflicting project file paths: {normalized}."
        seen.add(normalized)
        total_size += len(item["content"].encode("utf-8"))
        if total_size > 2_000_000:
            return None, "Project files exceed the 2 MB limit."
        validated.append((path, item["content"]))
    return validated, None


def _auto_project_ok(project_dir, validated):
    """Modo automático só grava projetos dentro da home, sem pastas/arquivos ocultos
    (.bashrc, .config/autostart, .git/hooks…). Fora disso, continua pedindo confirmação."""
    home = HOME.resolve()
    try:
        relative = Path(project_dir).resolve().relative_to(home)
    except (OSError, ValueError):
        return False
    if system.private_parts(relative.parts):
        return False
    return all(not part.startswith(".") for path, _ in validated for part in path.parts)


def _requested_directory(directory):
    if not directory:
        if ask_directory is None:
            return None, "A project location is required."
        directory = ask_directory(strings["project_location"])
    if not directory:
        return None, "No project location was provided."

    key = normalize(directory)
    if key in XDG_FOLDERS:
        parent = xdg_user_dir(XDG_FOLDERS[key])
    elif key in ("home", "pasta pessoal", "inicio", "casa"):
        parent = HOME
    else:
        parent = Path(os.path.expanduser(directory))
        if not parent.is_absolute():
            parent = HOME / parent
    parent = parent.resolve()
    if not parent.is_dir():
        return None, f"Project location is not an existing folder: {parent}."
    return parent, None


def _open_code_editor(project_dir):
    if system.WINDOWS:
        editor = windows.code_editor()
        if editor:
            launch([editor, str(project_dir)])
        return bool(editor)
    for command in ("code", "codium", "code-oss", "zed", "subl", "geany"):
        editor = shutil.which(command)
        if editor:
            try:
                launch([editor, str(project_dir)])
                return True
            except OSError:
                continue
    if system.MAC:      # apps instalados não põem o comando no PATH
        for bundle in mac.EDITORS:
            app = list_apps().get(bundle)
            if app and mac.open_application(app["path"], str(project_dir))[0]:
                return True
    return False


def create_project(name, files, parent_directory=None, open_in_editor=False):
    name = str(name).strip()
    if not name or name in (".", "..", ".git") or "/" in name or "\\" in name or "\0" in name:
        return "Invalid project name. Use a single folder name."
    validated, error = _validate_code_files(files)
    if error:
        return error
    parent, error = _requested_directory(parent_directory)
    if error:
        return f"Project creation cancelled: {error}"

    project_dir = parent / name
    if project_dir.exists():
        return f"Project folder already exists; nothing was changed: {project_dir}."
    if not (auto_mode and _auto_project_ok(project_dir, validated)) and not _confirm(
            strings["confirm_project"].format(name=name, path=project_dir),
                                      kind="file", command=str(project_dir),
                                      detail=", ".join(p.as_posix() for p, _ in validated)):
        return "The user did not confirm; no project files were created."

    try:
        project_dir.mkdir()
        if open_in_editor:
            editor_opened = _open_code_editor(project_dir)
        else:
            editor_opened = False

        for relative, content in validated:
            target = project_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8", newline="") as output:
                output.write(content)
        editor_note = ""
        if open_in_editor and not editor_opened:
            editor_note = " No supported code editor was found, so it was not opened."
        names = ", ".join(path.as_posix() for path, _ in validated)
        return f"Created project at {project_dir}. Files: {names}.{editor_note}"
    except OSError as error:
        return f"Project creation stopped: {error}. Files may have been partially created in {project_dir}."


def edit_project_files(directory, files, open_in_editor=False):
    validated, error = _validate_code_files(files)
    if error:
        return error
    project_dir, error = _requested_directory(directory)
    if error:
        return f"Project edit cancelled: {error}"

    for relative, _ in validated:
        target = project_dir / relative
        current = project_dir
        for part in relative.parts:
            current = current / part
            if current.is_symlink():
                return f"Refusing to edit a path containing a symbolic link: {relative}."
        if target.exists() and not target.is_file():
            return f"Refusing to overwrite a non-file path: {relative}."
    names = [path.as_posix() for path, _ in validated]
    changed = ", ".join(names[:8])
    if len(names) > 8:
        changed += f", and {len(names) - 8} more"
    if not (auto_mode and _auto_project_ok(project_dir, validated)) and not _confirm(
            strings["confirm_edit"].format(path=project_dir, files=changed),
                                      kind="file", command=str(project_dir), detail=changed):
        return "The user did not confirm; no project files were changed."

    editor_opened = _open_code_editor(project_dir) if open_in_editor else False
    try:
        for relative, content in validated:
            target = project_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        note = ""
        if open_in_editor and not editor_opened:
            note = " No supported code editor was found, so it was not opened."
        return f"Updated project files in {project_dir}: {', '.join(names)}.{note}"
    except OSError as error:
        return f"Project edit stopped: {error}. Some files may already have been updated in {project_dir}."


def set_volume(percent=None, change=None, mute=None):
    if not system.LINUX:
        return native().set_volume(percent, change, mute)
    if have("wpctl"):
        sink = "@DEFAULT_AUDIO_SINK@"
        if mute is not None:
            run(["wpctl", "set-mute", sink, "1" if mute else "0"])
        elif percent is not None:
            run(["wpctl", "set-volume", sink, f"{max(0, min(int(percent), 150))}%"])
        elif change is not None:
            d = int(change)
            run(["wpctl", "set-volume", "-l", "1.5", sink, f"{abs(d)}%{'+' if d >= 0 else '-'}"])
        _, out = run(["wpctl", "get-volume", sink])
        return f"Done. {out}"
    if have("pactl"):
        sink = "@DEFAULT_SINK@"
        if mute is not None:
            run(["pactl", "set-sink-mute", sink, "1" if mute else "0"])
        elif percent is not None:
            run(["pactl", "set-sink-volume", sink, f"{int(percent)}%"])
        elif change is not None:
            run(["pactl", "set-sink-volume", sink, f"{int(change):+d}%"])
        return "Done."
    return "No volume control tool (wpctl or pactl) available."


MPRIS_METHODS = {"play_pause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop"}


def media_control(action):
    method = MPRIS_METHODS.get(action)
    if not method:
        return f"Unknown media action: {action}"
    if not system.LINUX:
        return native().media_control(action)
    if have("playerctl"):
        code, out = run(["playerctl", {"play_pause": "play-pause"}.get(action, action)])
        return "Done." if code == 0 else f"Failed: {out[:200]}"
    if not have("gdbus"):
        return "No media control tool (playerctl or gdbus) available."
    _, names = run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                    "--object-path", "/org/freedesktop/DBus",
                    "--method", "org.freedesktop.DBus.ListNames"])
    players = re.findall(r"'(org\.mpris\.MediaPlayer2\.[^']+)'", names)
    if not players:
        return "No media player is running."
    # Prefere um player que esteja tocando
    chosen = players[0]
    for player in players:
        _, status = run(["gdbus", "call", "--session", "--dest", player,
                         "--object-path", "/org/mpris/MediaPlayer2",
                         "--method", "org.freedesktop.DBus.Properties.Get",
                         "org.mpris.MediaPlayer2.Player", "PlaybackStatus"])
        if "Playing" in status:
            chosen = player
            break
    code, out = run(["gdbus", "call", "--session", "--dest", chosen,
                     "--object-path", "/org/mpris/MediaPlayer2",
                     "--method", f"org.mpris.MediaPlayer2.Player.{method}"])
    return "Done." if code == 0 else f"Failed: {out[:200]}"


def take_screenshot():
    folder = xdg_user_dir("PICTURES") / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot-{datetime.now():%Y%m%d-%H%M%S}.png"
    attached = {"message": "Screenshot captured and attached for visual inspection.", "image_path": str(path)}
    if not system.LINUX:
        return native().screenshot(path) or attached
    if have("spectacle"):
        cmd = ["spectacle", "-b", "-n", "-f", "-o", str(path)]
    elif have("gnome-screenshot"):
        cmd = ["gnome-screenshot", "-f", str(path)]
    elif have("grim"):
        cmd = ["grim", str(path)]
    else:
        return "No screenshot tool (spectacle, gnome-screenshot, grim) available."
    code, out = run(cmd, timeout=20)
    if code != 0:
        return f"Failed: {out[:200]}"
    return attached


def system_status():
    """Uso do sistema agora (e o mesmo em gráficos no painel)."""
    from . import sysinfo

    from .panel_blocks import system_blocks

    info = sysinfo.snapshot()
    labels = _labels()
    _show(labels["system_title"], system_blocks(info, labels))
    return sysinfo.describe(info) + ("\nThe same numbers are shown on screen as charts." if panel else "")


def show_text(title, text):
    """Mostra um texto escrito pela IA no painel, com botão de copiar."""
    text = str(text or "").strip()
    if not text:
        return "Nothing to show: text is empty."
    from .panel_blocks import text_blocks

    if _show(str(title or "").strip(), text_blocks(text, _labels())) is None:
        return "The screen panel is not available; read the text to the user instead."
    return ("The text is on the user's screen with a copy button. Do not read it all aloud: say in one short "
            "sentence that it is on screen and ready to copy.")


def show_panel(title, blocks, size=None):
    """Painel montado pela IA com blocos (ver panel_blocks.BLOCK_HELP)."""
    from .panel_blocks import MODEL_TYPES, sanitize

    if isinstance(blocks, str):
        try:
            blocks = json.loads(blocks)
        except ValueError:
            return "blocks must be a JSON array of block objects."
    clean, images = sanitize(blocks)
    if not clean:
        return ("Nothing was shown: no valid blocks. Each block needs a type from: "
                + ", ".join(sorted(MODEL_TYPES)) + ".")
    extra = {"size": "wide"} if size == "wide" else {}
    title = str(title or "").strip()[:120]
    panel_id = _show(title, clean, **extra)
    if panel_id is None:
        return "The screen panel is not available; tell the user the information by voice instead."
    _load_images(panel_id, title, clean, images, extra)
    dropped = len(blocks) - len(clean) if isinstance(blocks, list) else 0
    note = f" ({dropped} invalid blocks were skipped.)" if dropped > 0 else ""
    return ("Shown on the user's screen." + note + " Do not read the panel aloud; just mention it briefly "
            "and add anything useful that is not on it.")


def lock_screen():
    if not system.LINUX:
        return native().lock_screen()
    code, out = run(["loginctl", "lock-session"])
    return "Screen locked." if code == 0 else f"Failed: {out[:200]}"


def _preview(text, limit=400):
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "…"


def run_command(command, reason=""):
    if not allow_commands:
        return "Running terminal commands is disabled in the settings."
    from .command_policy import classify

    kind, why = classify(command, HOME)
    automatic = auto_mode and kind in ("read", "write")
    if not automatic and not _confirm(strings["confirm_run"].format(command=command), kind="command",
                                      command=command, detail=reason, danger=kind == "ask" and bool(why),
                                      auto_hint=not auto_mode and kind in ("read", "write")):
        return "The user did not confirm; the command was not run."
    try:
        # Na pasta pessoal: é onde o modo automático confere os caminhos relativos
        if system.WINDOWS:
            argv = [windows.POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", windows.UTF8 + command]
        else:
            argv = ["bash", "-lc", command]
        result = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                                timeout=60, env=clean_env(), cwd=str(HOME), **windows.hidden())
    except subprocess.TimeoutExpired:
        return "The command took longer than 60 seconds and was stopped."
    output = (result.stdout + result.stderr).strip()
    return f"Exit code {result.returncode}. Output:\n{output[-1500:] or '(empty)'}"


# ==========================================
# ÁREA DE TRABALHO DA IA (sessão virtual própria, ver vdesk.py)
# ==========================================

# Estado da tela que o modelo está vendo
SCREEN = {"width": 0, "height": 0, "x": None, "y": None}
CURSOR_LEAD = 0.3       # o cursor da IA aparece no alvo um instante antes do clique
SETTLE = 0.9            # tempo para a tela reagir antes da nova captura
SCROLL_STEPS = 5
REPEAT_LIMIT = 3        # mesma ação seguida sem mudar a tela: o modelo travou
RECENT = []             # [(ação, imagem depois dela)]
DANGEROUS_KEYS = {"alt+f4", "ctrl+q", "ctrl+w", "ctrl+shift+w", "ctrl+shift+q", "shift+delete", "shift+del",
                  "cmd+q", "cmd+w", "cmd+shift+w", "meta+q", "meta+w", "command+q", "command+w"}


def _point(x, y):
    """Coordenadas do modelo (0 a 1000 na captura) -> pixels da área virtual."""
    if x is None or y is None:
        raise DesktopError("x and y are required for this action")
    fx = min(max(float(x), 0.0), 1000.0) / 1000
    fy = min(max(float(y), 0.0), 1000.0) / 1000
    return round(fx * (SCREEN["width"] - 1)), round(fy * (SCREEN["height"] - 1))


def _capture():
    path = TMP / "computer-screen.png"
    width, height = desktop.screenshot(path)
    SCREEN.update(width=width, height=height, hash=hashlib.sha1(path.read_bytes()).hexdigest())
    return path


def reset_task():
    """Começo de um novo pedido: esquece o histórico de ações repetidas."""
    global untrusted_seen
    untrusted_seen = False
    LAST_VIRTUAL_URL.clear()
    RECENT.clear()
    USER_OPENS.clear()
    CALL_CACHE.clear()
    SCREEN.update(x=None, y=None)


def _normalize_keys(keys):
    return "+".join(part.strip().lower() for part in str(keys).replace(" ", "").split("+") if part)


def _launch_virtual(name=None, url=None):
    """Abre um app (ou o navegador com uma URL) dentro da área da IA, com perfil próprio."""
    if getattr(desktop, "browser_only", False):
        if url is None:
            return None, ("Your desktop on this computer only has a web browser: use action=open_url. To open an "
                          "app for the user, use the open_app tool.")
        url = url.strip()
        url = url if re.match(r"^[a-z]+://", url) else "https://" + url
        desktop.open_url(url)
        return {"name": "your browser"}, f"Opened your browser at {url}"
    from .vdesk import desktop_exec, isolated_args

    if url is not None:
        url = url.strip()
        if not re.match(r"^[a-z]+://", url):
            url = "https://" + url
        app = find_app(name) if name else list_apps().get(default_browser())
        if app is None:
            return None, f"No browser matching '{name or 'default'}' was found."
    else:
        app = find_app(name or "")
        if app is None:
            return None, f"No installed application matching '{name}' was found."
    argv = desktop_exec(app["path"])
    if not argv:
        return None, f"Could not read how to start {app['name']}."
    argv = isolated_args(argv, normalize(app["id"]).replace(" ", "-") or "app")
    if url is not None:
        argv.append(url)
    desktop.launch(argv)
    return app, f"Opened {app['name']}" + (f" at {url}" if url else "")


def computer(action, x=None, y=None, text=None, keys=None, direction=None, amount=None,
             to_x=None, to_y=None, name=None, url=None, query=None):
    """A IA usa a área de trabalho virtual dela, com mouse, teclado e cursor próprios."""
    if not allow_computer:
        return "Using the computer is disabled in the settings."
    if desktop is None:
        return "The AI desktop is not available on this system."
    getattr(desktop, "touch", lambda: None)()   # adia o fechamento por ociosidade
    signature = json.dumps([action, x, y, text, keys, direction, to_x, to_y, name, url, query])
    previous = RECENT[-(REPEAT_LIMIT - 1):]
    if (action != "screenshot" and len(previous) == REPEAT_LIMIT - 1
            and all(sig == signature and shot == SCREEN.get("hash") for sig, shot in previous)):
        RECENT.clear()
        return ("You already did exactly this several times and the screen did not change. Do not repeat "
                "it: look at the latest screenshot and try something different, or stop and tell the user "
                "what is blocking you.")
    result = _computer(action, x, y, text, keys, direction, amount, to_x, to_y, name, url, query)
    RECENT.append((signature, SCREEN.get("hash")))
    del RECENT[:-REPEAT_LIMIT]
    return result


def _read_virtual_page(query):
    """Texto da aba do navegador da área da IA pelo DevTools: sem captura nem modelo de visão."""
    if not system.LINUX:
        from .browser_desktop import PROFILE_DIR
    else:
        from .vdesk import PROFILE_DIR
    try:
        return web.read_browser_page(PROFILE_DIR, LAST_VIRTUAL_URL.get("url"), query)
    except (web.PageError, OSError, ValueError) as error:
        return f"Could not read the page text: {error}. Use action=screenshot to look at it instead."


LAST_VIRTUAL_URL = {}


def _computer(action, x, y, text, keys, direction, amount, to_x, to_y, name, url, query=None):
    action = re.sub(r"[^a-z_]", "", str(action or "").lower())
    try:
        if action == "read":
            return _read_virtual_page(query or text)
        if action == "open_url" and not (url or "").strip():
            raise DesktopError("url is required for open_url (to just start an app, use action=open_app)")
        if action in ("open_app", "open_url"):
            app, done = _launch_virtual(name=name, url=url if action == "open_url" else None)
            if app is None:
                return done
            if action == "open_url":
                LAST_VIRTUAL_URL["url"] = url.strip() if re.match(r"^[a-z]+://", url.strip()) \
                    else "https://" + url.strip()
                done += " (to get the page text and links, use action=read: faster than screenshots)"
            time.sleep(3.5)  # o app precisa abrir antes da captura
        elif action == "screenshot" or not SCREEN["width"]:
            path = _capture()
            note = "" if action == "screenshot" else \
                "Look at this screenshot first, then repeat the action with coordinates from it. "
            return {"message": note + "Screenshot of your desktop attached. Point with x and y from 0 to 1000 "
                                      "relative to this image (0,0 top-left).", "image_path": str(path)}
        elif action in ("click", "double_click", "right_click", "middle_click", "move"):
            px, py = _point(x, y)
            desktop.move(px, py)
            SCREEN.update(x=px, y=py)
            if action == "move":
                done = f"Moved the pointer to ({x}, {y})"
            else:
                time.sleep(CURSOR_LEAD)
                button = {"right_click": "right", "middle_click": "middle"}.get(action, "left")
                desktop.click(px, py, button, 2 if action == "double_click" else 1)
                done = f"{action.replace('_', ' ').capitalize()} at ({x}, {y})"
        elif action == "drag":
            px, py = _point(x, y)
            tx, ty = _point(to_x, to_y)
            desktop.drag(px, py, tx, ty)
            SCREEN.update(x=tx, y=ty)
            done = f"Dragged from ({x}, {y}) to ({to_x}, {to_y})"
        elif action == "type":
            if not text:
                raise DesktopError("text is required for type")
            desktop.type(str(text))
            done = f"Typed {len(str(text))} characters"
        elif action == "key":
            combo = _normalize_keys(keys or text or "")
            if not combo:
                raise DesktopError("keys is required for key, e.g. ctrl+l or enter")
            if combo in DANGEROUS_KEYS and not _confirm(strings["confirm_key"].format(keys=combo),
                                                        kind="key", command=combo):
                return "The user did not confirm; the key was not pressed."
            desktop.key(combo)
            done = f"Pressed {combo}"
        elif action == "scroll":
            steps = int(amount or SCROLL_STEPS)
            if x is not None and y is not None:
                px, py = _point(x, y)
            else:
                px, py = SCREEN["width"] // 2, SCREEN["height"] // 2
            dx, dy = {"up": (0, -steps), "down": (0, steps), "left": (-steps, 0),
                      "right": (steps, 0)}.get(direction or "down", (0, steps))
            desktop.scroll(px, py, dx, dy)
            SCREEN.update(x=px, y=py)
            done = f"Scrolled {direction or 'down'}"
        else:
            return f"Unknown computer action: {action}"

        time.sleep(SETTLE)
        path = _capture()
        return {"message": f"{done}. New screenshot attached; check that it worked before the next step.",
                "image_path": str(path)}
    except (RuntimeError, OSError) as error:   # DesktopError e VirtualDesktopError
        return f"Computer action failed: {error}"


# ==========================================
# DEFINIÇÕES PARA O OLLAMA
# ==========================================

def _block_help():
    from .panel_blocks import tool_help
    return tool_help()


def _tool(name, description, properties=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {},
                       "required": required or []}}}


def tools():
    result = [
        _tool("open_app", "Open an installed desktop application by name (e.g. Discord, Steam, terminal). "
                          "Never use it for websites: for any site (YouTube, Gmail, GitHub…) use open_url, "
                          "even when the user also names a browser.",
              {"name": {"type": "string", "description": "Application name as the user said it"}}, ["name"]),
        _tool("close_app", "Close a running application. Asks the user to confirm.",
              {"name": {"type": "string"}}, ["name"]),
        _tool("web_search", "Search the internet and return the top results with their exact URLs. Use for current facts and to find specific pages, channels or videos. If the user names a browser, set open_browser=true and pass its name.",
              {"query": {"type": "string"},
               "open_browser": {"type": "boolean", "description": "true if the user asked to open/show the search in the browser"},
               "browser": {"type": "string", "description": "Browser requested by the user, e.g. Brave or Firefox."}},
              ["query"]),
        _tool("read_page", "Read a public web page yourself and get its text, tables and links, without "
                           "opening anything on any screen. Use it on search result URLs to get prices, specs, "
                           "articles and other details. query focuses a long page on the parts you need.",
              {"url": {"type": "string"},
               "query": {"type": "string", "description": "Optional words to look for, e.g. RTX 4070 preço"}},
              ["url"]),
        _tool("open_url", "Open a website or web page. A site's homepage can be opened directly. "
                  "For a specific page, channel or video, search first and use the exact URL from a result.",
              {"url": {"type": "string", "description": "Site address, e.g. youtube.com or https://github.com"},
               "browser": {"type": "string",
                           "description": "Browser the user asked for (e.g. Brave, Firefox). Omit for the default browser."}},
              ["url"]),
        _tool("open_folder", "Open a folder in the file manager (downloads, documents, pictures, desktop or a path).",
              {"path": {"type": "string"}}, ["path"]),
        _tool("read_file", "Read a text file in the user's home folder, e.g. a CSV spreadsheet, notes or "
                           "a list. Use it to see a file's contents; never open an app just to look at a file.",
              {"path": {"type": "string", "description": "e.g. Downloads/precos.csv or ~/Documentos/notas.txt"}},
              ["path"]),
        _tool("write_file", "Create or overwrite a text file in the user's home folder (.csv, .tsv, .txt, "
                            ".md, .json). To change a spreadsheet, read_file it first, then write the full new "
                            "content. The user confirms by voice.",
              {"path": {"type": "string"}, "content": {"type": "string", "description": "Complete file content"}},
              ["path", "content"]),
        _tool("create_project", "Create a code project as real files. Use this instead of reciting generated code. "
                                 "Omit parent_directory when the user has not specified a folder; the assistant will ask by voice. "
                                 "Set open_in_editor=true only when asked to open it in a code editor.",
              {"name": {"type": "string"},
               "files": {"type": "array", "items": {"type": "object", "properties": {
                   "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}},
               "parent_directory": {"type": "string"},
               "open_in_editor": {"type": "boolean"}}, ["name", "files"]),
        _tool("edit_project_files", "Create or update code files inside an existing project. "
                                    "Use this for live code edits instead of reciting the full code. "
                                    "Omit directory only when you need to ask the user where the project is. "
                                    "Set open_in_editor=true only when asked to open it in a code editor.",
              {"directory": {"type": "string"},
               "files": {"type": "array", "items": {"type": "object", "properties": {
                   "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}},
               "open_in_editor": {"type": "boolean"}}, ["files"]),
        _tool("set_volume", "Change the system volume: percent for an absolute value, change to raise/lower, mute to silence.",
              {"percent": {"type": "integer"}, "change": {"type": "integer", "description": "e.g. 10 or -10"},
               "mute": {"type": "boolean"}}),
        _tool("media_control", "Control the media that is playing (music, video).",
              {"action": {"type": "string", "enum": list(MPRIS_METHODS)}}, ["action"]),
        _tool("take_screenshot", "Capture the user's screen and attach the image so you can see what they are "
                                  "looking at (it is also saved to their Pictures folder)."),
        _tool("lock_screen", "Lock the computer screen."),
        _tool("system_status", "Current system usage: CPU, memory, swap, GPU, disks, temperatures and the "
                               "busiest processes. Use when the user asks how the computer is doing or what is "
                               "using resources. The numbers are also shown on screen as charts."),
        _tool("show_panel", "Show a visual panel on the user's screen, built from blocks: use it whenever a "
                            "visual helps (comparisons, numbers, charts, tables, lists, steps, schedules, "
                            "weather, prices, recipes, summaries with key facts…). Compose the blocks freely. "
                            f"Write every text in {panel_language}. Block types — " + _block_help(),
              {"title": {"type": "string", "description": f"Short title in {panel_language}"},
               "blocks": {"type": "array", "description": "Blocks in display order",
                          "items": {"type": "object", "description": "A block: {type, ...its fields}"}},
               "size": {"type": "string", "enum": ["normal", "wide"],
                        "description": "wide for tables and charts with many columns"}},
              ["title", "blocks"]),
        _tool("show_text", "Show a text you wrote (message, email, post, summary, list, translation, code "
                           "snippet…) on the user's screen with a copy button. Use it whenever the user asks you "
                           "to write or draft something they will copy or keep; then just say it is on screen.",
              {"title": {"type": "string", "description": "Short title, e.g. Email to the landlord"},
               "text": {"type": "string", "description": "The complete text, ready to copy"}},
              ["title", "text"]),
    ]
    result += organizer.tools(_tool)
    if allow_computer and desktop is not None:
        limits = ("On this computer your desktop is ONLY a web browser: open_app does not work there and "
                  "browser shortcuts like ctrl+l do not exist. " if getattr(desktop, "browser_only", False) else "")
        result.append(_tool(
            "computer",
            limits +
            "Use YOUR OWN desktop: a separate virtual screen with your own mouse and keyboard, shown to the user "
            "in a window. It never touches the user's screen, mouse or keyboard, so use it for tasks you do on "
            "your own (navigate sites, fill forms, use apps). Open things there with action=open_url (url) or "
            "action=open_app (name); it starts empty and its browser is not logged in to the user's accounts. "
            "Every action returns a new screenshot; look at it before the next step. x and y go from 0 to 1000 "
            "relative to the latest screenshot (0,0 top-left), pointing at the center of the element. Click a "
            "text field before typing. Use key for shortcuts and special keys (enter, tab, esc, ctrl+l…). "
            "action=read returns the text and links of the page open in your browser, much faster than "
            "scrolling through screenshots: use it to read, and screenshots to find where to click.",
            {"action": {"type": "string", "enum": ["open_url", "open_app", "read", "screenshot", "click",
                                                   "double_click", "right_click", "middle_click", "move", "drag",
                                                   "type", "key", "scroll"]},
             "url": {"type": "string", "description": "Address for action=open_url"},
             "name": {"type": "string", "description": "App name for action=open_app (or browser for open_url)"},
             "x": {"type": "integer", "description": "0-1000, horizontal position on the latest screenshot"},
             "y": {"type": "integer", "description": "0-1000, vertical position on the latest screenshot"},
             "text": {"type": "string", "description": "Text to type (action=type)"},
             "keys": {"type": "string", "description": "Key or combination for action=key, e.g. enter, ctrl+l"},
             "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
             "amount": {"type": "integer", "description": "Scroll steps, default 5"},
             "to_x": {"type": "integer"}, "to_y": {"type": "integer"},
             "query": {"type": "string", "description": "For action=read: optional words to focus on"}},
            ["action"]))
    if allow_commands:
        result.append(_tool(
            "run_command",
            f"Run a {'PowerShell' if system.WINDOWS else 'bash'} command on the user's {system.NAME} computer only for tasks the other tools don't cover. "
            "Do not use this to create or edit project code or launch applications. The user confirms by voice "
            "or with a button on screen first (in automatic mode, safe read-only commands and writes inside the "
            "home folder run without asking).",
            {"command": {"type": "string"}, "reason": {"type": "string"}}, ["command"]))
    return result


FUNCTIONS = {
    "open_app": open_app, "close_app": close_app, "web_search": web_search,
    "open_url": open_url, "open_folder": open_folder, "set_volume": set_volume,
    "create_project": create_project,
    "edit_project_files": edit_project_files,
    "media_control": media_control, "take_screenshot": take_screenshot,
    "lock_screen": lock_screen, "run_command": run_command, "computer": computer,
    "read_file": read_file, "write_file": write_file, "read_page": read_page,
    "system_status": system_status, "show_text": show_text, "show_panel": show_panel,
    **organizer.FUNCTIONS,
}
organizer.actions = sys.modules[__name__]


DETAIL_CHARS = 90


def _short(value, limit=DETAIL_CHARS):
    value = " ".join(str(value).split())
    return value if len(value) <= limit else value[:limit - 1] + "…"


def describe(name, arguments):
    """Texto curto da ação para mostrar embaixo do notch (o comando exato, quando há um)."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            arguments = {}
    args = arguments if isinstance(arguments, dict) else {}
    get = args.get
    if name == "run_command":
        return _short(f"$ {get('command', '')}")
    if name == "computer":
        action = get("action", "")
        if action == "type":
            return _short(f'type "{get("text", "")}"')
        if action == "key":
            return f"key {get('keys', '')}"
        if action == "scroll":
            return f"scroll {get('direction', 'down')}"
        if action == "read":
            return "read page"
        if action in ("open_url", "open_app"):
            return _short(f"{action} {get('url') or get('name') or ''}")
        if action == "drag":
            return f"drag ({get('x')}, {get('y')}) → ({get('to_x')}, {get('to_y')})"
        if get("x") is not None and get("y") is not None:
            return f"{action} ({get('x')}, {get('y')})"
        return action
    if name == "web_search":
        return _short(f'web_search "{get("query", "")}"')
    if name in ("open_app", "close_app"):
        return f"{name} {get('name', '')}"
    if name == "open_url":
        return _short(f"open_url {get('url', '')}")
    if name == "read_page":
        return _short(f"read_page {get('url', '')}")
    if name in ("read_file", "write_file"):
        return _short(f"{name} {get('path', '')}")
    if name == "open_folder":
        return _short(f"open_folder {get('path', '')}")
    if name == "create_project":
        return _short(f"create_project {get('name', '')} ({len(get('files') or [])} files)")
    if name == "edit_project_files":
        files = [f.get("path", "") for f in (get("files") or []) if isinstance(f, dict)]
        return _short(f"edit {get('directory', '')}: {', '.join(files)}")
    if name == "set_volume":
        if get("mute") is not None:
            return f"set_volume mute={get('mute')}"
        return f"set_volume {get('percent') if get('percent') is not None else get('change')}"
    if name == "media_control":
        return f"media {get('action', '')}"
    if name in ("show_text", "show_panel"):
        return _short(f"{name} {get('title', '')}")
    if name in organizer.FUNCTIONS:
        about = next((get(k) for k in ("text", "title", "name", "key", "query", "which") if get(k)), "")
        return _short(f"{name} {get('action', '')} {about}".rstrip())
    return name


def call(name, arguments):
    global untrusted_seen
    function = FUNCTIONS.get(name)
    if function is None:
        return f"Unknown tool: {name}"
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            arguments = {}
    key = f"{name} {json.dumps(arguments or {}, sort_keys=True, ensure_ascii=False)}"
    if name in CACHEABLE and key in CALL_CACHE:
        return ("You already made this exact call in this request; nothing new was done. "
                f"Use the earlier result and move on to the next step: {CALL_CACHE[key]}")
    if name in UNTRUSTED_SOURCES:
        untrusted_seen = True
    try:
        result = function(**(arguments or {}))
        if name in CACHEABLE and isinstance(result, str):
            CALL_CACHE[key] = result
    except TypeError as error:
        result = f"Invalid arguments for {name}: {error}"
    except Exception as error:
        result = f"Error running {name}: {error}"
    if history_file is not None and name != "action_history":
        text = result.get("message", "") if isinstance(result, dict) else result
        # De páginas e arquivos fica só que foi lido, não o que estava escrito
        history.record(history_file, describe(name, arguments),
                       "done" if name in ("read_file", "read_page", "preferences", "notes") else text)
    return result
