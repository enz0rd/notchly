"""Ponto de entrada do Python embutido: `run.py engine` ou `run.py helper ...`.
No Windows e no macOS, também `run.py open|setup|start|stop|uninstall` (no Linux isso é o AppRun)."""

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def updating(marker, seconds=900):
    try:
        recent = time.time() - marker.stat().st_mtime < seconds
    except OSError:
        return False
    marker.unlink(missing_ok=True)
    return recent


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "engine"
    if command == "engine":
        from notchly import engine
        return engine.main()
    if command == "mcp":
        # Servidor MCP aberto pelo Claude Code: ferramentas do Notchly (ver tool_bridge.py)
        from notchly import tool_bridge
        return tool_bridge.serve_mcp()
    if command == "helper":
        from notchly import helper
        return helper.main(sys.argv[2:])
    if command == "open":     # atalho do menu: configura na primeira vez ou se já está rodando
        from notchly import config, launcher, updater
        if updating(updater.UPDATING) and launcher.running():
            return 0      # aberto pelo instalador durante uma atualização automática
        if config.is_configured() and not launcher.running():
            if sys.platform == "darwin":
                return launcher.supervise()      # o app aberto continua sendo o dono do processo
            launcher.start()
            return 0
        command, sys.argv[1:] = "setup", []
    if command == "uninstall":
        from notchly import launcher, setup_extras
        launcher.stop()
        setup_extras.set_autostart(False)
        return 0
    if command == "setup":
        arguments = sys.argv[2:]
        screen = "manage_qt.py" if "--manage" in arguments else "wizard_qt.py"
        script = Path(__file__).resolve().parent / "notchly" / screen
        return subprocess.call([sys.executable, "-s", str(script), *(a for a in arguments if a != "--manage")])
    if command in ("run", "start", "stop"):
        from notchly import launcher
        if command == "run":
            return launcher.supervise()
        if command == "start":
            launcher.restart()
            return 0
        return 0 if launcher.stop() else 1
    print(f"Comando desconhecido: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
