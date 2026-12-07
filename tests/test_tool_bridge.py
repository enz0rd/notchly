import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notchly import actions, config, tool_bridge  # noqa: E402
from notchly.engine import Assistant, CLAUDE_TOOL_CALLS, LIMIT_NOTE  # noqa: E402

TOOLS = [{"type": "function", "function": {"name": "web_search", "description": "Search",
                                            "parameters": {"type": "object", "properties": {
                                                "query": {"type": "string"}}, "required": ["query"]}}}]


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.state = patch.object(config, "STATE_DIR", Path(self.dir.name))
        self.state.start()
        self.calls = []

        def call(name, arguments):
            self.calls.append((name, arguments))
            return {"text": f"Results for {arguments.get('query')}"}

        self.server = tool_bridge.BridgeServer(lambda: TOOLS, call, log=lambda *_: None)

    def tearDown(self):
        self.server.close()
        self.state.stop()
        self.dir.cleanup()

    def mcp(self, *messages, token=None):
        stdin = io.StringIO("".join(json.dumps(m) + "\n" for m in messages))
        stdout = io.StringIO()
        env = {"NOTCHLY_BRIDGE": str(self.server.path), "NOTCHLY_BRIDGE_TOKEN": token or self.server.token}
        with patch.dict(os.environ, env):
            tool_bridge.serve_mcp(stdin, stdout)
        return [json.loads(line) for line in stdout.getvalue().splitlines()]

    def test_mcp_session_lists_and_calls_notchly_tools(self):
        replies = self.mcp(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "web_search", "arguments": {"query": "rtx 4070"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "nope"})
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4])       # notificação não tem resposta
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        tool = replies[1]["result"]["tools"][0]
        self.assertEqual(tool["name"], "web_search")
        self.assertEqual(tool["inputSchema"]["required"], ["query"])
        self.assertEqual(replies[2]["result"]["content"], [{"type": "text", "text": "Results for rtx 4070"}])
        self.assertEqual(self.calls, [("web_search", {"query": "rtx 4070"})])
        self.assertEqual(replies[3]["error"]["code"], -32601)

    def test_wrong_token_is_refused(self):
        replies = self.mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token="errado")
        self.assertIn("error", replies[0])
        self.assertEqual(self.calls, [])

    def test_socket_and_config_are_private(self):
        config_file = self.server.mcp_config("/usr/bin/python3", "/app/run.py")
        self.assertEqual(stat.S_IMODE(self.server.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(config_file.stat().st_mode), 0o600)
        server = json.loads(config_file.read_text())["mcpServers"]["notchly"]
        self.assertEqual(server["args"], ["-s", "-E", "/app/run.py", "mcp"])
        self.assertEqual(server["env"]["NOTCHLY_BRIDGE_TOKEN"], self.server.token)

    def test_screenshots_go_back_as_images(self):
        with tempfile.NamedTemporaryFile(suffix=".png") as image:
            image.write(b"png")
            image.flush()
            content = tool_bridge._content({"text": "Screenshot", "image_path": image.name})
        self.assertEqual(content[1], {"type": "image", "data": "cG5n", "mimeType": "image/png"})


class EngineBridgeCallTest(unittest.TestCase):
    def make_assistant(self):
        assistant = object.__new__(Assistant)
        assistant.bridge_lock = threading.Lock()
        assistant.claude_busy = True
        assistant.claude_calls = 0
        assistant.interrupted = False
        assistant.claude = Mock()
        assistant.task_steps = []
        assistant.notch = Mock()
        assistant.text = {"thinking": "pensando", "actions": {}}
        assistant.current_speech = Mock(hold=False)
        assistant.new_speech = Mock(side_effect=lambda hold=False: setattr(
            assistant, "current_speech", Mock(hold=hold)) or assistant.current_speech)
        return assistant

    def test_tool_runs_after_the_preamble_is_spoken(self):
        assistant = self.make_assistant()
        preamble = assistant.current_speech
        with patch.object(actions, "tools", return_value=TOOLS), \
                patch.object(actions, "call", return_value="Results: 1. RTX 4070") as call:
            reply = assistant.bridge_call("web_search", {"query": "rtx 4070"})
        self.assertEqual(reply, {"text": "Results: 1. RTX 4070"})
        call.assert_called_once_with("web_search", {"query": "rtx 4070"})
        preamble.finish.assert_called_once()          # termina de falar antes de agir
        assistant.new_speech.assert_called_once_with(hold=True)   # depois, só a resposta final
        self.assertEqual(assistant.task_steps, ['web_search "rtx 4070"'])
        assistant.claude.touch.assert_called()

    def test_unknown_tools_stopped_requests_and_limits_are_refused(self):
        assistant = self.make_assistant()
        with patch.object(actions, "tools", return_value=TOOLS), patch.object(actions, "call") as call:
            self.assertTrue(assistant.bridge_call("run_command", {"command": "rm -rf ~"})["error"])
            assistant.interrupted = True
            self.assertTrue(assistant.bridge_call("web_search", {"query": "x"})["error"])
            assistant.interrupted = False
            assistant.claude_busy = False
            self.assertTrue(assistant.bridge_call("web_search", {"query": "x"})["error"])
            assistant.claude_busy = True
            assistant.claude_calls = CLAUDE_TOOL_CALLS
            self.assertEqual(assistant.bridge_call("web_search", {"query": "x"})["text"], LIMIT_NOTE)
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
