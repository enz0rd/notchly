"""
Ações no computador, expostas ao Ollama como ferramentas.

Os resultados voltam para o modelo (em inglês, ele traduz ao responder).
Comandos de terminal e fechar apps pedem confirmação por voz.
"""

import configparser
import html
import json
import os
import re
import shutil
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
from urllib.request import Request, urlopen

from .catalog import GENERIC_APPS
from .config import clean_env

HOME = Path.home()

# Preenchidos pelo motor na inicialização
confirm = None          # função(pergunta) -> bool
strings = {}            # textos do idioma escolhido
allow_commands = True


def normalize(text):
    text = unicodedata.normalize("NFKD", str(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def launch(argv):
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, env=clean_env())


def run(argv, timeout=10):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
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
    if not have("xdg-settings"):
        return ""
    _, out = run(["xdg-settings", "get", "default-web-browser"])
    return out.strip().removesuffix(".desktop")


def open_app(name):
    app = find_app(name)
    if app is None:
        return (f"No installed application matching '{name}' was found. "
                f"If '{name}' is a website, call open_url with its address instead.")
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
    if confirm and not confirm(strings["confirm_close"].format(app=label)):
        return "The user did not confirm; nothing was closed."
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
        if have("gio"):
            launch(["gio", "launch", app["path"], url])
        elif have("gtk-launch"):
            launch(["gtk-launch", app["id"], url])
        else:
            return "No launcher tool (gio or gtk-launch) available to choose the browser."
        return f"Opened {host} in {app['name']}."

    launch(["xdg-open", url])
    return f"Opened {host} in the default browser."


def _text(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def web_search(query, open_browser=False):
    if open_browser:
        launch(["xdg-open", "https://duckduckgo.com/?q=" + quote_plus(query)])
    try:
        request = Request("https://html.duckduckgo.com/html/?q=" + quote_plus(query),
                          headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=12) as response:
            page = response.read().decode("utf-8", errors="replace")
    except Exception as error:
        return f"Search failed: {error}"

    titles = re.findall(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S)
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', page, re.S)
    results = []
    for i, (href, title) in enumerate(titles[:5]):
        link = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        snippet = _text(snippets[i]) if i < len(snippets) else ""
        results.append(f"{i + 1}. {_text(title)} ({urlparse(link).netloc}): {snippet}")
    if not results:
        return "The search returned no results."
    prefix = "Opened the search in the browser. " if open_browser else ""
    return prefix + "Results:\n" + "\n".join(results)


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
    launch(["xdg-open", str(target)])
    return f"Opened folder {target}."


def set_volume(percent=None, change=None, mute=None):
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
    if have("spectacle"):
        cmd = ["spectacle", "-b", "-n", "-f", "-o", str(path)]
    elif have("gnome-screenshot"):
        cmd = ["gnome-screenshot", "-f", str(path)]
    elif have("grim"):
        cmd = ["grim", str(path)]
    else:
        return "No screenshot tool (spectacle, gnome-screenshot, grim) available."
    code, out = run(cmd, timeout=20)
    return f"Screenshot saved to {path}." if code == 0 else f"Failed: {out[:200]}"


def lock_screen():
    code, out = run(["loginctl", "lock-session"])
    return "Screen locked." if code == 0 else f"Failed: {out[:200]}"


def run_command(command, reason=""):
    if not allow_commands:
        return "Running terminal commands is disabled in the settings."
    if confirm is None or not confirm(strings["confirm_run"].format(command=command)):
        return "The user did not confirm; the command was not run."
    try:
        result = subprocess.run(["bash", "-lc", command], capture_output=True, text=True,
                                timeout=60, env=clean_env())
    except subprocess.TimeoutExpired:
        return "The command took longer than 60 seconds and was stopped."
    output = (result.stdout + result.stderr).strip()
    return f"Exit code {result.returncode}. Output:\n{output[-1500:] or '(empty)'}"


# ==========================================
# DEFINIÇÕES PARA O OLLAMA
# ==========================================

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
        _tool("web_search", "Search the internet and return the top results. Use for current facts, news, prices, weather.",
              {"query": {"type": "string"},
               "open_browser": {"type": "boolean", "description": "true if the user asked to open/show the search in the browser"}},
              ["query"]),
        _tool("open_url", "Open a website or web page. Use it whenever the user mentions a site, e.g. "
                          "'open YouTube in Brave' -> url='youtube.com', browser='Brave'.",
              {"url": {"type": "string", "description": "Site address, e.g. youtube.com or https://github.com"},
               "browser": {"type": "string",
                           "description": "Browser the user asked for (e.g. Brave, Firefox). Omit for the default browser."}},
              ["url"]),
        _tool("open_folder", "Open a folder in the file manager (downloads, documents, pictures, desktop or a path).",
              {"path": {"type": "string"}}, ["path"]),
        _tool("set_volume", "Change the system volume: percent for an absolute value, change to raise/lower, mute to silence.",
              {"percent": {"type": "integer"}, "change": {"type": "integer", "description": "e.g. 10 or -10"},
               "mute": {"type": "boolean"}}),
        _tool("media_control", "Control the media that is playing (music, video).",
              {"action": {"type": "string", "enum": list(MPRIS_METHODS)}}, ["action"]),
        _tool("take_screenshot", "Take a screenshot."),
        _tool("lock_screen", "Lock the computer screen."),
    ]
    if allow_commands:
        result.append(_tool(
            "run_command",
            "Run a bash command on the user's Linux computer for tasks the other tools don't cover. The user confirms by voice first.",
            {"command": {"type": "string"}, "reason": {"type": "string"}}, ["command"]))
    return result


FUNCTIONS = {
    "open_app": open_app, "close_app": close_app, "web_search": web_search,
    "open_url": open_url, "open_folder": open_folder, "set_volume": set_volume,
    "media_control": media_control, "take_screenshot": take_screenshot,
    "lock_screen": lock_screen, "run_command": run_command,
}


def call(name, arguments):
    function = FUNCTIONS.get(name)
    if function is None:
        return f"Unknown tool: {name}"
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            arguments = {}
    try:
        return function(**(arguments or {}))
    except TypeError as error:
        return f"Invalid arguments for {name}: {error}"
    except Exception as error:
        return f"Error running {name}: {error}"
