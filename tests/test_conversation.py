import base64
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notchly import actions, audio, config, helper
from notchly.engine import Assistant, MAX_TOOL_ROUNDS, NotchClient


class FakeStdin:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(data)

    def flush(self):
        pass

    def close(self):
        pass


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
    def test_open_app_emits_cursor_activity_for_code_editor(self):
        app = {"name": "Visual Studio Code", "path": "/usr/share/code/code.desktop", "id": "code"}
        with patch.object(actions, "find_app", return_value=app), \
             patch.object(actions, "have", return_value=True), \
             patch.object(actions, "launch"), \
             patch.object(actions, "cursor") as cursor:
            result = actions.open_app("code")

        self.assertIn("Opened Visual Studio Code", result)
        self.assertEqual([call.args for call in cursor.call_args_list], [
            (0.72, 0.14, "move"), (0.72, 0.14, "click"), (0.72, 0.14, "hide"),
        ])

    def test_confirmed_terminal_command_emits_visual_typing(self):
        actions.confirm = lambda _question: True
        actions.strings = {"confirm_run": "Run {command}?"}
        actions.allow_commands = True
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        try:
            with patch.object(actions.subprocess, "run", return_value=completed), \
                 patch.object(actions, "cursor") as cursor:
                result = actions.run_command("printf test", "test")
        finally:
            actions.confirm = None
            actions.strings = {}
            actions.allow_commands = True

        self.assertIn("Exit code 0", result)
        self.assertEqual([call.args[2] for call in cursor.call_args_list],
                         ["move", "click", "type", "hide"])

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
             patch.object(audio.subprocess, "Popen", return_value=process):
            completed = audio.play(np.ones(1600, dtype=np.float32), 16000, stop_event=stop)
        self.assertFalse(completed)
        self.assertTrue(process.terminated)
        self.assertEqual(process.stdin.writes, [])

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
        assistant.speak = Mock()
        tool_message = {"tool_calls": [{"function": {"name": "test_tool", "arguments": {}}}]}
        assistant.chat = Mock(side_effect=[tool_message] * MAX_TOOL_ROUNDS +
                              [{"content": "Concluído."}])

        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("pesquise isso")

        self.assertEqual(assistant.chat.call_count, MAX_TOOL_ROUNDS + 1)
        self.assertFalse(assistant.chat.call_args.kwargs["enable_tools"])
        assistant.speak.assert_called_once_with("Concluído.", interruptible=True)

    def test_tool_limit_speaks_fallback_when_final_answer_is_empty(self):
        assistant = object.__new__(Assistant)
        assistant.cfg = {"ollama_model": "test", "ollama_url": "http://localhost"}
        assistant.lang = {"prompt_name": "Portuguese"}
        assistant.name = "Test"
        assistant.conversation = []
        assistant.text = {"thinking": "thinking", "actions": {}, "llm_error": "error",
                          "tool_limit": "Tente reformular."}
        assistant.notch = Mock()
        assistant.speak = Mock()
        tool_message = {"tool_calls": [{"function": {"name": "test_tool", "arguments": {}}}]}
        assistant.chat = Mock(side_effect=[tool_message] * MAX_TOOL_ROUNDS + [{"content": ""}])

        with patch.object(actions, "call", return_value="ok"):
            assistant.ask("pesquise isso")

        assistant.speak.assert_called_once_with("Tente reformular.", interruptible=True)

    def test_web_search_returns_the_exact_result_url(self):
        page = b'<a class="result__a" href="https://example.com/channel">Canal</a>'
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = page

        with patch.object(actions, "urlopen", return_value=response):
            result = actions.web_search("canal de exemplo")

        self.assertIn("https://example.com/channel", result)

    def test_open_url_animates_cursor_while_opening_site(self):
        with patch.object(actions, "cursor") as cursor, patch.object(actions, "launch") as launch:
            result = actions.open_url("https://example.com")

        self.assertIn("Opened example.com", result)
        self.assertEqual([call.args[2] for call in cursor.call_args_list],
                         ["move", "click", "type", "hide"])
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
    def test_config_migrates_qwen_voice_to_piper(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_file = root / "config.json"
            config_file.write_text('{"language":"pt-BR","voice":"qwen3-voice-design"}')
            with patch.object(config, "CONFIG_FILE", config_file), \
                 patch.object(config, "CONFIG_DIR", root):
                loaded = config.load()

            self.assertEqual(loaded["voice"], "pt_BR-faber-medium")
            self.assertNotIn("qwen3-voice-design", config_file.read_text())

    def test_piper_voice_preview_uses_the_legacy_backend(self):
        class FakePiperVoice:
            def synthesize_wav(self, _text, writer):
                writer.setnchannels(1)
                writer.setsampwidth(2)
                writer.setframerate(22050)
                writer.writeframes(b"\0\0")

        with patch.object(config, "voice_paths", return_value=(Path("voice.onnx"), Path("voice.json"))), \
             patch.dict(sys.modules, {"piper_tts": SimpleNamespace(
                 PiperVoice=SimpleNamespace(load=Mock(return_value=FakePiperVoice())))}), \
             patch.object(audio, "play") as play:
            result = helper.preview_voice("pt_BR-faber-medium", "Teste", "pt-BR")

        self.assertEqual(result, {"ok": True})
        play.assert_called_once()

    def test_audio_play_reports_chunk_levels(self):
        process = FakeProcess()
        levels = []
        with patch.object(audio.shutil, "which", return_value="pw-play"), \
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
                 }), patch.object(actions, "cursor") as cursor:
                result = actions.create_project("demo", [
                    {"path": "src/main.py", "content": "print('hello')\n"},
                    {"path": "README.md", "content": "# Demo\n"},
                ])

            project = Path(directory) / "demo"
            self.assertEqual((project / "src/main.py").read_text(), "print('hello')\n")
            self.assertEqual((project / "README.md").read_text(), "# Demo\n")
            self.assertIn(str(project), result)
            ask.assert_called_once_with("Onde?")
            self.assertEqual(cursor.call_args_list[-1].args, (0.72, 0.78, "hide"))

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
                 }), patch.object(actions, "cursor") as cursor:
                result = actions.edit_project_files(str(project), [
                    {"path": "main.py", "content": "print('new')\n"},
                ])

            self.assertEqual(source.read_text(), "print('new')\n")
            self.assertIn("Updated project files in", result)
            confirm.assert_called_once()
            self.assertEqual(cursor.call_args_list[-1].args, (0.72, 0.78, "hide"))


if __name__ == "__main__":
    unittest.main()