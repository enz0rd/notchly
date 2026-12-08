"""
Ferramentas do Notchly para o Claude Code, via MCP.

O Claude Code abre o servidor MCP (`run.py mcp`, processo filho dele), que só
repassa as chamadas para o motor do Notchly por um socket Unix (no Windows, que
não o tem no Python, por TCP só em 127.0.0.1). As ferramentas
rodam no motor, com as mesmas regras do modo local: confirmação por voz para
comandos e teclas perigosas, área de trabalho própria da IA, passos embaixo do
notch. O socket fica numa pasta só do usuário (0600) e exige um token aleatório
de cada execução.
"""

import base64
import hmac
import json
import os
import secrets
import socket
import sys
import threading
from pathlib import Path

from . import config

SERVER_NAME = "notchly"
TOOL_PREFIX = f"mcp__{SERVER_NAME}__"
PROTOCOL_VERSION = "2025-06-18"
MAX_LINE = 64 * 1024 * 1024
UNIX = hasattr(socket, "AF_UNIX")


def _connect(address):
    """Socket ligado a "tcp:host:porta" ou ao caminho de um socket Unix."""
    if address.startswith("tcp:"):
        _, host, port = address.split(":")
        return socket.create_connection((host, int(port)))
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(address)
    return sock


# ==========================================
# LADO DO MOTOR
# ==========================================

class BridgeServer:
    """Socket Unix no motor. list_tools() -> [definições]; call_tool(nome, args) -> {text, image_path}."""

    def __init__(self, list_tools, call_tool, log=print):
        self.list_tools = list_tools
        self.call_tool = call_tool
        self.log = log
        self.token = secrets.token_hex(24)
        folder = config.STATE_DIR / "bridge"
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o700)
        self.path = folder / f"tools-{os.getpid()}.sock"
        self.path.unlink(missing_ok=True)
        if UNIX:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.bind(str(self.path))
            self.path.chmod(0o600)
            self.address = str(self.path)
        else:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.bind(("127.0.0.1", 0))    # qualquer um conecta; o token é que autoriza
            self.address = f"tcp:127.0.0.1:{self.sock.getsockname()[1]}"
        self.sock.listen(4)
        self.closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    def mcp_config(self, python, run_script):
        """Arquivo --mcp-config (0600: tem o token) que faz o Claude Code abrir o servidor MCP."""
        target = self.path.with_suffix(".json")
        data = {"mcpServers": {SERVER_NAME: {
            "type": "stdio", "command": python, "args": ["-s", "-E", str(run_script), "mcp"],
            "env": {"NOTCHLY_BRIDGE": self.address, "NOTCHLY_BRIDGE_TOKEN": self.token}}}}
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(data, file)
        return target

    def _accept(self):
        while not self.closed:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        with conn, conn.makefile("rb") as reader, conn.makefile("wb") as writer:
            for line in reader:
                try:
                    request = json.loads(line)
                except ValueError:
                    return
                if not hmac.compare_digest(str(request.get("token", "")), self.token):
                    self.log("Ponte de ferramentas: pedido sem o token certo recusado.")
                    return
                try:
                    if request.get("op") == "list":
                        reply = {"tools": self.list_tools()}
                    elif request.get("op") == "call":
                        reply = self.call_tool(str(request.get("name", "")), request.get("arguments") or {})
                    else:
                        reply = {"error": "unknown operation"}
                except Exception as error:   # nunca derruba o motor por causa de uma ferramenta
                    reply = {"text": f"Error running the tool: {error}", "error": True}
                writer.write((json.dumps(reply, ensure_ascii=False) + "\n").encode())
                writer.flush()

    def close(self):
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass
        self.path.unlink(missing_ok=True)
        self.path.with_suffix(".json").unlink(missing_ok=True)


def tool_result(output):
    """Resultado de actions.call no formato da ponte."""
    if isinstance(output, dict):
        reply = {"text": str(output.get("message", "Tool completed."))}
        if output.get("image_path"):
            reply["image_path"] = str(output["image_path"])
        return reply
    return {"text": str(output)}


# ==========================================
# SERVIDOR MCP (processo aberto pelo Claude Code)
# ==========================================

class _Bridge:
    def __init__(self, path, token):
        self.sock = _connect(path)
        self.reader = self.sock.makefile("rb")
        self.token = token

    def close(self):
        self.reader.close()
        self.sock.close()

    def request(self, **message):
        message["token"] = self.token
        self.sock.sendall((json.dumps(message, ensure_ascii=False) + "\n").encode())
        line = self.reader.readline(MAX_LINE)
        if not line:
            raise ConnectionError("Notchly is not running")
        return json.loads(line)


def _mcp_tools(definitions):
    tools = []
    for item in definitions:
        function = item.get("function", item)
        tools.append({"name": function["name"], "description": function.get("description", ""),
                      "inputSchema": function.get("parameters") or {"type": "object", "properties": {}}})
    return tools


def _content(reply):
    content = [{"type": "text", "text": reply.get("text", "")}]
    path = reply.get("image_path")
    if path:
        try:
            data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
            content.append({"type": "image", "data": data, "mimeType": "image/png"})
        except OSError:
            content[0]["text"] += " (The screenshot could not be attached.)"
    return content


def handle(message, bridge):
    """Uma mensagem JSON-RPC do Claude Code -> resposta (ou None para notificações)."""
    method, ident = message.get("method"), message.get("id")
    if ident is None:
        return None                                  # notificação (ex.: notifications/initialized)
    try:
        if method == "initialize":
            requested = (message.get("params") or {}).get("protocolVersion") or PROTOCOL_VERSION
            result = {"protocolVersion": requested, "capabilities": {"tools": {}},
                      "serverInfo": {"name": SERVER_NAME, "version": "1"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": _mcp_tools(bridge.request(op="list").get("tools", []))}
        elif method == "tools/call":
            params = message.get("params") or {}
            reply = bridge.request(op="call", name=params.get("name", ""), arguments=params.get("arguments") or {})
            result = {"content": _content(reply), "isError": bool(reply.get("error"))}
        else:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"unknown method {method}"}}
    except (OSError, ValueError, ConnectionError) as error:
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": str(error)}}
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def serve_mcp(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for stream in (stdin, stdout):     # JSON-RPC é UTF-8; o padrão do Windows não é
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    bridge = _Bridge(os.environ["NOTCHLY_BRIDGE"], os.environ["NOTCHLY_BRIDGE_TOKEN"])
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = handle(message, bridge)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
    bridge.close()
    return 0
