"""Ponto de entrada do Python embutido: `run.py engine` ou `run.py helper ...`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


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
    print(f"Comando desconhecido: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
