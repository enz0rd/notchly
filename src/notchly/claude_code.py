"""
Claude Code como cérebro opcional do Notchly (experimental).

Usa o Claude Code instalado pelo próprio usuário, sem modificações, com a conta
em que ele entrou pelo fluxo oficial (`claude auth login`). O Notchly não lê,
copia nem guarda tokens ou credenciais: só executa o CLI e consulta
`claude auth status`, do qual usa apenas loggedIn, authMethod e subscriptionType.

Nenhuma ferramenta própria do Claude Code fica ativa: ele usa só as ferramentas
do Notchly, por MCP (tool_bridge.py), que rodam no motor com as mesmas regras do
modo local (confirmação por voz, área de trabalho da IA etc.).
"""

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import config, system

INSTALL_URL = "https://code.claude.com/docs"
# O autostart e o menu nem sempre têm o PATH do terminal (ex.: Homebrew, ~/.local/bin)
EXTRA_PATHS = ("~/.local/bin/claude", "~/.claude/local/claude", "/home/linuxbrew/.linuxbrew/bin/claude",
               "~/.npm-global/bin/claude", "/usr/local/bin/claude", "/usr/bin/claude",
               "/opt/homebrew/bin/claude")
WORK_DIR = config.STATE_DIR / "claude-code"     # pasta vazia: nada de CLAUDE.md de projetos
REQUEST_TIMEOUT = 900        # s no total por pedido (tarefas com várias ações levam minutos)
SILENCE_TIMEOUT = 120        # s sem saída do CLI nem ferramenta rodando
SESSION_IDLE = 20 * 60       # depois disso, a próxima pergunta começa uma conversa nova
TERMINALS = (("konsole", ["-e"]), ("gnome-terminal", ["--"]), ("kgx", ["--"]), ("ptyxis", ["--"]),
             ("xfce4-terminal", ["-x"]), ("kitty", []), ("alacritty", ["-e"]), ("foot", []),
             ("wezterm", ["start", "--"]), ("xterm", ["-e"]))


class ClaudeCodeError(RuntimeError):
    """Falha ao usar o Claude Code; `kind` diz qual mensagem falar ao usuário."""

    def __init__(self, message, kind="error"):
        super().__init__(message)
        self.kind = kind     # missing | login | limit | error


class Cancelled(Exception):
    """A resposta foi interrompida (frase de ativação)."""


# ==========================================
# INSTALAÇÃO E CONTA
# ==========================================

def find_executable(setting=""):
    """Caminho do `claude`, ou None. `setting` permite apontar outro executável."""
    candidates = [setting] if setting else []
    candidates += ["claude"] + [str(Path(p).expanduser()) for p in EXTRA_PATHS]
    if system.WINDOWS:
        candidates.append(str(Path("~/.local/bin/claude.exe").expanduser()))
    for candidate in candidates:
        path = shutil.which(candidate) if not os.path.dirname(candidate) else (
            candidate if os.path.isfile(candidate) and os.access(candidate, os.X_OK) else None)
        # .cmd/.bat passam pelo cmd.exe, que interpretaria o texto dos argumentos como comando
        if path and not (system.WINDOWS and path.lower().endswith((".cmd", ".bat"))):
            return path
    return None


def _run(argv, timeout=20):
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout,
                          stdin=subprocess.DEVNULL, env=config.clean_env())


def version(executable):
    try:
        out = _run([executable, "--version"])
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip().split()[0] if out.returncode == 0 and out.stdout.strip() else None


def auth_status(executable):
    """{"logged_in", "method", "plan"} pelo comando oficial. O resto da resposta (e-mail,
    organização) é descartado aqui e nunca registrado."""
    try:
        out = _run([executable, "auth", "status", "--json"])
        data = json.loads(out.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {"logged_in": False, "method": "", "plan": "", "error": True}
    return {"logged_in": bool(data.get("loggedIn")), "method": str(data.get("authMethod") or ""),
            "plan": str(data.get("subscriptionType") or "")}


def diagnose(setting=""):
    """Situação para mostrar ao usuário: instalado? versão? conta conectada?"""
    path = find_executable(setting)
    if path is None:
        return {"installed": False, "path": None, "version": None, "logged_in": False, "method": "", "plan": ""}
    status = auth_status(path)
    return {"installed": True, "path": path, "version": version(path), **status}


def terminal_command(argv):
    """argv dentro de um emulador de terminal (o login oficial precisa de um), ou None."""
    for name, flag in TERMINALS:
        path = shutil.which(name)
        if path:
            return [path, *flag, *argv]
    return None


def start_login(setting=""):
    """Abre `claude auth login` num terminal: o usuário conclui o login no fluxo oficial.
    O Notchly não lê nada do que aparece ali."""
    path = find_executable(setting)
    if path is None:
        raise ClaudeCodeError("Claude Code is not installed", "missing")
    argv = terminal_command([path, "auth", "login"])
    if argv is None:
        raise ClaudeCodeError("no terminal emulator found to run the login")
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=config.clean_env())


# ==========================================
# CONVERSA
# ==========================================

class Session:
    """Uma conversa com o Claude Code em modo não interativo (`claude -p`), continuada
    com --resume. Só um pedido por vez; cancel() encerra o processo do pedido."""

    def __init__(self, setting="", model="", log=print, mcp_config=None):
        self.setting = setting
        self.model = model
        self.log = log
        self.mcp_config = mcp_config      # ferramentas do Notchly (None: só conversa)
        self.activity = 0.0
        self.session_id = None
        self.last_used = 0.0
        self.proc = None
        self.lock = threading.Lock()
        self.cancelled = False

    def reset(self):
        self.session_id = None

    def touch(self):
        """Uma ferramenta do Notchly está rodando: o CLI está esperando, não travado."""
        self.activity = time.monotonic()

    def command(self, executable, system_prompt):
        argv = [executable, "-p", "--output-format", "stream-json", "--verbose",
                "--include-partial-messages",
                "--tools", "",                       # nenhuma ferramenta própria do Claude Code
                "--permission-mode", "dontAsk", "--permission-prompts", "none",
                "--setting-sources", "",             # sem settings, hooks, plugins e CLAUDE.md do usuário
                "--disable-slash-commands",
                "--strict-mcp-config"]               # só o MCP do Notchly, nunca os do usuário
        if self.mcp_config:
            argv += ["--mcp-config", str(self.mcp_config), "--allowedTools", "mcp__notchly"]
        argv += ["--system-prompt", system_prompt,
                "--system-prompt-snapshot", "off"]   # data/hora e idioma do prompt sempre atuais
        if self.model:
            argv += ["--model", self.model]
        if self.session_id:
            argv += ["--resume", self.session_id]
        return argv

    def ask(self, prompt, system_prompt, on_text=None):
        """Texto da resposta. on_text(pedaço) recebe o streaming; se devolver False, cancela."""
        if self.session_id and time.monotonic() - self.last_used > SESSION_IDLE:
            self.session_id = None
        try:
            return self._ask(prompt, system_prompt, on_text)
        except ClaudeCodeError as error:
            if error.kind == "error" and self.session_id:
                # Conversa antiga não encontrada ou corrompida: tenta uma vez com uma nova
                self.log(f"Claude Code: recomeçando a conversa ({error}).")
                self.session_id = None
                return self._ask(prompt, system_prompt, on_text)
            raise

    def _ask(self, prompt, system_prompt, on_text):
        executable = find_executable(self.setting)
        if executable is None:
            raise ClaudeCodeError("Claude Code is not installed", "missing")
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.cancelled = False
            self.proc = subprocess.Popen(
                self.command(executable, system_prompt), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, cwd=WORK_DIR, env=config.clean_env(),
                **system.new_group())
        proc = self.proc
        errors = []
        threading.Thread(target=self._drain, args=(proc.stderr, errors), daemon=True).start()
        last_output = [time.monotonic()]
        started = time.monotonic()
        watchdog = threading.Thread(target=self._watch, args=(proc, last_output, started), daemon=True)
        watchdog.start()
        try:
            try:
                proc.stdin.write(prompt)    # pelo stdin: sem limite de tamanho nem confusão com opções
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            parts, result, first = [], None, None
            for line in proc.stdout:
                last_output[0] = time.monotonic()
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "system" and event.get("subtype") == "init":
                    unexpected = [t for t in event.get("tools") or [] if not str(t).startswith("mcp__notchly__")]
                    if unexpected:
                        self.log(f"Claude Code: ferramentas inesperadas ativas: {unexpected}")
                    source = event.get("apiKeySource")
                    if source and source != "none":
                        self.log(f"Claude Code: usando chave de API ({source}), não a assinatura.")
                elif kind == "stream_event":
                    inner = event.get("event") or {}
                    block = inner.get("content_block") or {}
                    if inner.get("type") == "content_block_start" and block.get("type") == "text" and parts:
                        # Texto novo depois de uma ferramenta: não grudar na frase anterior
                        parts.append("\n")
                        if on_text is not None:
                            on_text("\n")
                    delta = inner.get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        if first is None:
                            first = time.monotonic() - started
                        parts.append(delta["text"])
                        if on_text is not None and on_text(delta["text"]) is False:
                            self.cancel()
                            raise Cancelled()
                elif kind == "rate_limit_event":
                    info = event.get("rate_limit_info") or {}
                    if info.get("status") == "rejected":
                        raise ClaudeCodeError("subscription usage limit reached", "limit")
                elif kind == "result":
                    result = event
                    break
            if self.cancelled:
                raise Cancelled()
            if result is None:
                proc.wait(timeout=10)
                detail = " ".join(errors)[-300:] or f"exit code {proc.returncode}"
                raise ClaudeCodeError(f"Claude Code stopped without an answer ({detail})",
                                      _kind_from(detail))
            if result.get("is_error"):
                detail = str(result.get("result") or result.get("subtype") or "unknown error")
                raise ClaudeCodeError(detail[:300], _kind_from(detail))
            self.session_id = result.get("session_id") or self.session_id
            self.last_used = time.monotonic()
            self.log(f"Claude Code respondeu em {time.monotonic() - started:.1f}s"
                     + (f" (primeiro trecho em {first:.1f}s)" if first else ""))
            return str(result.get("result") or "".join(parts)).strip()
        finally:
            self._stop(proc)
            with self.lock:
                if self.proc is proc:
                    self.proc = None

    @staticmethod
    def _drain(stream, errors):
        for line in stream:
            errors.append(line.strip())
            del errors[:-20]

    def _watch(self, proc, last_output, started):
        while proc.poll() is None:
            now = time.monotonic()
            quiet = now - max(last_output[0], self.activity)
            if quiet > SILENCE_TIMEOUT or now - started > REQUEST_TIMEOUT:
                self.log("Claude Code demorou demais; encerrando o pedido.")
                self._stop(proc)
                return
            time.sleep(1)

    def cancel(self):
        """Interrompe o pedido em andamento (só o processo que este objeto abriu)."""
        with self.lock:
            proc = self.proc
            if proc is not None:
                self.cancelled = True
        if proc is not None:
            self._stop(proc)

    @staticmethod
    def _stop(proc):
        system.stop_tree(proc)


def _kind_from(detail):
    text = detail.lower()
    if any(word in text for word in ("not logged in", "please run /login", "invalid api key", "auth",
                                     "oauth", "401", "credentials")):
        return "login"
    if any(word in text for word in ("usage limit", "rate limit", "limit reached", "429")):
        return "limit"
    return "error"
