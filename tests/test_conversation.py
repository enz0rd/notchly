import base64
import io
import json
import sys
import tempfile
import os
import subprocess
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notchly import actions, audio, config, helper, textnorm, tts
from notchly.catalog import LANGUAGES
from notchly.engine import Assistant, MAX_TOOL_ROUNDS, NotchClient, announces_without_acting


def capture_speech(assistant):
    """Troca a fala por uma lista com cada texto que seria falado."""
    spoken = []

    def play(source, interruptible=False, stop=None):
        stop = stop or threading.Event()
        spoken.append(" ".join(source.sentences(stop)) if hasattr(source, "sentences") else source)

    assistant.play_speech = play
    return spoken


class FakeStdin:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(data)

    def flush(self):
        pass

    def close(self):
        pass


MODERN_PW_PLAY = "--raw --media-role --properties --rate --channels --format"
PIPEWIRE_1_0_HELP = "      --media-role   Set media role\n  -P  --properties   Set node properties\n"


class FakeProcess:
    def __init__(self):
        self.stdin = FakeStdin()
        self.terminated = False

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminated = True


class ConversationTests(unittest.TestCase):
    def test_open_app_does_not_fake_cursor_activity(self):
        app = {"name": "Visual Studio Code", "path": "/usr/share/code/code.desktop", "id": "code"}
        with patch.object(actions, "find_app", return_value=app), \
             patch.object(actions, "have", return_value=True), \
             patch.object(actions, "launch"):
            result = actions.open_app("code")

        self.assertIn("Opened Visual Studio Code", result)

    def test_confirmed_terminal_command_runs_without_fake_cursor(self):
        actions.confirm = lambda _question: True
        actions.strings = {"confirm_run": "Run {command}?"}
        actions.allow_commands = True
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        try:
            with patch.object(actions.subprocess, "run", return_value=completed):
                result = actions.run_command("printf test", "test")
        finally:
            actions.confirm = None
            actions.strings = {}
            actions.allow_commands = True

        self.assertIn("Exit code 0", result)

    def test_screenshot_tool_result_attaches_image_for_ollama_vision(self):
        assistant = object.__new__(Assistant)
        with tempfile.TemporaryDirectory() as directory:
            screenshot = Path(directory) / "screen.png"
            screenshot.write_bytes(b"png image bytes")

            message = assistant.tool_result_message("take_screenshot", {
                "message": "Screenshot captured.", "image_path": str(screenshot),
            })

        self.assertEqual(message["role"], "tool")
        self.assertEqual(message["content"], "Screenshot captured.")
        self.assertEqual(base64.b64decode(message["images"][0]), b"png image bytes")

    def test_activation_chime_is_soft_and_gentle(self):
        with patch.object(audio, "play") as play:
            audio.beep()

        samples, rate = play.call_args.args
        self.assertEqual(rate, audio.RATE)
        self.assertAlmostEqual(len(samples) / rate, 0.38, places=2)
        self.assertLess(float(np.max(np.abs(samples))), 0.08)

    def test_audio_play_stops_when_interrupted(self):
        process = FakeProcess()
        stop = threading.Event()
        stop.set()
        with patch.object(audio.shutil, "which", return_value="pw-play"), \
             patch.object(audio, "pw_play_help", return_value=MODERN_PW_PLAY), \
             patch.object(audio.subprocess, "Popen", return_value=process) as popen:
            completed = audio.play(np.ones(1600, dtype=np.float32), 16000, stop_event=stop)
        self.assertFalse(completed)
        popen.assert_not_called()
        self.assertEqual(process.stdin.writes, [])

    def test_audio_stream_stops_mid_answer(self):
        process = FakeProcess()
        stop = threading.Event()

        def chunks():
            yield np.ones(1600, dtype=np.float32)
            stop.set()
            yield np.ones(1600, dtype=np.float32)

        with patch.object(audio.shutil, "which", return_value="pw-play"), \
             patch.object(audio, "pw_play_help", return_value=MODERN_PW_PLAY), \
             patch.object(audio.subprocess, "Popen", return_value=process) as popen:
            completed = audio.play_stream(chunks(), 16000, stop_event=stop)
        self.assertFalse(completed)
        popen.assert_called_once()
        self.assertTrue(process.terminated)
        self.assertEqual(len(process.stdin.writes), 2)

    def test_audio_stream_uses_one_player_for_all_sentences(self):
        process = FakeProcess()
        with patch.object(audio.shutil, "which", return_value="pw-play"), \
             patch.object(audio, "pw_play_help", return_value=MODERN_PW_PLAY), \
             patch.object(audio.subprocess, "Popen", return_value=process) as popen:
            completed = audio.play_stream(
                [np.zeros(800, dtype=np.float32), np.ones(800, dtype=np.float32)], 16000)
        self.assertTrue(completed)
        popen.assert_called_once()
        self.assertEqual(len(process.stdin.writes), 2)

    def test_old_pipewire_plays_raw_without_raw_flag(self):
        process = FakeProcess()
        with patch.object(audio.shutil, "which", return_value="pw-play"), \
             patch.object(audio, "pw_play_help", return_value=PIPEWIRE_1_0_HELP), \
             patch.object(audio.subprocess, "Popen", return_value=process) as popen:
            completed = audio.play(np.ones(800, dtype=np.float32), 16000)
        self.assertTrue(completed)
        cmd = popen.call_args.args[0]
        self.assertNotIn("--raw", cmd)
        self.assertEqual(cmd[cmd.index("--rate") + 1], "16000")
        self.assertEqual(cmd[cmd.index("--media-role") + 1], "Assistant")
        self.assertEqual(len(process.stdin.writes), 1)

    def test_pw_play_skips_options_this_version_does_not_know(self):
        with patch.object(audio, "pw_play_help", return_value="      --media-role   Set media role\n"):
            cmd = audio.pw_play_command(16000)
        self.assertNotIn("--raw", cmd)
        self.assertNotIn("-P", cmd)
        self.assertIn("--media-role", cmd)
        with patch.object(audio, "pw_play_help", return_value=""):
            self.assertIn("--raw", audio.pw_play_command(16000))   # sem --help: versão nova

    def test_voice_volume_scales_and_clips(self):
        process = FakeProcess()
        with patch.object(audio.shutil, "which", return_value="pw-play"), \
             patch.object(audio, "pw_play_help", return_value=MODERN_PW_PLAY), \
             patch.object(audio.subprocess, "Popen", return_value=process):
            audio.play(np.full(800, 0.8, dtype=np.float32), 16000,
                       volume=audio.voice_gain({"voice_volume": 150}))
        self.assertEqual(float(np.frombuffer(process.stdin.writes[0], dtype=np.float32).max()), 1.0)
        self.assertEqual(audio.voice_gain({"voice_volume": 50}), 0.5)
        self.assertEqual(audio.voice_gain({"voice_volume": 900}), 1.5)
        self.assertEqual(audio.voice_gain({"voice_volume": "x"}), 1.0)
        self.assertEqual(audio.voice_gain({}), 1.0)

    def test_wake_during_speech_sets_interruption(self):
        assistant = object.__new__(Assistant)
        assistant.interrupted = False
        assistant.mic = Mock()
        assistant.mic.get.return_value = np.zeros(1280, dtype=np.int16)
        assistant.detector = Mock()
        assistant.detector.feed.return_value = True
        stop = threading.Event()

        assistant._watch_wake_during_speech(stop)

        self.assertTrue(assistant.interrupted)
        self.assertTrue(stop.is_set())

    def test_activation_chime_is_soft_and_gentle(self):
        with patch.object(audio, "play") as play:
            audio.beep()

        samples, rate = play.call_args.args
        self.assertEqual(rate, audio.RATE)
        self.assertAlmostEqual(len(samples) / rate, 0.38, places=2)
        self.assertLess(float(np.max(np.abs(samples))), 0.08)

    def test_interruption_resumes_activation(self):
        assistant = object.__new__(Assistant)
        assistant.interrupted = True
        assistant.activation = Mock()
        assistant.notch = Mock()
        assistant.mic = Mock()
        assistant.detector = Mock()

        assistant.resume_after_interruption()

        self.assertFalse(assistant.interrupted)
        assistant.activation.assert_called_once_with()
        assistant.mic.clear.assert_called_once_with()
        assistant.detector.reset.assert_called_once_with()

    def test_tool_limit_still_requests_a_final_answer(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error",
                  "tool_limit": "Tente reformular."}
        assistant.notch = Mock()
        assistant.interrupted = False
        spoken = capture_speech(assistant)
        tool_message = {"tool_calls": [{"function": {"name": "test_tool", "arguments": {}}}]}
        assistant.chat = Mock(side_effect=[tool_message] * MAX_TOOL_ROUNDS +
                              [{"content": "Concluído."}])

        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("pesquise isso")

        self.assertEqual(assistant.chat.call_count, MAX_TOOL_ROUNDS + 1)
        self.assertFalse(assistant.chat.call_args.kwargs["enable_tools"])
        self.assertEqual(spoken, ["Concluído."])

    def test_tool_limit_speaks_fallback_when_final_answer_is_empty(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error",
                          "tool_limit": "Tente reformular."}
        assistant.notch = Mock()
        assistant.interrupted = False
        spoken = capture_speech(assistant)
        tool_message = {"tool_calls": [{"function": {"name": "test_tool", "arguments": {}}}]}
        assistant.chat = Mock(side_effect=[tool_message] * MAX_TOOL_ROUNDS + [{"content": ""}])

        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("pesquise isso")

        self.assertEqual(spoken, ["Tente reformular."])

    def make_streaming_assistant(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.interrupted = False
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error",
                          "tool_limit": "Tente reformular."}
        assistant.notch = Mock()
        return assistant

    def test_answer_is_spoken_while_ollama_streams(self):
        assistant = self.make_streaming_assistant()
        started = threading.Event()
        spoken = []

        def play(source, interruptible=False, stop=None):
            started.set()
            spoken.extend(source.sentences(stop))

        assistant.play_speech = play
        lines = [
            {"message": {"content": "Claro, já abri o navegador "}},
            {"message": {"content": "para você agora mesmo. "}},
            {"message": {"content": "Quer mais alguma coisa?"}},
            {"message": {"content": ""}, "done": True},
        ]
        seen_before_end = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def __iter__(self):
                for i, line in enumerate(lines):
                    if i == len(lines) - 1:
                        started.wait(1)
                        seen_before_end.append(started.is_set())
                    yield (json.dumps(line) + "\n").encode()

        with patch("notchly.engine.urlopen", return_value=Response()):
            assistant.ask("abre o navegador")

        self.assertEqual(seen_before_end, [True])
        self.assertEqual(spoken, ["Claro, já abri o navegador para você agora mesmo.",
                                  "Quer mais alguma coisa?"])
        self.assertEqual(assistant.conversation[-1]["content"],
                         "Claro, já abri o navegador para você agora mesmo. Quer mais alguma coisa?")

    def test_streamed_tool_calls_are_executed(self):
        assistant = self.make_streaming_assistant()
        spoken = capture_speech(assistant)
        rounds = [
            [{"message": {"content": "", "tool_calls": [
                {"function": {"name": "test_tool", "arguments": {"x": 1}}}]}, "done": True}],
            [{"message": {"content": "Pronto, feito."}, "done": True}],
        ]

        def fake_urlopen(request, timeout=None):
            body = json.loads(request.data)
            self.assertTrue(body["stream"])
            return io.BytesIO(b"".join((json.dumps(line) + "\n").encode() for line in rounds.pop(0)))

        with patch("notchly.engine.urlopen", side_effect=fake_urlopen), \
             patch.object(actions, "call", return_value="ok") as call:
            assistant.ask("faça algo")

        call.assert_called_once_with("test_tool", {"x": 1})
        self.assertEqual(spoken, ["Pronto, feito."])

    def test_sentence_feed_skips_code_and_markdown(self):
        feed = tts.SentenceFeed()
        for piece in ["Aqui está **o código** pedido. ", "```python\nprint('oi')\n", "```\n",
                      "Salvei em [main.py](https://x.y/main.py) agora."]:
            feed.add(piece)
        feed.close()
        self.assertEqual(list(feed.sentences(threading.Event())),
                         ["Aqui está o código pedido.", "Salvei em main.py agora."])

    def test_numbers_are_spelled_out_per_language(self):
        cases = {
            "pt": ("Custa R$ 49,90, 75% off, 28 °C às 14:30 de 07/12.",
                   "Custa quarenta e nove reais e noventa centavos, setenta e cinco por cento off, "
                   "vinte e oito graus Celsius às catorze e trinta de sete de dezembro."),
            "en": ("It costs $1,299.99 at 3:45 pm, 72°F.",
                   "It costs one thousand two hundred and ninety-nine dollars, ninety-nine cents "
                   "at three forty-five P M, seventy-two degrees Fahrenheit."),
            "es": ("Cuesta 49,90 €.", "Cuesta cuarenta y nueve euros con noventa céntimos."),
            "fr": ("Il fait -5 °C.", "Il fait moins cinq degrés Celsius."),
            "de": ("Es ist 14:30 Uhr.", "Es ist vierzehn Uhr dreißig."),
            "it": ("Sconto del 75%.", "Sconto del settantacinque per cento."),
        }
        for lang, (text, expected) in cases.items():
            self.assertEqual(textnorm.normalize(text, lang), expected)
        self.assertEqual(textnorm.normalize("o 1º dia, 21 horas, COVID-19", "pt"),
                         "o primeiro dia, vinte e uma horas, COVID-19")

    def test_web_search_returns_the_exact_result_url(self):
        page = b'<a class="result__a" href="https://example.com/channel">Canal</a>'
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = page

        with patch.object(actions, "urlopen", return_value=response):
            result = actions.web_search("canal de exemplo")

        self.assertIn("https://example.com/channel", result)

    def test_open_url_does_not_fake_cursor_activity(self):
        with patch.object(actions, "launch") as launch:
            result = actions.open_url("https://example.com")

        self.assertIn("Opened example.com", result)
        launch.assert_called_once_with(["xdg-open", "https://example.com"])

    def test_web_search_opens_query_in_requested_browser(self):
        page = b'<a class="result__a" href="https://example.com">Resultado</a>'
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = page

        with patch.object(actions, "open_url", return_value="Opened search in Brave.") as open_url, \
             patch.object(actions, "urlopen", return_value=response):
            result = actions.web_search("pesquisa sobre Notchly", open_browser=True, browser="Brave")

        open_url.assert_called_once_with(
            "https://duckduckgo.com/?q=pesquisa+sobre+Notchly", "Brave",
        )
        self.assertIn("Opened search in Brave", result)


class ProjectCreationTests(unittest.TestCase):
    def test_config_migrates_qwen_voice_to_default_voice(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_file = root / "config.json"
            config_file.write_text('{"language":"pt-BR","voice":"qwen3-voice-design"}')
            with patch.object(config, "CONFIG_FILE", config_file), \
                 patch.object(config, "CONFIG_DIR", root):
                loaded = config.load()

            self.assertEqual(loaded["voice"], "supertonic-F1")
            self.assertNotIn("qwen3-voice-design", config_file.read_text())

    def test_piper_voice_preview_uses_the_legacy_backend(self):
        class FakePiperVoice:
            config = SimpleNamespace(sample_rate=22050)

            def synthesize_wav(self, _text, writer):
                writer.setnchannels(1)
                writer.setsampwidth(2)
                writer.setframerate(22050)
                writer.writeframes(b"\0\0")

        with patch.object(config, "voice_ready", return_value=True), \
             patch.object(config, "voice_paths", return_value=(Path("voice.onnx"), Path("voice.json"))), \
             patch.dict(sys.modules, {"piper_tts": SimpleNamespace(
                 PiperVoice=SimpleNamespace(load=Mock(return_value=FakePiperVoice())))}), \
             patch.object(audio, "play_stream") as play_stream:
            play_stream.side_effect = lambda chunks, rate, **_: list(chunks)
            result = helper.preview_voice("pt_BR-faber-medium", "Teste", "pt-BR")

        self.assertEqual(result, {"ok": True})
        play_stream.assert_called_once()
        self.assertEqual(play_stream.call_args.args[1], 22050)

    def test_voice_falls_back_to_a_downloaded_voice(self):
        piper = SimpleNamespace(load=Mock(return_value=SimpleNamespace(
            config=SimpleNamespace(sample_rate=22050))))
        ready = lambda voice: voice["id"] == "pt_BR-cadu-medium"
        with patch.object(config, "voice_ready", side_effect=ready), \
             patch.dict(sys.modules, {"piper_tts": SimpleNamespace(PiperVoice=piper)}):
            voice = tts.load("supertonic-F1", "pt-BR")
        self.assertEqual(voice.id, "pt_BR-cadu-medium")

    def test_supertonic_voices_cover_every_language(self):
        for language in LANGUAGES.values():
            engines = {voice["engine"] for voice in language["voices"]}
            self.assertIn("supertonic", engines)
            self.assertEqual(language["voices"][0]["id"], "supertonic-F1")

    def test_sentences_are_split_for_streaming(self):
        text = "Oi! Claro. Abri o navegador para você agora mesmo. Quer mais alguma coisa sobre isso?"
        self.assertEqual(tts.split_sentences(text), [
            "Oi! Claro. Abri o navegador para você agora mesmo.",
            "Quer mais alguma coisa sobre isso?",
        ])
        long = "palavra, " * 80
        self.assertTrue(all(len(part) <= tts.MAX_SENTENCE_CHARS + 1 for part in tts.split_sentences(long)))

    def test_stream_synthesizes_sentences_in_order_with_gaps(self):
        class FakeVoice:
            sample_rate = 100

            def synthesize(self, text):
                return np.full(10, len(text), dtype=np.float32)

        stop = threading.Event()
        parts = list(tts.stream(FakeVoice(), "Primeira frase bem comprida aqui. Segunda frase também comprida.", stop))
        self.assertEqual([len(p) for p in parts], [10, int(100 * tts.SENTENCE_GAP), 10])
        self.assertEqual(parts[0][0], len("Primeira frase bem comprida aqui."))

    def test_audio_play_reports_chunk_levels(self):
        process = FakeProcess()
        levels = []
        with patch.object(audio.shutil, "which", return_value="pw-play"), \
             patch.object(audio, "pw_play_help", return_value=MODERN_PW_PLAY), \
             patch.object(audio.subprocess, "Popen", return_value=process):
            completed = audio.play(np.ones(1600, dtype=np.float32), 16000, on_chunk=levels.append)

        self.assertTrue(completed)
        self.assertEqual(len(levels), 2)
        self.assertTrue(all(level == 1.0 for level in levels))

    def test_notch_cursor_sends_visual_event_only(self):
        client = object.__new__(NotchClient)
        client.send = Mock()
        client.name = "Sofia"

        client.cursor(0.25, 0.4, "type")

        client.send.assert_called_once_with(cursor={
            "x": 0.25, "y": 0.4, "action": "type", "name": "Sofia",
        })

    def test_creates_project_files_after_asking_for_location(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(actions, "confirm", return_value=True), \
                 patch.object(actions, "ask_directory", return_value=directory) as ask, \
                 patch.object(actions, "strings", {
                     "project_location": "Onde?", "confirm_project": "Criar {name} em {path}?",
                 }):
                result = actions.create_project("demo", [
                    {"path": "src/main.py", "content": "print('hello')\n"},
                    {"path": "README.md", "content": "# Demo\n"},
                ])

            project = Path(directory) / "demo"
            self.assertEqual((project / "src/main.py").read_text(), "print('hello')\n")
            self.assertEqual((project / "README.md").read_text(), "# Demo\n")
            self.assertIn(str(project), result)
            ask.assert_called_once_with("Onde?")

    def test_rejects_path_traversal_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(actions, "confirm", return_value=True), \
                 patch.object(actions, "strings", {"confirm_project": "Create {path}?"}):
                result = actions.create_project("demo", [
                    {"path": "../outside.txt", "content": "not allowed"},
                ], parent_directory=directory)

            self.assertIn("Unsafe project file path", result)
            self.assertFalse((Path(directory).parent / "outside.txt").exists())

    def test_rejects_conflicting_file_paths_before_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            result = actions.create_project("demo", [
                {"path": "src", "content": "file"},
                {"path": "src/main.py", "content": "nested file"},
            ], parent_directory=directory)

            self.assertIn("Conflicting project file paths", result)
            self.assertFalse((Path(directory) / "demo").exists())

    def test_opens_created_project_in_requested_code_editor(self):
        with tempfile.TemporaryDirectory() as directory:
            def which(command):
                return "/usr/bin/code" if command == "code" else None

            with patch.object(actions, "confirm", return_value=True), \
                 patch.object(actions, "strings", {"confirm_project": "Create {path}?"}), \
                 patch.object(actions.shutil, "which", side_effect=which), \
                 patch.object(actions, "launch") as launch:
                result = actions.create_project("demo", [
                    {"path": "main.py", "content": "print('hello')\n"},
                ], parent_directory=directory, open_in_editor=True)

            launch.assert_called_once_with(["/usr/bin/code", str(Path(directory) / "demo")])
            self.assertIn("Created project at", result)
            self.assertIn("main.py", result)

    def test_updates_existing_project_file_after_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "demo"
            project.mkdir()
            source = project / "main.py"
            source.write_text("print('old')\n")
            with patch.object(actions, "confirm", return_value=True) as confirm, \
                 patch.object(actions, "strings", {
                     "confirm_edit": "Update {files} in {path}?",
                 }):
                result = actions.edit_project_files(str(project), [
                    {"path": "main.py", "content": "print('new')\n"},
                ])

            self.assertEqual(source.read_text(), "print('new')\n")
            self.assertIn("Updated project files in", result)
            confirm.assert_called_once()


if __name__ == "__main__":
    unittest.main()

class FakeDesktop:
    """Imita vdesk.VirtualDesktop registrando as chamadas."""

    def __init__(self):
        self.calls = []
        self.frame = b"png"   # conteúdo da "tela"; mude para simular que algo aconteceu

    def screenshot(self, path):
        self.calls.append(("screenshot", ()))
        Path(path).write_bytes(self.frame)
        return 1600, 900

    def __getattr__(self, name):
        if name in ("move", "click", "drag", "scroll", "type", "key", "launch"):
            return lambda *args: self.calls.append((name, args))
        raise AttributeError(name)


class ActionDetailTests(unittest.TestCase):
    def test_describes_the_exact_action(self):
        d = actions.describe
        self.assertEqual(d("run_command", {"command": "ls   -la ~"}), "$ ls -la ~")
        self.assertEqual(d("run_command", '{"command": "df -h"}'), "$ df -h")
        self.assertEqual(d("computer", {"action": "click", "x": 512, "y": 300}), "click (512, 300)")
        self.assertEqual(d("computer", {"action": "type", "text": "olá"}), 'type "olá"')
        self.assertEqual(d("computer", {"action": "key", "keys": "ctrl+l"}), "key ctrl+l")
        self.assertEqual(d("open_url", {"url": "https://a.b"}), "open_url https://a.b")
        self.assertEqual(d("web_search", {"query": "tempo"}), 'web_search "tempo"')
        self.assertEqual(d("lock_screen", {}), "lock_screen")
        self.assertTrue(d("run_command", {"command": "x" * 300}).endswith("…"))
        self.assertLessEqual(len(d("run_command", {"command": "x" * 300})), actions.DETAIL_CHARS)

    def test_notch_shows_action_and_clears_it(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error", "tool_limit": "x"}
        assistant.notch = Mock()
        assistant.interrupted = False
        spoken = capture_speech(assistant)
        assistant.chat = Mock(side_effect=[
            {"tool_calls": [{"function": {"name": "run_command", "arguments": {"command": "uptime"}}}]},
            {"content": "Feito."}])
        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("quanto tempo ligado?")
        self.assertEqual(spoken, ["Feito."])
        details = [c.args[0] for c in assistant.notch.detail.call_args_list]
        self.assertIn("$ uptime", details)
        self.assertEqual(details[-1], "")


class TaskBehaviourTests(unittest.TestCase):
    """Problemas vistos num teste real: abas demais, páginas erradas, frases repetidas."""

    def setUp(self):
        actions.reset_task()

    def fake_page(self, page):
        response = Mock()
        response.read.return_value = page.encode()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        return patch.object(actions, "urlopen", return_value=response)

    RESULTS = ('<a class="result__a" href="https://duckduckgo.com/y.js?ad_domain=loja.com">Anúncio</a>'
               '<a class="result__snippet">compre</a>'
               '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fkabum.com.br%2Frtx">RTX 4070</a>'
               '<a class="result__snippet">R$ 4.399</a>')

    def test_search_opens_the_users_browser_only_once_per_request(self):
        with self.fake_page(self.RESULTS), patch.object(actions, "launch") as launch:
            first = actions.web_search("rtx 4070", open_browser=True)
            second = actions.web_search("rtx 4070 preço", open_browser=True)
            actions.reset_task()
            actions.web_search("outra coisa", open_browser=True)
        self.assertEqual(launch.call_count, 2)
        self.assertIn("user's screen", first)
        self.assertIn("already shown", second)

    def test_search_skips_ads(self):
        with self.fake_page(self.RESULTS):
            result = actions.web_search("rtx 4070")
        self.assertNotIn("y.js", result)
        self.assertIn("1. RTX 4070 — https://kabum.com.br/rtx", result)

    def test_bot_check_is_reported_not_bypassed(self):
        page = '<img src="anomaly/images/challenge/x.jpg"><script src="anomaly.js"></script>'
        with self.fake_page(page), patch.object(actions, "desktop", FakeDesktop()), \
                patch.object(actions, "allow_computer", True):
            result = actions.web_search("rtx 4070")
        self.assertIn("human verification", result)
        self.assertIn("computer action=open_url", result)

    def test_open_url_on_the_users_screen_says_the_model_cannot_read_it(self):
        with patch.object(actions, "launch"):
            self.assertIn("cannot see or read", actions.open_url("kabum.com.br"))

    def test_virtual_open_url_needs_an_address(self):
        with patch.object(actions, "desktop", FakeDesktop()), patch.object(actions, "allow_computer", True):
            result = actions.computer("open_url", name="Brave")
        self.assertIn("url is required", result)

    def test_repeated_sentences_are_not_spoken_twice(self):
        said = []
        feed = tts.SentenceFeed(said)
        feed.add("Vou pesquisar os preços da RTX 4070 agora. ")
        feed.add("Vou pesquisar os preços da RTX 4070 agora mesmo. ")
        feed.add("Encontrei três lojas com bons preços. ")
        feed.close()
        self.assertEqual(list(feed.sentences(threading.Event())),
                         ["Vou pesquisar os preços da RTX 4070 agora.", "Encontrei três lojas com bons preços."])

    def test_only_first_narration_and_final_answer_are_spoken(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error", "tool_limit": "x"}
        assistant.notch = Mock()
        assistant.interrupted = False
        spoken = capture_speech(assistant)
        call = {"function": {"name": "test_tool", "arguments": {}}}
        rounds = iter([
            ("Vou pesquisar os preços da placa para você. ", [call]),
            ("Agora vou abrir o site da loja para comparar. ", [call]),
            ("Vou pesquisar os preços da placa para você. ", [call]),
            ("A mais barata custa quatro mil reais. ", []),
        ])

        def chat(messages, enable_tools=True, on_text=None):
            text, calls = next(rounds)
            on_text(text)
            return {"role": "assistant", "content": text, "tool_calls": calls}

        assistant.chat = chat
        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("pesquise a placa")
        self.assertEqual(spoken, ["Vou pesquisar os preços da placa para você.",
                                  "A mais barata custa quatro mil reais."])


def bare_assistant():
    assistant = object.__new__(Assistant)
    assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
    assistant.lang = {"prompt_name": "Portuguese"}
    assistant.name = "Test"
    assistant.conversation = []
    assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error", "tool_limit": "x"}
    assistant.notch = Mock()
    assistant.interrupted = False
    return assistant


class KeepWorkingTests(unittest.TestCase):
    """A IA dizia "Vou abrir o LibreOffice Calc:" e parava no meio da tarefa."""

    def test_detects_announcements_in_several_languages(self):
        for text in ["Vou abrir o LibreOffice Calc para acessar a planilha:",
                     "Encontrei os preços. Agora vou salvar a planilha.",
                     "Let me open the spreadsheet.", "Voy a buscar los precios.", "Je vais ouvrir le fichier."]:
            self.assertTrue(announces_without_acting(text), text)
        for text in ["A planilha foi salva em Downloads com dez anúncios.",
                     "Pronto, adicionei os links. Quer mais alguma coisa?", ""]:
            self.assertFalse(announces_without_acting(text), text)

    def test_announcing_gets_a_nudge_to_keep_working(self):
        assistant = bare_assistant()
        spoken = capture_speech(assistant)
        call = {"function": {"name": "test_tool", "arguments": {}}}
        replies = iter([
            {"content": "Vou abrir a planilha:"},
            {"content": "", "tool_calls": [call]},
            {"content": "Pronto, a planilha foi atualizada."}])
        seen = []

        def chat(messages, enable_tools=True, on_text=None):
            seen.append(dict(messages[-1]))
            return next(replies)

        assistant.chat = chat
        with patch.object(actions, "call", return_value="ok") as tool:
            assistant.ask("complementa a planilha")
        tool.assert_called_once()
        nudge = seen[1]
        self.assertEqual(nudge["role"], "user")
        self.assertIn("do it now", nudge["content"])
        self.assertEqual(spoken[-1], "Pronto, a planilha foi atualizada.")

    def test_nudges_are_limited(self):
        assistant = bare_assistant()
        capture_speech(assistant)
        assistant.chat = Mock(side_effect=[{"content": "Vou abrir a planilha:"}] * 3)
        assistant.ask("complementa a planilha")
        self.assertEqual(assistant.chat.call_count, 3)

    def test_step_limit_asks_for_an_honest_summary(self):
        assistant = bare_assistant()
        capture_speech(assistant)
        tool_message = {"tool_calls": [{"function": {"name": "test_tool", "arguments": {}}}]}
        assistant.chat = Mock(side_effect=[tool_message] * MAX_TOOL_ROUNDS + [{"content": "Fiz metade."}])
        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("faz tudo")
        last = assistant.chat.call_args.args[0][-1]
        self.assertIn("Step limit reached", last["content"])

    def test_history_keeps_the_steps_for_continue(self):
        assistant = bare_assistant()
        capture_speech(assistant)
        assistant.chat = Mock(side_effect=[
            {"tool_calls": [{"function": {"name": "web_search", "arguments": {"query": "rx 9070 xt"}}}]},
            {"content": "Achei os preços."}])
        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("pesquisa a 9070")
        self.assertIn('web_search "rx 9070 xt"', assistant.conversation[-1]["content"])


class FileToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve()
        (self.home / "Downloads").mkdir()
        (self.home / ".ssh").mkdir()
        (self.home / ".ssh" / "id_rsa").write_text("SECRET")
        self.csv = self.home / "Downloads" / "placas.csv"
        self.csv.write_text("Modelo,Preço\nRTX 4070,4399\n")
        dirs = {"DOWNLOAD": self.home / "Downloads", "DOCUMENTS": self.home / "Documents",
                "DESKTOP": self.home / "Desktop"}
        self.patches = [patch.object(actions, "HOME", self.home),
                        patch.object(actions, "xdg_user_dir", side_effect=lambda kind: dirs[kind]),
                        patch.object(actions, "confirm", return_value=True),
                        patch.object(actions, "strings", {"confirm_edit": "Salvar {files} em {path}?"})]
        for item in self.patches:
            item.start()
        actions.reset_task()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def test_reads_a_spoken_path_or_just_the_name(self):
        for path in ["downloads/placas.csv", "/downloads/placas.csv", "~/Downloads/placas.csv", "placas.csv"]:
            self.assertIn("RTX 4070,4399", actions.read_file(path), path)

    def test_refuses_secrets_outside_home_binaries_and_huge_files(self):
        (self.home / "Downloads" / "atalho.csv").symlink_to(self.home / ".ssh" / "id_rsa")
        (self.home / "Downloads" / "foto.png").write_bytes(b"\x89PNG\0\0data")
        (self.home / "Downloads" / "enorme.csv").write_bytes(b"a" * (actions.READ_MAX_BYTES + 1))
        self.assertIn("hidden", actions.read_file("~/.ssh/id_rsa"))
        self.assertIn("hidden", actions.read_file("Downloads/atalho.csv"))
        self.assertIn("outside", actions.read_file("/etc/passwd"))
        self.assertIn("not a text file", actions.read_file("Downloads/foto.png"))
        self.assertIn("too large", actions.read_file("Downloads/enorme.csv"))
        self.assertNotIn("SECRET", actions.read_file("Downloads/atalho.csv"))

    def test_writes_text_files_after_confirmation(self):
        result = actions.write_file("downloads/placas.csv", "Modelo,Preço,Link\nRTX 4070,4399,https://x\n")
        self.assertIn("Updated", result)
        self.assertIn("Link", self.csv.read_text())
        actions.confirm.assert_called_once()
        self.assertIn("Only text files", actions.write_file("Downloads/x.sh", "rm -rf ~"))
        self.assertIn("hidden", actions.write_file("~/.bashrc.txt/../.bashrc", "x"))

    def test_spreadsheet_with_unquoted_commas_gets_a_warning(self):
        bad = actions.write_file("Downloads/placas.csv", "Modelo,Preço\nRTX 4070,R$ 4.399,90\n")
        good = actions.write_file("Downloads/placas.csv", 'Modelo,Preço\nRTX 4070,"R$ 4.399,90"\n')
        self.assertIn("double quotes", bad)
        self.assertNotIn("Warning", good)

    def test_declined_write_changes_nothing(self):
        actions.confirm.return_value = False
        self.assertIn("did not confirm", actions.write_file("Downloads/placas.csv", "nada"))
        self.assertIn("RTX 4070", self.csv.read_text())

    def test_repeated_calls_are_not_redone_but_writes_refresh_reads(self):
        first = actions.call("read_file", {"path": "Downloads/placas.csv"})
        self.assertIn("already made this exact call", actions.call("read_file", {"path": "Downloads/placas.csv"}))
        actions.call("write_file", {"path": "Downloads/placas.csv", "content": "novo\n"})
        again = actions.call("read_file", {"path": "Downloads/placas.csv"})
        self.assertNotEqual(first, again)
        self.assertIn("novo", again)

    def test_repeated_search_does_not_hit_the_network_again(self):
        response = Mock()
        response.read.return_value = b'<a class="result__a" href="https://a.com">A</a><a class="result__snippet">s</a>'
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch.object(actions, "urlopen", return_value=response) as urlopen:
            actions.call("web_search", {"query": "rtx 4070"})
            actions.call("web_search", {"query": "rtx 4070"})
        urlopen.assert_called_once()


class VirtualDesktopClientTests(unittest.TestCase):
    def test_closed_window_is_an_error_not_a_crash(self):
        from notchly import vdesk
        client = vdesk.VirtualDesktopClient()

        def dying_child():
            # Simula o processo filho morrendo (janela da área virtual fechada)
            client.proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline()"],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        with patch.object(client, "_spawn", side_effect=dying_child):
            with self.assertRaises(vdesk.VirtualDesktopError):
                client.click(1)
            self.assertIsNone(client.proc)
            with self.assertRaises(vdesk.VirtualDesktopError):
                client.key("a")   # recria o processo na próxima ação
            client.stop()

    def test_results_and_errors_come_back_from_the_child(self):
        from notchly import vdesk
        client = vdesk.VirtualDesktopClient()
        script = ("import json, sys\n"
                  "for line in sys.stdin:\n"
                  "    r = json.loads(line)\n"
                  "    out = {'ok': True, 'result': [1600, 900]} if r['method'] == 'screenshot' else {'ok': False, 'error': 'boom'}\n"
                  "    print(json.dumps(out), flush=True)\n")

        def child():
            client.proc = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, text=True, bufsize=1)

        with patch.object(client, "_spawn", side_effect=child):
            width, height = client.screenshot(Path("/tmp/x.png"))
            self.assertEqual((width, height), (1600, 900))
            with self.assertRaisesRegex(vdesk.VirtualDesktopError, "boom"):
                client.click(1)
            client.stop()
        self.assertIsNone(client.proc)


class ComputerControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.desktop = FakeDesktop()
        self.patches = [
            patch.object(actions, "desktop", self.desktop),
            patch.object(actions, "TMP", Path(self.tmp.name)),
            patch.object(actions, "allow_computer", True),
            patch.dict(actions.SCREEN, {"width": 0, "height": 0, "x": None, "y": None}),
            patch.object(actions, "CURSOR_LEAD", 0),
            patch.object(actions, "SETTLE", 0),
            patch.object(actions.time, "sleep"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def names(self):
        return [name for name, _ in self.desktop.calls]

    def test_screenshot_explains_coordinate_system(self):
        result = actions.computer("screenshot")
        self.assertTrue(Path(result["image_path"]).is_file())
        self.assertIn("0 to 1000", result["message"])

    def test_click_without_screenshot_only_looks_first(self):
        result = actions.computer("click", x=500, y=500)
        self.assertEqual(self.names(), ["screenshot"])
        self.assertIn("Look at this screenshot first", result["message"])

    def test_click_maps_normalized_point_to_virtual_pixels(self):
        actions.computer("screenshot")
        result = actions.computer("click", x=500, y=1000)
        self.assertIn(("move", (800, 899)), self.desktop.calls)
        self.assertIn(("click", (800, 899, "left", 1)), self.desktop.calls)
        self.assertEqual(self.names()[-1], "screenshot")
        self.assertIn("image_path", result)

    def test_double_and_right_click(self):
        actions.computer("screenshot")
        actions.computer("double_click", x=0, y=0)
        actions.computer("right_click", x=1000, y=0)
        clicks = [args for name, args in self.desktop.calls if name == "click"]
        self.assertEqual(clicks, [(0, 0, "left", 2), (1599, 0, "right", 1)])

    def test_dangerous_key_needs_voice_confirmation(self):
        actions.computer("screenshot")
        with patch.object(actions, "confirm", return_value=False) as confirm, \
             patch.object(actions, "strings", {"confirm_key": "Press {keys}?"}):
            result = actions.computer("key", keys="Alt + F4")
        confirm.assert_called_once_with("Press alt+f4?")
        self.assertIn("did not confirm", result)
        self.assertNotIn("key", self.names())

    def test_typing_and_shortcuts_reach_the_virtual_desktop(self):
        actions.computer("screenshot")
        actions.computer("type", text="olá, mundo")
        actions.computer("key", keys="ctrl+l")
        sent = [(name, args) for name, args in self.desktop.calls if name in ("type", "key")]
        self.assertEqual(sent, [("type", ("olá, mundo",)), ("key", ("ctrl+l",))])

    def test_open_url_launches_browser_with_isolated_profile(self):
        with tempfile.TemporaryDirectory() as profiles, tempfile.NamedTemporaryFile(
                "w", suffix=".desktop", delete=False) as entry:
            entry.write("[Desktop Entry]\nName=Brave\nExec=/usr/bin/brave-browser-stable %U\n")
            entry.flush()
            app = {"id": "brave-browser", "name": "Brave", "path": entry.name}
            with patch.object(actions, "list_apps", return_value={"brave-browser": app}), \
                 patch.object(actions, "default_browser", return_value="brave-browser"), \
                 patch("notchly.vdesk.PROFILE_DIR", Path(profiles)):
                result = actions.computer("open_url", url="example.com")
            os.unlink(entry.name)
        argv = next(args[0] for name, args in self.desktop.calls if name == "launch")
        self.assertEqual(argv[0], "/usr/bin/brave-browser-stable")
        self.assertIn(f"--user-data-dir={Path(profiles) / 'brave-browser'}", argv)
        self.assertEqual(argv[-1], "https://example.com")
        self.assertIn("Opened Brave at https://example.com", result["message"])

    def test_repeated_identical_action_is_stopped(self):
        actions.RECENT.clear()
        actions.computer("screenshot")
        results = [actions.computer("click", x=10, y=10) for _ in range(3)]
        self.assertIn("image_path", results[1])
        self.assertIn("try something different", results[2])
        self.assertEqual(len([n for n in self.names() if n == "click"]), 2)

    def test_repeating_is_fine_while_the_screen_changes(self):
        actions.reset_task()
        actions.computer("screenshot")
        results = []
        for i in range(4):
            self.desktop.frame = f"page {i}".encode()   # cada rolagem mostra conteúdo novo
            results.append(actions.computer("scroll", direction="down"))
        self.assertTrue(all("image_path" in r for r in results))
        self.assertEqual(len([n for n in self.names() if n == "scroll"]), 4)

    def test_new_request_forgets_old_repeats(self):
        actions.reset_task()
        actions.computer("click", x=10, y=10)
        actions.computer("click", x=10, y=10)
        actions.reset_task()
        self.assertIn("image_path", actions.computer("click", x=10, y=10))

    def test_garbled_action_name_still_works(self):
        actions.computer("screenshot")
        self.assertIn("image_path", actions.computer("open_app>", name="kate"))

    def test_disabled_or_unavailable_desktop_is_reported(self):
        with patch.object(actions, "allow_computer", False):
            self.assertIn("disabled", actions.computer("screenshot"))
        with patch.object(actions, "desktop", None):
            self.assertIn("not available", actions.computer("screenshot"))
            self.assertNotIn("computer", [t["function"]["name"] for t in actions.tools()])

    def test_only_latest_screenshot_stays_in_context(self):
        from notchly.engine import drop_old_images
        messages = [{"role": "tool", "content": "a", "images": ["x"]},
                    {"role": "tool", "content": "b", "images": ["y"]}]
        drop_old_images(messages)
        self.assertFalse(any("images" in m for m in messages))

    def test_screen_tasks_get_more_tool_rounds(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.interrupted = False
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error",
                          "tool_limit": "Limite."}
        assistant.notch = Mock()
        spoken = capture_speech(assistant)
        step = {"tool_calls": [{"function": {"name": "computer", "arguments": {"action": "screenshot"}}}]}
        assistant.chat = Mock(side_effect=[step] * 8 + [{"content": "Feito."}])
        assistant.run_computer_action = Mock(return_value={"message": "ok", "image_path": ""})

        assistant.ask("pesquise isso no navegador")

        self.assertEqual(assistant.run_computer_action.call_count, 8)
        self.assertEqual(spoken, ["Feito."])


class VirtualDesktopHelperTests(unittest.TestCase):
    def test_keysyms(self):
        from notchly import vdesk
        self.assertEqual(vdesk.key_keysym("Ctrl"), 0xffe3)
        self.assertEqual(vdesk.key_keysym("enter"), 0xff0d)
        self.assertEqual(vdesk.key_keysym("F5"), 0xffc2)
        self.assertEqual(vdesk.key_keysym("L"), ord("l"))
        self.assertEqual(vdesk.char_keysym("ã"), 0xe3)
        self.assertEqual(vdesk.char_keysym("€"), 0x01000000 + 0x20ac)

    def test_png_writer_produces_valid_file(self):
        from notchly import vdesk
        import zlib as _zlib
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x.png"
            vdesk.write_png(path, np.full((2, 3, 3), 200, dtype=np.uint8))
            data = path.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        idat = data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8]
        self.assertEqual(len(_zlib.decompress(idat)), 2 * (1 + 3 * 3))

    def test_browser_profiles_are_isolated(self):
        from notchly import vdesk
        with tempfile.TemporaryDirectory() as profiles, patch.object(vdesk, "PROFILE_DIR", Path(profiles)):
            firefox = vdesk.isolated_args(["firefox"], "firefox")
            chrome = vdesk.isolated_args(["/usr/bin/google-chrome"], "chrome")
        self.assertEqual(firefox[1:], ["--profile", str(Path(profiles) / "firefox"), "--no-remote"])
        self.assertIn("--ozone-platform=x11", chrome)

    def test_xauthority_entry_format(self):
        from notchly import vdesk
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "auth"
            vdesk.write_xauthority(path, 71, b"\x01" * 16)
            data = path.read_bytes()
            mode = path.stat().st_mode & 0o777
        self.assertEqual(data[:2], b"\xff\xff")
        self.assertIn(b"71", data)
        self.assertIn(b"MIT-MAGIC-COOKIE-1", data)
        self.assertEqual(mode, 0o600)
