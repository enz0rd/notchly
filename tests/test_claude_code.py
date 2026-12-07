import json
import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notchly import claude_code  # noqa: E402
from notchly.engine import Assistant  # noqa: E402

# Imita o `claude` só no que o Notchly usa: --version, auth status e -p com stream-json
FAKE_CLI = textwrap.dedent("""\
    #!{python}
    import json, os, sys, time
    args = sys.argv[1:]
    mode = os.environ.get("FAKE_MODE", "ok")
    log = os.environ.get("FAKE_LOG")
    def out(event):
        print(json.dumps(event), flush=True)
    if args == ["--version"]:
        print("2.1.337 (Claude Code)")
        sys.exit(0)
    if args[:2] == ["auth", "status"]:
        logged = mode != "logged_out"
        print(json.dumps({{"loggedIn": logged, "authMethod": "claude.ai" if logged else "none",
                          "subscriptionType": "pro" if logged else None, "email": "pessoa@example.com",
                          "orgId": "org-123", "orgName": "Org"}}))
        sys.exit(0)
    prompt = sys.stdin.read()
    if log:
        with open(log, "a") as f:
            f.write(json.dumps({{"args": args, "prompt": prompt, "cwd": os.getcwd()}}) + "\\n")
    if mode == "resume_error" and "--resume" in args:
        out({{"type": "result", "subtype": "error_during_execution", "is_error": True,
             "result": "No conversation found with session ID", "session_id": "x"}})
        sys.exit(1)
    out({{"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "apiKeySource": "none"}})
    if mode == "logged_out":
        out({{"type": "result", "subtype": "success", "is_error": True,
             "result": "Not logged in · Please run /login", "session_id": "s0"}})
        sys.exit(1)
    if mode == "limit":
        out({{"type": "rate_limit_event", "rate_limit_info": {{"status": "rejected"}}}})
        time.sleep(5)
        sys.exit(1)
    pieces = ["Olá, tudo bem? ", "Posso ajudar ", "com mais alguma coisa?"]
    for piece in pieces:
        out({{"type": "stream_event", "event": {{"type": "content_block_delta",
             "delta": {{"type": "thinking_delta", "thinking": "hmm"}}}}}})
        out({{"type": "stream_event", "event": {{"type": "content_block_delta",
             "delta": {{"type": "text_delta", "text": piece}}}}}})
        if mode == "slow":
            time.sleep(5)
    out({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": "".join(pieces)}}]}}}})
    out({{"type": "rate_limit_event", "rate_limit_info": {{"status": "allowed"}}}})
    out({{"type": "result", "subtype": "success", "is_error": False, "result": "".join(pieces),
         "session_id": "sessao-1"}})
""")


class FakeCliTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.cli = self.root / "claude"
        self.cli.write_text(FAKE_CLI.format(python=sys.executable))
        self.cli.chmod(self.cli.stat().st_mode | stat.S_IEXEC)
        self.log_file = self.root / "calls.jsonl"
        self.env = patch.dict(os.environ, {"FAKE_MODE": "ok", "FAKE_LOG": str(self.log_file)})
        self.env.start()
        self.work = patch.object(claude_code, "WORK_DIR", self.root / "work")
        self.work.start()

    def tearDown(self):
        self.work.stop()
        self.env.stop()
        self.dir.cleanup()

    def calls(self):
        return [json.loads(line) for line in self.log_file.read_text().splitlines()]

    def session(self):
        return claude_code.Session(str(self.cli), "sonnet", log=lambda *_: None)


class InstallationTest(FakeCliTest):
    def test_missing_cli_is_reported(self):
        with patch.object(claude_code, "EXTRA_PATHS", ()), patch.object(claude_code.shutil, "which",
                                                                       return_value=None):
            self.assertIsNone(claude_code.find_executable())
            self.assertFalse(claude_code.diagnose()["installed"])
            with self.assertRaises(claude_code.ClaudeCodeError) as raised:
                claude_code.Session().ask("oi", "prompt")
        self.assertEqual(raised.exception.kind, "missing")

    def test_diagnose_keeps_only_status_fields(self):
        info = claude_code.diagnose(str(self.cli))
        self.assertEqual(info, {"installed": True, "path": str(self.cli), "version": "2.1.337",
                                "logged_in": True, "method": "claude.ai", "plan": "pro"})
        self.assertNotIn("pessoa@example.com", json.dumps(info))
        self.assertNotIn("org-123", json.dumps(info))

    def test_logged_out_account(self):
        with patch.dict(os.environ, {"FAKE_MODE": "logged_out"}):
            info = claude_code.diagnose(str(self.cli))
            self.assertTrue(info["installed"])
            self.assertFalse(info["logged_in"])
            with self.assertRaises(claude_code.ClaudeCodeError) as raised:
                self.session().ask("oi", "prompt")
        self.assertEqual(raised.exception.kind, "login")

    def test_login_opens_the_official_command_in_a_terminal(self):
        def which(name):
            return "/usr/bin/konsole" if name == "konsole" else None

        with patch.object(claude_code.shutil, "which", side_effect=which), \
                patch.object(claude_code.subprocess, "Popen") as popen:
            claude_code.start_login(str(self.cli))
        self.assertEqual(popen.call_args[0][0], ["/usr/bin/konsole", "-e", str(self.cli), "auth", "login"])
        self.assertEqual(popen.call_args[1]["stdout"], claude_code.subprocess.DEVNULL)


class SessionTest(FakeCliTest):
    def test_streams_text_only_and_keeps_the_conversation(self):
        session = self.session()
        pieces = []
        answer = session.ask("- oi, tudo bem?", "Você é um assistente.", on_text=pieces.append)
        self.assertEqual(pieces, ["Olá, tudo bem? ", "Posso ajudar ", "com mais alguma coisa?"])
        self.assertEqual(answer, "Olá, tudo bem? Posso ajudar com mais alguma coisa?")
        session.ask("e agora?", "Você é um assistente.")
        first, second = self.calls()
        self.assertEqual(first["prompt"], "- oi, tudo bem?")        # pelo stdin, nunca como opção
        self.assertNotIn("--resume", first["args"])
        self.assertEqual(second["args"][second["args"].index("--resume") + 1], "sessao-1")
        args = first["args"]
        self.assertEqual(args[args.index("--tools") + 1], "")
        for flag in ("-p", "--strict-mcp-config", "--disable-slash-commands", "--include-partial-messages"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--setting-sources") + 1], "")   # nada do ~/.claude do usuário
        self.assertNotIn("--mcp-config", args)                            # sem ponte: só conversa
        self.assertNotIn("--bare", args)            # --bare não usa a conta (só chave de API)
        self.assertEqual(args[args.index("--model") + 1], "sonnet")
        self.assertEqual(args[args.index("--system-prompt-snapshot") + 1], "off")
        self.assertEqual(Path(first["cwd"]), self.root / "work")

    def test_stale_conversation_is_restarted_once(self):
        session = self.session()
        session.ask("oi", "p")
        with patch.dict(os.environ, {"FAKE_MODE": "resume_error"}):
            answer = session.ask("de novo", "p")
        self.assertTrue(answer.startswith("Olá"))
        self.assertEqual(["--resume" in call["args"] for call in self.calls()], [False, True, False])

    def test_old_conversation_starts_fresh_after_idle(self):
        session = self.session()
        session.ask("oi", "p")
        session.last_used -= claude_code.SESSION_IDLE + 1
        session.ask("oi de novo", "p")
        self.assertNotIn("--resume", self.calls()[1]["args"])

    def test_usage_limit_is_reported(self):
        with patch.dict(os.environ, {"FAKE_MODE": "limit"}):
            with self.assertRaises(claude_code.ClaudeCodeError) as raised:
                self.session().ask("oi", "p")
        self.assertEqual(raised.exception.kind, "limit")

    def test_interrupting_the_answer_kills_the_process_group(self):
        session = self.session()
        seen = {}

        def on_text(piece):
            seen["pid"] = session.proc.pid
            return False          # frase de ativação durante a resposta

        with patch.dict(os.environ, {"FAKE_MODE": "slow"}):
            started = time.monotonic()
            with self.assertRaises(claude_code.Cancelled):
                session.ask("oi", "p", on_text=on_text)
        self.assertLess(time.monotonic() - started, 4)
        with self.assertRaises(ProcessLookupError):
            os.killpg(seen["pid"], 0)
        self.assertIsNone(session.proc)


class EngineTest(unittest.TestCase):
    def make_assistant(self, claude, fallback=True):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"claude_code_fallback": fallback}
        assistant.language = "pt-BR"
        assistant.lang = {"prompt_name": "Portuguese", "whisper": "pt"}
        assistant.name = "Jarvis"
        assistant.conversation = []
        assistant.interrupted = False
        assistant.text = {"thinking": "pensando", "llm_error": "erro", "claude_login": "Entre na conta."}
        assistant.notch = Mock()
        assistant.claude = claude
        assistant.bridge = None
        assistant.task_steps = []
        assistant.start_task_watch = Mock()
        assistant.stop_task_watch = Mock()
        assistant.spoken = []
        assistant.speak = lambda text, interruptible=False: assistant.spoken.append(text)
        assistant.play_speech = lambda source, interruptible=False, stop=None: \
            assistant.spoken.extend(source.sentences(stop))
        return assistant

    def test_claude_answer_is_spoken_and_remembered(self):
        claude = Mock()

        def ask(prompt, system_prompt, on_text):
            self.assertIn("Reply in Portuguese", prompt)
            self.assertIn("you have no tools", system_prompt)
            assistant.start_task_watch.assert_called_once()   # chamar o assistente cancela o pedido
            on_text("Olá! Tudo bem por aqui. ")
            return "Olá! Tudo bem por aqui."

        claude.ask.side_effect = ask
        assistant = self.make_assistant(claude)
        assistant._ask = Mock()
        assistant.ask("oi, tudo bem?")
        self.assertEqual(" ".join(assistant.spoken), "Olá! Tudo bem por aqui.")
        self.assertEqual(assistant.conversation[-1]["content"], "Olá! Tudo bem por aqui.")
        assistant._ask.assert_not_called()

    def test_claude_failure_says_why_and_falls_back_to_ollama(self):
        claude = Mock()
        claude.ask.side_effect = claude_code.ClaudeCodeError("Not logged in", "login")
        assistant = self.make_assistant(claude)
        assistant._ask = Mock()
        assistant.ask("abre o firefox")
        self.assertEqual(assistant.spoken, ["Entre na conta."])
        assistant._ask.assert_called_once_with("abre o firefox")

        assistant = self.make_assistant(claude, fallback=False)
        assistant._ask = Mock()
        assistant.ask("abre o firefox")
        assistant._ask.assert_not_called()

    def test_interrupted_claude_answer_is_dropped(self):
        claude = Mock()
        claude.ask.side_effect = claude_code.Cancelled()
        assistant = self.make_assistant(claude)
        assistant._ask = Mock()
        assistant.ask("conta uma história")
        self.assertEqual(assistant.spoken, [])
        self.assertEqual(assistant.conversation, [])
        assistant._ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class InterruptDuringToolsTest(unittest.TestCase):
    def test_wake_word_during_a_tool_cancels_the_cli(self):
        import threading
        assistant = EngineTest.make_assistant(None, Mock())
        cancelled = threading.Event()
        claude = assistant.claude

        def ask(prompt, system_prompt, on_text):
            assistant.interrupted = True          # frase de ativação ouvida no meio de uma ação
            if not cancelled.wait(2):
                raise AssertionError("not cancelled")
            raise claude_code.Cancelled()

        claude.ask.side_effect = ask
        claude.cancel.side_effect = cancelled.set
        assistant._ask = Mock()
        assistant.ask("pesquisa preços")
        self.assertTrue(cancelled.is_set())
        self.assertEqual(assistant.spoken, [])
        assistant._ask.assert_not_called()


class NoRepeatAfterActionsTest(unittest.TestCase):
    def test_failure_after_an_action_does_not_redo_it_with_ollama(self):
        assistant = EngineTest.make_assistant(None, Mock())

        def ask(prompt, system_prompt, on_text):
            assistant.claude_calls = 1              # já gravou um arquivo pela ponte
            assistant.task_steps.append("write_file Documentos/precos.csv")
            raise claude_code.ClaudeCodeError("Claude Code stopped without an answer", "error")

        assistant.claude.ask.side_effect = ask
        assistant._ask = Mock()
        assistant.text["claude_error"] = "O Claude Code não respondeu."
        assistant.ask("cria a planilha")
        assistant._ask.assert_not_called()
        self.assertEqual(assistant.spoken, ["O Claude Code não respondeu."])
        self.assertIn("write_file Documentos/precos.csv", assistant.conversation[-1]["content"])


class McpArgsTest(FakeCliTest):
    def test_bridge_tools_are_the_only_ones_allowed(self):
        session = claude_code.Session(str(self.cli), "", log=lambda *_: None, mcp_config="/tmp/x/tools.json")
        session.ask("oi", "p")
        args = self.calls()[0]["args"]
        self.assertEqual(args[args.index("--mcp-config") + 1], "/tmp/x/tools.json")
        self.assertEqual(args[args.index("--allowedTools") + 1], "mcp__notchly")
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertNotIn("--model", args)
