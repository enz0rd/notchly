import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from notchly import engine, tts, vdesk


class FakeModel:
    sample_rate = 24000

    def __init__(self):
        self.started = threading.Event()
        self.finish = threading.Event()

    def synthesize(self, text, lang=None):
        self.started.set()
        self.finish.wait(5)
        return [0.0]


class LazyVoiceTest(unittest.TestCase):
    def voice(self, model):
        spec = {"id": "supertonic-F1", "engine": "supertonic"}
        build = mock.patch.object(tts, "_build", return_value=model)
        self.addCleanup(build.stop)
        self.build = build.start()
        return tts.LazyVoice(spec, "pt")

    def test_loads_only_when_it_speaks(self):
        model = FakeModel()
        model.finish.set()
        voice = self.voice(model)
        self.assertFalse(voice.loaded)
        self.assertEqual(voice.id, "supertonic-F1")
        self.assertEqual(voice.lang, "pt")
        voice.synthesize("oi")
        self.assertTrue(voice.loaded)
        self.build.assert_called_once()

    def test_released_after_idle_but_never_while_speaking(self):
        model = FakeModel()
        voice = self.voice(model)
        speaking = threading.Thread(target=voice.synthesize, args=("oi",))
        speaking.start()
        model.started.wait(5)
        voice.last_used -= 1000
        with mock.patch.object(tts, "release_memory"):
            self.assertFalse(voice.release_if_idle(10))      # ainda falando
            model.finish.set()
            speaking.join(5)
            self.assertFalse(voice.release_if_idle(10))      # acabou de falar
            voice.last_used -= 1000
            self.assertTrue(voice.release_if_idle(10))
        self.assertFalse(voice.loaded)
        self.assertEqual(voice.sample_rate, 24000)           # recarrega sozinha
        self.assertEqual(self.build.call_count, 2)


class CloseAppsTest(unittest.TestCase):
    def test_apps_and_their_children_are_closed_and_tabs_forgotten(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            sessions = profile / "chromium" / "Default" / "Sessions"
            sessions.mkdir(parents=True)
            (sessions / "Tabs_1").write_text("x")
            (profile / "firefox").mkdir()
            (profile / "firefox" / "sessionstore.jsonlz4").write_text("x")
            keep = profile / "chromium" / "Default" / "Preferences"
            keep.write_text("{}")
            desk = vdesk.VirtualDesktop(runtime_dir=tmp)
            # pai que ignora SIGTERM com um filho: o grupo inteiro precisa morrer
            desk.apps.append(subprocess.Popen(
                ["sh", "-c", "trap '' TERM; sleep 60 & wait"], start_new_session=True))
            child_group = desk.apps[0].pid
            with mock.patch.object(vdesk, "PROFILE_DIR", profile):
                started = time.monotonic()
                desk.close_apps(timeout=0.5)
            self.assertLess(time.monotonic() - started, 5)
            self.assertEqual(desk.apps, [])
            self.assertFalse(sessions.exists())
            self.assertFalse((profile / "firefox" / "sessionstore.jsonlz4").exists())
            self.assertTrue(keep.exists())
            with self.assertRaises(ProcessLookupError):
                time.sleep(0.2)
                import os
                os.killpg(child_group, 0)


class EngineIdleTest(unittest.TestCase):
    def assistant(self, desktop):
        assistant = engine.Assistant.__new__(engine.Assistant)
        assistant.voice = SimpleNamespace(release_if_idle=lambda seconds: False)
        patch = mock.patch.object(engine.actions, "desktop", desktop)
        patch.start()
        self.addCleanup(patch.stop)
        return assistant

    def test_idle_desktop_is_closed_once(self):
        stopped = threading.Event()
        desktop = SimpleNamespace(running=True, idle_for=lambda: engine.DESKTOP_IDLE + 1,
                                  stop=lambda: stopped.set())
        assistant = self.assistant(desktop)
        assistant.release_idle()
        self.assertTrue(stopped.wait(2))

    def test_recently_used_desktop_stays_open(self):
        desktop = SimpleNamespace(running=True, idle_for=lambda: 5,
                                  stop=mock.Mock())
        self.assistant(desktop).release_idle()
        desktop.stop.assert_not_called()


if __name__ == "__main__":
    unittest.main()
