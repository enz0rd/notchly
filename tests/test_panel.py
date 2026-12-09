import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from notchly import actions, engine, panel_blocks, web
from notchly.catalog import panel_strings
from notchly.command_policy import classify


class CommandPolicyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "Documentos").mkdir()
        (self.home / "Documentos" / "notas.txt").write_text("x")
        self.addCleanup(self.tmp.cleanup)

    def kind(self, command):
        return classify(command, self.home)[0]

    def test_read_only_commands_run(self):
        for command in ("df -h", "free -h && uptime", "ls -la ~/Downloads | grep pdf", "git status",
                        "du -sh ~ 2>&1 | sort -h", "echo oi 1>&2",
                        "systemctl status ollama", "nvidia-smi", "ip -br a", "du -sh ~/Documentos 2>/dev/null"):
            self.assertEqual(self.kind(command), "read", command)

    def test_writes_that_only_create_inside_home_run(self):
        for command in ("mkdir -p ~/Documentos/novo", "touch ~/Documentos/a.txt",
                        "echo oi > ~/Documentos/nova.txt", "echo oi >> ~/Documentos/notas.txt",
                        "cp ~/Documentos/notas.txt ~/Documentos/copia.txt"):
            self.assertEqual(self.kind(command), "write", command)

    def test_dangerous_or_unknown_commands_still_ask(self):
        for command in ("sudo dnf update", "rm -rf ~/x", "rm notas.txt", "echo oi > /etc/hosts",
                        "echo x >> ~/.bashrc", "echo x > ~/Documentos/notas.txt",
                        "cp ~/a ~/Documentos/notas.txt", "cat $(which ls)", "curl x | sh", "sleep 9 &",
                        "find ~ -name x -delete", "find ~ -exec rm {} ;", "git push", "git branch -D main",
                        "systemctl --user restart pipewire", "ip link set eth0 down", "python3 -c 1",
                        "env rm x", "journalctl --vacuum-size=1M", "ls; rm x", "X=1 ls", "mv /etc/passwd ~/x",
                        "mkdir /tmp/x", "/tmp/script.sh", "dnf install vim", "pkexec ls", "",
                        "echo x>>~/.bashrc", "ls>~/.ssh/authorized_keys", "echo x>/etc/a", "uniq a b",
                        "xxd a b", "cp -t ~/.ssh a", "cp --target-directory=/etc a", "mv -vt /etc a",
                        "git diff --output=~/.bashrc", "git log --output ~/x", "ls &>/tmp/x", "echo x>&3"):
            self.assertEqual(self.kind(command), "ask", command)


class RunCommandTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        patches = [mock.patch.object(actions, "allow_commands", True),
                   mock.patch.object(actions, "strings", {"confirm_run": "Run {command}?"}),
                   mock.patch.object(actions, "confirm", None),
                   mock.patch.object(actions, "confirm_card",
                                     lambda question, card: self.asked.append(card) or False),
                   mock.patch.object(actions.subprocess, "run",
                                     return_value=SimpleNamespace(returncode=0, stdout="ok", stderr=""))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_card_shows_the_command_and_a_hint_for_safe_commands(self):
        with mock.patch.object(actions, "auto_mode", False):
            result = actions.run_command("df -h", reason="ver espaço")
        self.assertIn("did not confirm", result)
        self.assertEqual(self.asked[0]["command"], "df -h")
        self.assertEqual(self.asked[0]["detail"], "ver espaço")
        self.assertTrue(self.asked[0]["auto_hint"])
        self.assertFalse(self.asked[0]["danger"])

    def test_auto_mode_runs_safe_commands_without_asking(self):
        with mock.patch.object(actions, "auto_mode", True):
            result = actions.run_command("df -h")
        self.assertEqual(self.asked, [])
        self.assertIn("Exit code 0", result)

    def test_auto_mode_still_asks_for_dangerous_commands(self):
        with mock.patch.object(actions, "auto_mode", True):
            result = actions.run_command("sudo rm -rf /var/cache")
        self.assertIn("did not confirm", result)
        self.assertTrue(self.asked[0]["danger"])


class AutoProjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        (self.home / "Projetos" / "site").mkdir(parents=True)
        self.asked = []
        for patch in (mock.patch.object(actions, "HOME", self.home),
                      mock.patch.object(actions, "auto_mode", True),
                      mock.patch.object(actions, "strings", {"confirm_edit": "{path} {files}?"}),
                      mock.patch.object(actions, "confirm", None),
                      mock.patch.object(actions, "confirm_card",
                                        lambda question, card: self.asked.append(card) or False)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_normal_project_files_are_written_without_asking(self):
        result = actions.edit_project_files(str(self.home / "Projetos" / "site"),
                                            [{"path": "index.html", "content": "<h1>oi</h1>"}])
        self.assertIn("Updated", result)
        self.assertEqual(self.asked, [])

    def test_hidden_or_outside_paths_still_ask(self):
        for directory, path in ((str(self.home), ".bashrc"), (str(self.home), ".config/autostart/x.desktop"),
                                (str(self.home / "Projetos" / "site"), ".github/workflows/x.yml"),
                                (tempfile.gettempdir(), "x.py")):
            self.asked.clear()
            result = actions.edit_project_files(directory, [{"path": path, "content": "x"}])
            self.assertIn("did not confirm", result, (directory, path))
            self.assertEqual(len(self.asked), 1)
        self.assertFalse((self.home / ".bashrc").exists())


class PanelToolsTest(unittest.TestCase):
    def setUp(self):
        self.shown = []
        patch = mock.patch.object(actions, "panel",
                                  lambda title, blocks, **extra: self.shown.append((title, blocks, extra))
                                  or extra.get("id", "p1"))
        patch.start()
        self.addCleanup(patch.stop)
        actions.reset_task()

    def test_show_text_goes_to_the_panel(self):
        result = actions.call("show_text", {"title": "E-mail", "text": "Olá!"})
        title, blocks, _extra = self.shown[0]
        self.assertEqual(title, "E-mail")
        self.assertEqual(blocks[0]["text"], "Olá!")
        self.assertEqual(blocks[1]["items"][0]["action"], "copy")
        self.assertIn("copy button", result)

    def test_show_text_without_panel_asks_to_read_it(self):
        with mock.patch.object(actions, "panel", None):
            self.assertIn("not available", actions.show_text("x", "texto"))

    def test_system_status_shows_charts_and_returns_numbers(self):
        result = actions.call("system_status", {})
        title, blocks, _extra = self.shown[0]
        self.assertEqual(title, panel_strings("en")["system_title"])
        self.assertIn("RAM:", result)
        self.assertEqual(blocks[0]["type"], "stats")
        self.assertIn("meter", [b["type"] for b in blocks])

    def test_search_results_become_cards_with_images(self):
        found = [("RTX 4070", "https://loja.example/rtx", "R$ 4.399", "https://img.example/rtx.jpg"),
                 ("Review", "https://blog.example/rtx", "boa placa")]
        done = threading.Event()

        def fake_preview(link, dest, thumb=None):
            if thumb:
                return Path(str(dest) + ".jpg")
            return None

        original = actions._show

        def show(title, blocks, **extra):
            if extra.get("id"):
                done.set()
            return original(title, blocks, **extra)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(actions, "TMP", Path(tmp)), \
                mock.patch.object(actions, "search_backends", return_value=[("Fake", lambda q: found)]), \
                mock.patch.object(web, "preview_image", side_effect=fake_preview), \
                mock.patch.object(actions, "_show", side_effect=show):
            result = actions.web_search("rtx 4070")
            self.assertTrue(done.wait(5))
        self.assertIn("RTX 4070 — https://loja.example/rtx", result)
        title, first, _extra = self.shown[0]
        self.assertEqual(title, "rtx 4070")
        self.assertEqual(first[0]["type"], "links")
        self.assertEqual([c["host"] for c in first[0]["items"]], ["loja.example", "blog.example"])
        update = self.shown[-1][1][0]["items"]
        self.assertTrue(update[0]["image"].endswith(".jpg"))
        self.assertNotIn("image", update[1])

    def test_model_built_panel_is_sanitized_and_images_load_later(self):
        done = threading.Event()
        original = actions._show

        def show(title, blocks, **extra):
            if extra.get("id"):
                done.set()
            return original(title, blocks, **extra)

        blocks = [{"type": "stats", "items": [{"label": "Preço", "value": "R$ 10"}]},
                  {"type": "confirm"},                      # interno: a IA não cria botões de aprovar
                  {"type": "nope"},
                  {"type": "image", "url": "https://img.example/a.png"},
                  {"type": "image", "url": "file:///etc/passwd"}]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(actions, "TMP", Path(tmp)), \
                mock.patch.object(web, "preview_image",
                                  side_effect=lambda page, dest, thumb=None: Path(str(dest) + ".png")), \
                mock.patch.object(actions, "_show", side_effect=show):
            result = actions.call("show_panel", {"title": "Teste", "blocks": json.dumps(blocks), "size": "wide"})
            self.assertTrue(done.wait(5))
        self.assertIn("Shown", result)
        self.assertIn("3 invalid", result)
        title, shown, extra = self.shown[0]
        self.assertEqual(extra, {"size": "wide"})
        self.assertEqual([b["type"] for b in shown], ["stats", "image"])
        self.assertTrue(self.shown[-1][1][1]["image"].endswith(".png"))
        self.assertTrue(self.shown[-1][2]["update"])   # fotos atrasadas nunca trocam um painel mais novo

    def test_show_panel_tool_is_offered_in_the_user_language(self):
        with mock.patch.object(actions, "panel_language", "Brazilian Portuguese"):
            tool = next(t for t in actions.tools() if t["function"]["name"] == "show_panel")
        self.assertIn("Brazilian Portuguese", tool["function"]["description"])
        self.assertIn("chart", tool["function"]["description"])


class PanelBlocksTest(unittest.TestCase):
    def test_limits_and_unsafe_values(self):
        clean, images = panel_blocks.sanitize(
            [{"type": "text", "text": "x" * 10000},
             {"type": "links", "items": [{"title": "a", "url": "javascript:alert(1)"},
                                         {"title": "b", "url": "https://ok.example/", "image": "http://i.example/x.png"}]},
             {"type": "buttons", "items": [{"label": "Rodar", "action": "run", "value": "rm -rf ~"},
                                           {"label": "Abrir", "action": "open", "value": "https://ok.example/"}]}]
            + [{"type": "divider"}] * 100)
        self.assertLessEqual(len(clean), panel_blocks.MAX_BLOCKS)
        self.assertLessEqual(len(clean[0]["text"]), panel_blocks.MAX_TEXT + 1)
        self.assertEqual([i["url"] for i in clean[1]["items"]], ["https://ok.example/"])
        self.assertEqual(images, [clean[1]["items"][0]])
        self.assertEqual([b["action"] for b in clean[2]["items"]], ["open"])

    def test_garbage_is_ignored(self):
        self.assertEqual(panel_blocks.sanitize("not a list"), ([], []))
        self.assertEqual(panel_blocks.sanitize([None, 3, {"type": "confirm"}]), ([], []))

    def test_every_language_has_every_panel_string(self):
        from notchly.catalog import PANEL_STRINGS
        keys = set(PANEL_STRINGS["en"])
        for language, strings in PANEL_STRINGS.items():
            self.assertEqual(set(strings), keys, language)


class PreviewImageTest(unittest.TestCase):
    def test_finds_open_graph_image_in_any_attribute_order(self):
        page = ('<head><meta content="https://x.example/a.png" property="og:image">'
                '<meta name="twitter:image" content="https://x.example/b.png"></head>')
        self.assertEqual(web.preview_image_url(page), "https://x.example/a.png")
        self.assertIsNone(web.preview_image_url("<meta name='description' content='x'>"))

    def test_private_addresses_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(web.preview_image("http://127.0.0.1/", Path(tmp) / "x",
                                                "http://192.168.0.1/a.png"))


class FakeNotch:
    running = True

    def __init__(self):
        self.sent = []
        self.counter = 0

    def new_id(self):
        self.counter += 1
        return f"p{self.counter}"

    def send(self, **message):
        self.sent.append(message)

    def state(self, *args):
        pass

    def level(self, *args):
        pass


class ConfirmCardTest(unittest.TestCase):
    def assistant(self):
        assistant = object.__new__(engine.Assistant)
        assistant.notch = FakeNotch()
        assistant.panel_text = panel_strings("pt-BR")
        assistant.pending = {}
        assistant.text = {"confirm_label": "Confirma?", "understanding": "Entendendo",
                          "yes": ["sim"], "no": ["não"]}
        assistant.mic = SimpleNamespace(clear=lambda: None)
        assistant.cfg = {"auto_mode": False}
        return assistant

    def test_click_approves_without_waiting_for_the_speech(self):
        assistant = self.assistant()
        spoke = threading.Event()

        def long_speech(text, interruptible=False, stop=None):
            spoke.set()
            stop.wait(10)   # só para quando o clique chega

        assistant.play_speech = long_speech
        assistant.record = mock.Mock(side_effect=AssertionError("não deve ouvir depois do clique"))

        def click():
            spoke.wait(5)
            panel_id = assistant.notch.sent[0]["panel"]["id"]
            assistant.on_panel_event({"id": panel_id, "action": "approve"})

        threading.Thread(target=click).start()
        started = time.monotonic()
        result = assistant.confirm_with_card("Vou executar df -h. Confirma?",
                                             {"kind": "command", "command": "df -h", "auto_hint": True})
        self.assertTrue(result)
        self.assertLess(time.monotonic() - started, 5)
        card = assistant.notch.sent[0]["panel"]
        types = [b["type"] for b in card["blocks"]]
        self.assertEqual(types[-1], "confirm")
        self.assertIn({"type": "code", "text": "df -h", "copy": False}, card["blocks"])
        self.assertEqual(card["blocks"][-1]["hint"], assistant.panel_text["auto_hint"])
        self.assertEqual(card["timeout"], 0)
        self.assertEqual(assistant.notch.sent[-1], {"panel": {"close": card["id"]}})

    def test_click_during_listening_answers_too(self):
        assistant = self.assistant()
        assistant.play_speech = lambda *a, **k: None

        def record(start_timeout=6, cancel=None):
            panel_id = assistant.notch.sent[0]["panel"]["id"]
            assistant.on_panel_event({"id": panel_id, "action": "deny"})
            self.assertTrue(cancel.is_set())
            return None

        assistant.record = record
        self.assertFalse(assistant.confirm_with_card("Posso fechar o Firefox?", {"kind": "close"}))

    def test_late_updates_are_marked_so_the_notch_can_drop_them(self):
        assistant = self.assistant()
        first = assistant.show_panel("Busca", [{"type": "divider"}])
        assistant.show_panel("Busca", [{"type": "divider"}], id=first, update=True)
        self.assertNotIn("update", assistant.notch.sent[0]["panel"])
        self.assertTrue(assistant.notch.sent[1]["panel"]["update"])
        self.assertEqual(assistant.notch.sent[1]["panel"]["id"], first)

    def test_auto_mode_is_only_enabled_after_the_click(self):
        assistant = self.assistant()
        assistant.tray_state = lambda: None
        thread = threading.Thread(target=assistant.ask_auto_mode)
        with mock.patch.object(engine.config, "load", return_value={}), \
                mock.patch.object(engine.config, "save") as save, \
                mock.patch.object(engine.actions, "auto_mode", False):
            thread.start()
            for _ in range(50):
                if assistant.notch.sent:
                    break
                time.sleep(0.02)
            self.assertFalse(engine.actions.auto_mode)
            card = assistant.notch.sent[0]["panel"]
            self.assertEqual(card["title"], assistant.panel_text["auto_title"])
            assistant.on_panel_event({"id": card["id"], "action": "approve"})
            thread.join(5)
            self.assertTrue(engine.actions.auto_mode)
        save.assert_called_once_with({"auto_mode": True})


class OllamaKeepAliveTest(unittest.TestCase):
    def test_keep_alive_comes_from_the_settings_and_is_validated(self):
        assistant = object.__new__(engine.Assistant)
        for value, expected in (("2m", "2m"), ("30s", "30s"), ("0", "0"), ("-1", "-1"),
                                ("drop table", "2m"), ("", "2m")):
            assistant.cfg = {"ollama_keep_alive": value}
            self.assertEqual(assistant.keep_alive(), expected, value)

    def test_preload_is_skipped_outside_the_running_engine_and_in_claude_mode(self):
        assistant = object.__new__(engine.Assistant)
        assistant.claude = None
        with mock.patch.object(engine, "urlopen") as urlopen:
            assistant.warm_up()          # motor não está rodando (testes)
            assistant.claude = object()
            assistant.preload_model()    # modo Claude: não carrega o Ollama
        urlopen.assert_not_called()


class NotchEventsTest(unittest.TestCase):
    def test_panel_events_from_the_notch_reach_the_callback(self):
        events = []
        client = engine.NotchClient(on_event=events.append)
        lines = [json.dumps({"panel_event": {"id": "p1", "action": "approve"}}) + "\n",
                 "[notch] mensagem qualquer\n", json.dumps({"other": 1}) + "\n"]
        client._read(SimpleNamespace(stdout=iter(lines)))
        self.assertEqual(events, [{"id": "p1", "action": "approve"}])


if __name__ == "__main__":
    unittest.main()


class QtNotchFallbackTest(unittest.TestCase):
    """No GNOME sem PySide6 no sistema, o notch Qt roda no Python embutido (com o PySide6 dele)."""

    def start(self, has_bundled_qt, missing=()):
        client = engine.NotchClient()
        spec = SimpleNamespace(origin="/opt/notchly/PySide6/__init__.py")
        with mock.patch.object(engine.system, "LINUX", True), \
             mock.patch.object(engine.system, "gtk_notch_possible", return_value=False), \
             mock.patch.object(engine.system, "missing_qt_libs", return_value=list(missing)), \
             mock.patch.object(engine, "find_system_python_with_qt", return_value=None), \
             mock.patch.object(engine.importlib.util, "find_spec",
                               return_value=spec if has_bundled_qt else None), \
             mock.patch.object(engine.subprocess, "Popen") as popen, \
             mock.patch.object(engine.threading, "Thread"), \
             mock.patch.object(engine, "log") as log:
            client.start()
        self.log = log
        return popen

    def test_uses_bundled_python_on_gnome(self):
        popen = self.start(has_bundled_qt=True)
        self.assertEqual(popen.call_args.args[0][0], engine.sys.executable)
        self.assertEqual(popen.call_args.args[0][-1], str(engine.NOTCH_QT_SCRIPT))

    def test_no_notch_without_any_pyside6(self):
        self.start(has_bundled_qt=False).assert_not_called()

    def test_no_notch_when_x11_libs_are_missing(self):
        self.start(has_bundled_qt=True, missing=["libxcb-icccm.so.4"]).assert_not_called()
        self.assertIn("libxcb-icccm.so.4", self.log.call_args.args[0])


class MissingQtLibsTest(unittest.TestCase):
    def test_lists_only_libraries_not_found(self):
        from notchly import system
        with tempfile.TemporaryDirectory() as folder:
            plugin = Path(folder) / "Qt" / "plugins" / "platforms" / "libqxcb.so"
            plugin.parent.mkdir(parents=True)
            plugin.touch()
            ldd = SimpleNamespace(stdout="\tlibxcb.so.1 => /usr/lib/libxcb.so.1 (0x1)\n"
                                         "\tlibxcb-icccm.so.4 => not found\n")
            with mock.patch.object(system.subprocess, "run", return_value=ldd):
                self.assertEqual(system.missing_qt_libs(folder), ["libxcb-icccm.so.4"])
            self.assertEqual(system.missing_qt_libs(Path(folder) / "nada"), ["libqxcb.so"])
