"""
Quais comandos o modo automático pode executar sem perguntar.

Só passa o que dá para analisar com segurança: comandos simples (ligados por
|, &&, || ou ;) de uma lista conhecida de leitura, e escritas que só criam ou
acrescentam coisas dentro da pasta pessoal (fora de pastas ocultas). Qualquer
coisa diferente — sudo, rm, substituição $(...), redirecionamento para fora da
home, sobrescrever um arquivo existente, programa desconhecido — continua
pedindo confirmação.
"""

import re
import shlex
from pathlib import Path

from . import system

READ = {
    "ls", "cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "wc", "du", "df", "free",
    "uptime", "uname", "whoami", "id", "groups", "hostname", "hostnamectl", "date", "cal", "pwd", "echo",
    "printf", "stat", "file", "which", "whereis", "type", "realpath", "readlink", "basename", "dirname",
    "lsblk", "lscpu", "lsusb", "lspci", "lsmod", "nproc", "sensors", "ps", "pgrep", "pidof", "top", "htop",
    "sort", "cut", "tr", "column", "nl", "fold", "fmt", "paste", "join", "comm", "diff", "cmp",
    "md5sum", "sha1sum", "sha256sum", "sha512sum", "b2sum", "tree", "locale", "printenv", "nvidia-smi",
    "ip", "ss", "ping", "dig", "host", "nslookup", "findmnt", "mount", "journalctl", "systemctl",
    "flatpak", "rpm", "dnf", "apt", "dpkg", "pacman", "pip", "pip3", "git", "find", "xdg-user-dir",
    "jq", "zcat", "od", "hexdump", "strings", "test", "true", "false", "seq", "yes", "sleep",
    "inxi", "fastfetch", "neofetch", "lsof", "vmstat", "iostat", "w", "who", "last", "env", "tac", "rev",
}
WRITE = {"mkdir", "touch", "cp", "mv", "tee", "ln"}
MAC_READ = {"sw_vers", "vm_stat", "system_profiler", "mdfind", "mdls", "diskutil", "pmset", "defaults", "brew"}

# Subcomandos/opções que tornam um comando de leitura perigoso
SUBCOMMANDS = {
    "systemctl": {"status", "list-units", "list-unit-files", "is-active", "is-enabled", "is-failed", "show",
                  "list-timers", "cat"},
    "journalctl": None,   # tratado por opções abaixo
    "git": {"status", "log", "diff", "show", "branch", "remote", "rev-parse", "describe", "shortlog",
            "blame", "ls-files", "tag"},
    "flatpak": {"list", "info", "search", "history", "remotes"},
    "rpm": {"-q", "-qa", "-qi", "-ql", "-qf", "--query"},
    "dnf": {"list", "info", "search", "repolist", "history", "provides", "check-update", "repoquery"},
    "apt": {"list", "show", "search", "policy"},
    "dpkg": {"-l", "-L", "-s", "-S", "--list", "--status"},
    "pacman": {"-Q", "-Qi", "-Ql", "-Qs", "-Ss", "-Si"},
    "pip": {"list", "show", "freeze", "--version"},
    "pip3": {"list", "show", "freeze", "--version"},
    "ip": {"a", "addr", "address", "r", "route", "link", "-br", "-4", "-6", "-c", "-s"},
    "mount": set(),       # só sem argumentos (listar)
    "diskutil": {"list", "info"},
    "pmset": {"-g"},
    "defaults": {"read", "domains"},
    "brew": {"list", "info", "search", "outdated"},
}
BAD_OPTIONS = {
    "find": {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"},
    "journalctl": {"--vacuum-size", "--vacuum-time", "--vacuum-files", "--rotate", "--flush", "--relinquish-var",
                   "--setup-keys", "--update-catalog"},
    "git": {"-D", "-d", "--delete", "-m", "-M", "--move", "-f", "--force", "add", "rm", "set-url", "prune",
            "--output", "-o", "--ext-diff", "--textconv"},
    "sort": {"-o", "--output"},
    "tree": {"-o"},
    "ip": {"set", "add", "del", "delete", "flush", "change", "replace", "append", "save", "restore"},
    "env": None,          # env PROGRAMA executaria outra coisa: só sem argumentos
    "top": set(),
    "yes": None,
}
UNSAFE_CHARS = re.compile(r"[`$\\]|<\(|>\(|<<|\n|(?<![&>])&(?![&])|\(|\)|\{|\}")
SEPARATORS = re.compile(r"\s*(?:\|\||&&|;|\|)\s*")


def _path(raw, home):
    """Caminho como o bash veria rodando na home (~ e relativos contam a partir dela)."""
    raw = str(raw)
    if raw == "~" or raw.startswith("~/"):
        raw = str(home) + raw[1:]
    path = Path(raw)
    return path if path.is_absolute() else home / path


def _inside_home(raw, home):
    """Caminho dentro da home e fora de pastas ocultas (~/.config, ~/.ssh…)."""
    path = _path(raw, home)
    try:
        resolved = path.resolve(strict=False)
        relative = resolved.relative_to(home.resolve())
    except (OSError, ValueError):
        return False
    return not system.private_parts(relative.parts)


def _join_redirections(tokens):
    """Junta '2' '>' '&1' e '>' 'arquivo' como o bash entende."""
    words, i = [], 0
    while i < len(tokens):
        token = tokens[i]
        if token == ">&" and i + 1 < len(tokens) and tokens[i + 1] in ("1", "2"):
            prefix = words.pop() if words and words[-1] in ("1", "2") else ""
            words.append(f"{prefix}>&{tokens[i + 1]}")   # 2>&1: junta as saídas, não grava nada
            i += 2
            continue
        if token in (">", ">>", "<", ">&", "<&", ">|", "&>", "&>>"):
            if token in (">&", "&>", "&>>", ">|", "<&"):
                raise ValueError("unsupported redirection")
            prefix = words.pop() if words and words[-1].isdigit() and len(words[-1]) == 1 else ""
            target = tokens[i + 1] if i + 1 < len(tokens) else ""
            if target in (">", ">>", "<", "&"):
                raise ValueError("bad redirection")
            if not target:
                raise ValueError("missing target")
            words.append(prefix + token + target)
            i += 2
            continue
        if any(ch in token for ch in "<>|&;"):
            raise ValueError("unexpected shell operator")
        words.append(token)
        i += 1
    return words


def _redirections(words, home):
    """Tira os redirecionamentos da lista de palavras. Devolve (palavras, motivo de recusa)."""
    rest, i = [], 0
    while i < len(words):
        word = words[i]
        match = re.fullmatch(r"(\d?)(>>|>|<)(.*)", word)
        if match:
            target = match.group(3) or (words[i + 1] if i + 1 < len(words) else "")
            i += 1 if match.group(3) else 2
            if match.group(2) == "<":
                continue
            if target in ("/dev/null", "&1", "&2"):
                continue
            if not _inside_home(target, home):
                return None, f"writes outside the home folder or into a hidden folder ({target})"
            if match.group(2) == ">" and _path(target, home).exists():
                return None, f"would overwrite {target}"
            rest.append(("write", target))
            continue
        rest.append(word)
        i += 1
    return rest, None


# PowerShell: no modo automático só passa leitura. Nada é gravado sem perguntar
WINDOWS_READ = {
    "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type", "get-item", "test-path",
    "get-location", "pwd", "get-process", "ps", "get-service", "get-date", "get-volume", "get-psdrive",
    "get-computerinfo", "get-filehash", "select-object", "select", "sort-object", "sort", "measure-object",
    "format-table", "ft", "format-list", "fl", "select-string", "sls", "findstr", "write-output", "echo",
    "whoami", "hostname", "systeminfo", "tasklist", "where.exe", "tree",
}
# Sem variáveis, subexpressões, blocos, redirecionamentos nem vários comandos
WINDOWS_UNSAFE = re.compile(r"[`$(){};&<>@\n\r]|--%|\\\\|//")       # \\ e //: pastas de rede


def _classify_powershell(command):
    if WINDOWS_UNSAFE.search(command):
        return "ask", "uses features that cannot be checked (variables, subexpressions, redirection, network)"
    for part in command.split("|"):
        words = part.split()
        if not words or words[0].lower() not in WINDOWS_READ:
            return "ask", f"{words[0] if words else 'this'} is not on the list of safe commands"
        for word in words[1:]:
            lower = word.lower()
            # consultar outro computador envia as credenciais do usuário
            if lower.startswith(("-comp", "-cn")) or lower in ("/s", "/u", "/p"):
                return "ask", f"{words[0]} on another computer"
    return "read", ""


def classify(command, home=None):
    """('read' | 'write' | 'ask', motivo). Só 'read' e 'write' rodam sem confirmação."""
    home = Path(home or Path.home())
    command = (command or "").strip()
    if not command:
        return "ask", "empty command"
    if system.WINDOWS:
        return _classify_powershell(command)
    if UNSAFE_CHARS.search(command):
        return "ask", "uses shell features that cannot be checked (substitution, subshell, background…)"
    if re.search(r"(?:^|\s)(?:sudo|su|doas|pkexec|run0)(?:\s|$)", command):
        return "ask", "needs administrator rights"
    kind = "read"
    for part in SEPARATORS.split(command):
        if not part:
            continue
        try:
            # punctuation_chars separa redirecionamentos colados (echo x>>~/.bashrc)
            lexer = shlex.shlex(part, posix=True, punctuation_chars="<>|&;")
            lexer.whitespace_split = True
            words = _join_redirections(list(lexer))
        except ValueError:
            return "ask", "could not parse the command"
        words, problem = _redirections(words, home)
        if problem:
            return "ask", problem
        if any(isinstance(w, tuple) for w in words):
            kind = "write"
            words = [w for w in words if not isinstance(w, tuple)]
        if words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            return "ask", "sets environment variables"
        if not words:
            continue
        program = Path(words[0]).name
        args = words[1:]
        if "/" in words[0] and not words[0].startswith(("/usr/bin/", "/bin/")):
            return "ask", f"runs a program by path ({words[0]})"
        if program in READ or (system.MAC and program in MAC_READ):
            bad = BAD_OPTIONS.get(program, set())
            if bad is None and args:
                return "ask", f"{program} with arguments"
            if bad and any(a in bad or a.split("=")[0] in bad for a in args):
                return "ask", f"{program} with an option that changes things"
            allowed = SUBCOMMANDS.get(program)
            if allowed is not None:
                options = [a for a in args if not a.startswith("-") or program in ("rpm", "dpkg", "pacman", "pmset")]
                first = options[0] if options else (args[0] if args else "")
                if program == "mount":
                    if args:
                        return "ask", "mount with arguments"
                elif first not in allowed and not (program == "systemctl" and not args):
                    return "ask", f"{program} {first}".strip()
            continue
        if program in WRITE:
            kind = "write"
            if any(a in ("-t", "-T") or a.startswith(("--target-directory", "--no-target-directory"))
                   or (a.startswith("-") and not a.startswith("--") and "t" in a[1:]) for a in args
                   if program in ("cp", "mv", "ln")):
                return "ask", f"{program} with a target-directory option"
            targets = [a for a in args if not a.startswith("-")]
            if not targets:
                return "ask", f"{program} without paths"
            if any(not _inside_home(t, home) for t in targets if program != "cp" or t is targets[-1]):
                return "ask", f"{program} outside the home folder"
            if program in ("cp", "mv", "ln") and len(targets) >= 2:
                if not _inside_home(targets[-1], home):
                    return "ask", f"{program} outside the home folder"
                destination = _path(targets[-1], home)
                if destination.exists() and not destination.is_dir():
                    return "ask", f"would overwrite {targets[-1]}"
                if program == "mv" and any(not _inside_home(t, home) for t in targets[:-1]):
                    return "ask", "moves files from outside the home folder"
            if program == "tee" and ("-a" not in args and "--append" not in args):
                if any(_path(t, home).exists() for t in targets):
                    return "ask", "would overwrite a file"
            continue
        return "ask", f"{program} is not on the list of safe commands"
    return kind, ""
