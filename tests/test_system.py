"""Camada de plataforma: o que muda fora do Linux (simulado; não substitui um teste no Windows)."""

import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from notchly import actions, audio, audio_portable, claude_code, system, tool_bridge  # noqa: E402


def on(name):
    return mock.patch.multiple(system, LINUX=name == "linux", WINDOWS=name == "windows", MAC=name == "mac")


class Paths(unittest.TestCase):
    def test_linux_keeps_xdg(self):
        with on("linux"), mock.patch.dict("os.environ", {"XDG_CONFIG_HOME": "/x"}, clear=True):
            self.assertEqual(system.base_dirs("/home/a"),
                             (Path("/x"), Path("/home/a/.local/share"), Path("/home/a/.local/state")))

    def test_windows_uses_appdata(self):
        with on("windows"), mock.patch.dict("os.environ", {"APPDATA": "/r", "LOCALAPPDATA": "/l"}, clear=True):
            self.assertEqual(system.base_dirs("/h"), (Path("/r"), Path("/l"), Path("/l")))

    def test_mac_uses_library(self):
        with on("mac"):
            self.assertEqual(system.base_dirs("/h")[0], Path("/h/Library/Application Support"))


class Processes(unittest.TestCase):
    def test_second_instance_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "engine.lock"
            first = system.lock_instance(path)
            self.assertIsNotNone(first)
            self.assertIsNone(system.lock_instance(path))
            first.close()
            again = system.lock_instance(path)
            self.assertIsNotNone(again)
            again.close()

    def test_stop_tree(self):
        proc = subprocess.Popen(["sleep", "30"], **system.new_group())
        system.stop_tree(proc)
        self.assertIsNotNone(proc.poll())


class Certificates(unittest.TestCase):
    CODE = ("import ssl, sys\n"
            f"sys.path.insert(0, {str(SRC)!r})\n"
            "from notchly import system\n"
            "system.LINUX = sys.argv[1] == 'linux'\n"     # fingir o sys.platform quebraria o ssl
            "system.trust_certificates()\n"
            "context = ssl._create_default_https_context()\n"
            "assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname\n"
            "print(context.cert_store_stats()['x509_ca'])\n")

    def authorities(self, platform):
        # sem nenhum certificado no sistema, como num Windows recém-instalado
        env = {**os.environ, "SSL_CERT_FILE": "/dev/null", "SSL_CERT_DIR": "/nonexistent"}
        result = subprocess.run([sys.executable, "-c", self.CODE, platform], env=env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return int(result.stdout)

    def test_windows_and_mac_bring_their_own_roots(self):
        try:
            import certifi  # noqa: F401
        except ImportError:
            self.skipTest("sem certifi")
        self.assertGreater(self.authorities("other"), 50)
        self.assertEqual(self.authorities("linux"), 0)


class WindowsImport(unittest.TestCase):
    def test_engine_imports_as_macos(self):
        code = ("import sys, subprocess, tempfile, shutil, threading, json, socket, urllib.request, numpy\n"
                "sys.platform = 'darwin'\n"
                f"sys.path.insert(0, {str(SRC)!r})\n"
                "from notchly import actions, audio, engine, launcher, setup_extras, system, wizard_core\n"
                "assert system.MAC and engine.WHISPER_BIN.name == 'whisper-cli'\n")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_engine_imports_without_unix_modules(self):
        code = (
            "import sys, subprocess, tempfile, shutil, threading, json, socket, urllib.request, numpy\n"
            "for name in ('fcntl', 'termios', 'pwd', 'grp', 'resource'): sys.modules[name] = None\n"
            "sys.platform = 'win32'\n"
            f"sys.path.insert(0, {str(SRC)!r})\n"
            "from notchly import actions, audio, audio_portable, claude_code, engine, helper, system\n"
            "from notchly import tool_bridge, tts, updater, wake\n"
            "assert system.WINDOWS\n"
        )
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class Restrictions(unittest.TestCase):
    def test_open_never_executes_a_file(self):
        with on("windows"), tempfile.NamedTemporaryFile(suffix=".bat") as script, \
                mock.patch.object(actions.os, "startfile", create=True) as startfile:
            with self.assertRaises(ValueError):
                actions.open_in_system(script.name)
            startfile.assert_not_called()
            actions.open_in_system("https://example.com")
            startfile.assert_called_once()

    def test_batch_wrapper_of_claude_is_ignored(self):
        with on("windows"), mock.patch.object(claude_code.shutil, "which", return_value="C:/npm/claude.CMD"), \
                mock.patch.object(claude_code.os.path, "isfile", return_value=False):
            self.assertIsNone(claude_code.find_executable())


class Bridge(unittest.TestCase):
    def test_tcp_fallback(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(tool_bridge.config, "STATE_DIR", Path(folder)), \
                mock.patch.object(tool_bridge, "UNIX", False):
            server = tool_bridge.BridgeServer(lambda: [{"name": "ação"}], lambda *_: {}, log=lambda *_: None)
            try:
                self.assertTrue(server.address.startswith("tcp:127.0.0.1:"))
                client = tool_bridge._Bridge(server.address, server.token)
                self.assertEqual(client.request(op="list"), {"tools": [{"name": "ação"}]})
                client.close()
                intruder = tool_bridge._Bridge(server.address, "errado")
                with self.assertRaises(ConnectionError):
                    intruder.request(op="list")
                intruder.close()
            finally:
                server.close()


class FakeStream:
    def __init__(self, **options):
        self.options = options
        self.written = []
        self.calls = []

    def start(self):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def abort(self):
        self.calls.append("abort")
        if self.options.get("finished_callback"):
            self.options["finished_callback"]()

    def close(self):
        self.calls.append("close")

    def write(self, data):
        self.written.append(bytes(data))


class FakeError(Exception):
    pass


def fake_sounddevice(only_rate=None):
    streams = []

    def open_input(**options):
        if only_rate and options["samplerate"] != only_rate:
            raise FakeError("invalid sample rate")
        streams.append(FakeStream(**options))
        return streams[-1]

    def open_output(**options):
        streams.append(FakeStream(**options))
        return streams[-1]

    module = types.SimpleNamespace(
        InputStream=open_input, RawOutputStream=open_output, PortAudioError=FakeError,
        default=types.SimpleNamespace(hostapi=0),
        query_devices=lambda *a: {"default_samplerate": 48000.0} if a else [
            {"name": "USB", "hostapi": 0, "max_input_channels": 1},
            {"name": "USB", "hostapi": 1, "max_input_channels": 1},
            {"name": "Alto-falante", "hostapi": 0, "max_input_channels": 0}])
    return module, streams


class PortableAudio(unittest.TestCase):
    def test_resampler_has_no_seams(self):
        for source in (48000, 44100):
            tone = (10000 * np.sin(2 * np.pi * 440 * np.arange(source) / source)).astype(np.int16)
            resampler = audio_portable.Resampler(source, 16000)
            out = np.concatenate([resampler.feed(tone[i:i + 441]) for i in range(0, len(tone), 441)])
            self.assertAlmostEqual(len(out), 16000, delta=2)
            # um tom de 440 Hz a 16 kHz nunca salta mais que isto entre amostras
            self.assertLess(np.abs(np.diff(out[200:].astype(int))).max(), 1800)

    def test_microphone_delivers_frames_and_converts_the_rate(self):
        sd, streams = fake_sounddevice(only_rate=48000)
        with on("windows"), mock.patch.dict(sys.modules, {"sounddevice": sd}):
            self.assertEqual(audio.list_microphones(), [("USB", "USB")])
            mic = audio.Microphone("USB")
            mic.start()
            for _ in range(10):
                streams[-1].options["callback"](np.zeros((3840, 1), dtype=np.int16), 3840, None, None)
            self.assertEqual(len(mic.get()), audio.FRAME)
            mic.stop()
            self.assertIn("close", streams[-1].calls)

    def test_missing_devices_are_explained(self):
        sd, _ = fake_sounddevice()
        sd.RawOutputStream = sd.InputStream = mock.Mock(side_effect=FakeError("Error querying device -1"))
        with on("mac"), mock.patch.dict(sys.modules, {"sounddevice": sd}), \
                mock.patch.object(audio_portable, "RETRY_PAUSE", 0):
            with self.assertRaisesRegex(RuntimeError, "Nenhum alto-falante"):
                audio.play(np.zeros(160, dtype=np.float32), 16000)
            with self.assertRaisesRegex(RuntimeError, "Nenhum microfone"):
                audio.Microphone().start()

    def test_mac_records_at_the_device_rate_and_retries(self):
        sd, streams = fake_sounddevice()
        real = sd.InputStream
        sd.InputStream = mock.Mock(side_effect=[FakeError("-9986"), real(samplerate=48000)])
        with on("mac"), mock.patch.dict(sys.modules, {"sounddevice": sd}), \
                mock.patch.object(audio_portable, "RETRY_PAUSE", 0):
            audio.Microphone().start()
        self.assertEqual(sd.InputStream.call_count, 2)
        self.assertEqual(sd.InputStream.call_args.kwargs["samplerate"], 48000)

    def test_silent_stall_reopens_once_then_fails(self):
        sd, streams = fake_sounddevice()
        with on("mac"), mock.patch.dict(sys.modules, {"sounddevice": sd}), \
                mock.patch.object(audio, "STALL_SECONDS", 0.05):
            mic = audio.Microphone()
            mic.start()
            time.sleep(0.08)
            self.assertIsNone(mic.get(timeout=0.01))       # reabriu, sem levantar o fim da antiga
            self.assertEqual(len(streams), 2)
            self.assertIn("close", streams[0].calls)
            time.sleep(0.08)
            with self.assertRaisesRegex(RuntimeError, "parou de enviar"):
                mic.get(timeout=0.01)

    def test_audio_that_resumes_is_not_a_failure(self):
        sd, streams = fake_sounddevice()
        with on("mac"), mock.patch.dict(sys.modules, {"sounddevice": sd}), \
                mock.patch.object(audio, "STALL_SECONDS", 0.05):
            mic = audio.Microphone()
            mic.start()
            for _ in range(3):                             # três quedas, cada uma recuperada
                time.sleep(0.08)
                mic.get(timeout=0.01)
                streams[-1].options["callback"](np.ones((3840, 1), dtype=np.int16), 3840, None, None)
                self.assertEqual(len(mic.get(timeout=0.01)), audio.FRAME)

    def test_playback_and_interruption(self):
        sd, streams = fake_sounddevice()
        with on("windows"), mock.patch.dict(sys.modules, {"sounddevice": sd}):
            self.assertTrue(audio.play(np.zeros(1600, dtype=np.float32), 16000))
            self.assertEqual(sum(map(len, streams[-1].written)), 1600 * 4)
            self.assertEqual(streams[-1].calls, ["start", "stop", "close"])
            stop = mock.Mock(is_set=mock.Mock(side_effect=[False, False, True, True, True, True]))
            self.assertFalse(audio.play(np.zeros(16000, dtype=np.float32), 16000, stop_event=stop))
            self.assertEqual(streams[-1].calls, ["start", "abort", "close"])


class LinuxNotchTest(unittest.TestCase):
    def test_gtk_notch_only_on_wayland_outside_gnome(self):
        for env, expected in (({"WAYLAND_DISPLAY": "wayland-0", "XDG_CURRENT_DESKTOP": "KDE"}, True),
                              ({"WAYLAND_DISPLAY": "wayland-0", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}, False),
                              ({"XDG_CURRENT_DESKTOP": "XFCE", "DISPLAY": ":0"}, False)):
            self.assertEqual(system.gtk_notch_possible(env), expected, env)

    def test_layer_shell_is_found_without_ldconfig(self):
        with mock.patch.object(system.subprocess, "run", side_effect=FileNotFoundError), \
                mock.patch.object(system.os.path, "exists", lambda p: "x86_64-linux-gnu" in p):
            self.assertIn("x86_64-linux-gnu", system.find_layer_shell_lib())


if __name__ == "__main__":
    unittest.main()
