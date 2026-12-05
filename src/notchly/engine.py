"""
Motor do assistente: frase de ativação -> escuta até você terminar de falar
-> Whisper -> Ollama (com ferramentas) -> voz Piper. Mostra o notch no topo.
"""

import fcntl
import base64
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np

from . import actions, audio, config
from .catalog import DEDICATED_WAKE, LANGUAGES, WHISPER_MODELS, strings_for

APP_ROOT = Path(__file__).resolve().parent.parent          # .../usr/app
WHISPER_BIN = Path(os.environ.get("NOTCHLY_WHISPER_BIN",
                                  APP_ROOT.parent / "whisper" / "whisper-cli"))
NOTCH_SCRIPT = Path(__file__).resolve().parent / "notch.py"
TRAY_SCRIPT = Path(__file__).resolve().parent / "tray.py"
APPDIR = APP_ROOT.parent.parent
SELF = os.environ.get("NOTCHLY_SELF", str(APPDIR / "AppRun"))

VAD_THRESHOLD = 0.5
VAD_CHUNK = 480
PRE_ROLL_SECONDS = 0.3
MAX_RECORD_SECONDS = 30
START_TIMEOUT = 8
MAX_TOOL_ROUNDS = 4
WAKE_COOLDOWN = 2.0


def log(*parts):
    print(f"[{datetime.now():%H:%M:%S}]", *parts, flush=True)


# ==========================================
# NOTCH
# ==========================================

def find_system_python_with_gtk():
    for candidate in ("/usr/bin/python3", shutil.which("python3") or ""):
        if not candidate or not os.path.exists(candidate):
            continue
        check = subprocess.run(
            [candidate, "-c", "import gi; gi.require_version('Gtk','4.0'); "
                              "gi.require_version('Gtk4LayerShell','1.0')"],
            capture_output=True, env=config.clean_env())
        if check.returncode == 0:
            return candidate
    return None


def find_layer_shell_lib():
    try:
        out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
    except OSError:
        out = ""
    for line in out.splitlines():
        if "libgtk4-layer-shell.so" in line and "x86-64" in line and "=>" in line:
            return line.split("=>")[-1].strip()
    for path in ("/usr/lib64/libgtk4-layer-shell.so.0", "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0",
                 "/usr/lib/libgtk4-layer-shell.so.0"):
        if os.path.exists(path):
            return path
    return None


class NotchClient:

    def __init__(self, monitor="", name="Notchly"):
        self.proc = None
        self.lock = threading.Lock()
        self.monitor = monitor
        self.name = name

    def start(self):
        python = find_system_python_with_gtk()
        lib = find_layer_shell_lib()
        if not python or not lib:
            log("Notch desativado: falta python3-gobject com GTK4 e gtk4-layer-shell no sistema.")
            return
        env = config.clean_env()
        env["LD_PRELOAD"] = lib
        if self.monitor:
            env["NOTCHLY_NOTCH_MONITOR"] = self.monitor
        try:
            self.proc = subprocess.Popen([python, "-s", str(NOTCH_SCRIPT)], stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, text=True, bufsize=1, env=env)
            log("Notch iniciado.")
        except OSError as error:
            log(f"Notch indisponível: {error}")

    def send(self, **message):
        with self.lock:
            if self.proc is None:
                return
            if self.proc.poll() is not None:
                self.proc = None
                return
            try:
                self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self.proc = None

    def state(self, state, text=None):
        self.send(state=state, text=text) if text is not None else self.send(state=state)

    def level(self, value):
        self.send(level=round(float(value), 5))

    def cursor(self, x, y, action):
        self.send(cursor={"x": x, "y": y, "action": action, "name": self.name})

    def stop(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=2)
        except Exception:
            self.proc.kill()
        self.proc = None


def find_system_python_with_gio():
    for candidate in ("/usr/bin/python3", shutil.which("python3") or ""):
        if candidate and os.path.exists(candidate) and subprocess.run(
                [candidate, "-c", "from gi.repository import Gio"],
                capture_output=True, env=config.clean_env()).returncode == 0:
            return candidate
    return None


class TrayClient:
    """Ícone na bandeja (tray.py, no Python do sistema). Troca JSON por linha."""

    def __init__(self, on_action):
        self.on_action = on_action
        self.proc = None
        self.lock = threading.Lock()

    def start(self):
        python = find_system_python_with_gio()
        if not python:
            log("Bandeja desativada: falta python3-gobject no sistema.")
            return
        env = config.clean_env()
        env["NOTCHLY_ICON_DIR"] = str(APPDIR / "usr" / "share" / "icons")
        try:
            self.proc = subprocess.Popen([python, "-s", str(TRAY_SCRIPT)], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True, bufsize=1, env=env)
        except OSError as error:
            log(f"Bandeja indisponível: {error}")
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                action = json.loads(line).get("action")
            except ValueError:
                continue
            if action:
                self.on_action(action)

    def send(self, **message):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                return
            try:
                self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self.proc = None

    def stop(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=2)
        except Exception:
            self.proc.kill()
        self.proc = None


def whisper_env():
    """Prefere a libstdc++ do sistema; usa a cópia embutida (compat/) só se a
    do sistema for antiga demais para o whisper-cli."""
    env = config.clean_env()
    probe = subprocess.run([str(WHISPER_BIN), "--help"], capture_output=True, text=True, env=env)
    compat = WHISPER_BIN.parent / "compat"
    if probe.returncode != 0 and compat.is_dir():
        env["LD_LIBRARY_PATH"] = str(compat)
        retry = subprocess.run([str(WHISPER_BIN), "--help"], capture_output=True, text=True, env=env)
        log("Whisper: usando a libstdc++ embutida" if retry.returncode == 0
            else f"Whisper não carrega: {retry.stderr[-300:]}")
    return env


# ==========================================
# ASSISTENTE
# ==========================================

class Assistant:

    def __init__(self, cfg):
        self.cfg = cfg
        self.language = cfg["language"]
        self.lang = LANGUAGES[self.language]
        self.text = strings_for(self.language)
        self.name = cfg["name"]
        self.conversation = []
        self.interrupted = False
        self.notch = NotchClient(cfg.get("notch_monitor", ""), self.name)
        self.mic = audio.Microphone(cfg.get("microphone", ""))
        self.tmp = Path(tempfile.mkdtemp(prefix="notchly-"))

        actions.strings = self.text
        actions.confirm = self.confirm_by_voice
        actions.ask_directory = self.prompt_by_voice
        actions.cursor = self.notch.cursor
        actions.allow_commands = bool(cfg.get("allow_commands", True))

    # ---------- carregamento ----------

    def load(self):
        from openwakeword.vad import VAD

        phrase = self.cfg["wake_phrase"].strip().lower()
        if self.cfg.get("wake_engine") == "openwakeword" and phrase in DEDICATED_WAKE:
            from .wake import OpenWakeWordDetector
            log(f"Ativação: '{phrase}' (openWakeWord)")
            self.detector = OpenWakeWordDetector(DEDICATED_WAKE[phrase])
        else:
            from .wake import VoskDetector
            model = config.vosk_path(self.lang["vosk"]["name"])
            log(f"Ativação: '{phrase}' (Vosk {model.name})")
            self.detector = VoskDetector(model, phrase)

        self.vad = VAD(n_threads=1)

        from piper_tts import PiperVoice

        onnx, onnx_json = config.voice_paths(self.cfg["voice"])
        log(f"Voz: {onnx.name}")
        self.voice = PiperVoice.load(str(onnx), config_path=str(onnx_json), use_cuda=False)

        self.whisper_model = config.whisper_path(WHISPER_MODELS[self.cfg["whisper_model"]]["file"])
        for path in (WHISPER_BIN, self.whisper_model):
            if not path.exists():
                raise FileNotFoundError(f"Arquivo não encontrado: {path}")
        self.whisper_env = whisper_env()

    # ---------- escuta ----------

    def record(self, start_timeout=START_TIMEOUT):
        """Grava do início ao fim da sua fala (fim = silêncio contínuo)."""
        self.vad.reset_states()
        pre_roll = deque(maxlen=int(PRE_ROLL_SECONDS * audio.RATE / VAD_CHUNK))
        silence_limit = int(self.cfg.get("silence_seconds", 1.2) * audio.RATE / VAD_CHUNK)
        recorded, pending = [], np.empty(0, dtype=np.int16)
        started, silence = False, 0
        begin = time.monotonic()

        while True:
            frame = self.mic.get()
            now = time.monotonic()
            if frame is None:
                if not started and now - begin > start_timeout:
                    return None
                continue
            self.notch.level(audio.rms(frame))
            pending = np.concatenate((pending, frame))

            while len(pending) >= VAD_CHUNK:
                chunk, pending = pending[:VAD_CHUNK], pending[VAD_CHUNK:]
                speech = float(self.vad.predict(chunk)) >= VAD_THRESHOLD
                if not started:
                    pre_roll.append(chunk)
                    if speech:
                        started = True
                        recorded.extend(pre_roll)
                        log("Voz detectada.")
                else:
                    recorded.append(chunk)
                    silence = 0 if speech else silence + 1
                    if silence >= silence_limit:
                        log("Fim da fala.")
                        return np.concatenate(recorded)

            if not started and now - begin > start_timeout:
                log("Nenhuma fala detectada.")
                return None
            if now - begin > MAX_RECORD_SECONDS:
                return np.concatenate(recorded) if recorded else None

    def transcribe(self, samples):
        wav_path = self.tmp / "fala.wav"
        with wave.open(str(wav_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(audio.RATE)
            w.writeframes(samples.astype(np.int16).tobytes())
        out_base = self.tmp / "fala"
        result = subprocess.run(
            [str(WHISPER_BIN), "-m", str(self.whisper_model), "-f", str(wav_path),
             "-l", self.lang["whisper"], "-t", str(max(2, (os.cpu_count() or 4) // 2)),
             "-nt", "-np", "-otxt", "-of", str(out_base)],
            capture_output=True, text=True, env=self.whisper_env)
        txt = out_base.with_suffix(".txt")
        try:
            if result.returncode != 0:
                log("Erro no Whisper:", result.stderr[-1500:])
                return ""
            text = txt.read_text(encoding="utf-8").strip() if txt.exists() else result.stdout.strip()
        finally:
            wav_path.unlink(missing_ok=True)
            txt.unlink(missing_ok=True)
        # Whisper às vezes devolve só marcações como "[Música]" para ruído
        if re.fullmatch(r"[\[\(].*[\]\)]", text or ""):
            return ""
        log("Entendi:", text or "[nada]")
        return text

    # ---------- voz ----------

    def _watch_wake_during_speech(self, stop):
        while not stop.is_set():
            try:
                frame = self.mic.get(timeout=0.1)
            except RuntimeError as error:
                log(f"Detector de ativação interrompido: {error}")
                return
            if frame is not None and self.detector.feed(frame):
                self.interrupted = True
                stop.set()
                log("Ativação durante a resposta: interrompendo a fala.")
                return

    def speak(self, text, interruptible=False):
        text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"https?://\S+", "", text)
        text = re.sub(r"[*_#`>|]+", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return
        try:
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as w:
                self.voice.synthesize_wav(text, w)
            buffer.seek(0)
            with wave.open(buffer) as w:
                rate = w.getframerate()
                samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
                if w.getnchannels() > 1:
                    samples = samples.reshape(-1, w.getnchannels()).mean(axis=1)
            samples = samples.astype(np.float32) / 32768.0

            window = max(1, rate // 30)
            frames = len(samples) // window
            envelope = np.sqrt(np.mean(samples[:frames * window].reshape(frames, window) ** 2, axis=1)) \
                if frames else np.zeros(0)
            stop = threading.Event()

            def feed():
                start = time.monotonic()
                for i, value in enumerate(envelope):
                    if stop.is_set():
                        return
                    delay = start + i / 30 - time.monotonic()
                    if delay > 0:
                        time.sleep(delay)
                    self.notch.level(value)

            self.notch.state("speaking", self.text["speaking"])
            feeder = threading.Thread(target=feed, daemon=True)
            feeder.start()
            watcher = None
            if interruptible:
                self.mic.clear()
                self.detector.reset()
                watcher = threading.Thread(target=self._watch_wake_during_speech,
                                           args=(stop,), daemon=True)
                watcher.start()
            try:
                audio.play(samples, rate, stop_event=stop if interruptible else None)
            finally:
                stop.set()
                feeder.join(timeout=1)
                if watcher is not None:
                    watcher.join(timeout=1)
        except Exception as error:
            log(f"Erro na síntese de voz: {error}")

    def confirm_by_voice(self, question):
        log("Confirmação:", question)
        self.speak(question)
        self.mic.clear()
        self.notch.state("listening", self.text["confirm_label"])
        samples = self.record(start_timeout=6)
        self.notch.state("thinking", self.text["understanding"])
        answer = self.transcribe(samples) if samples is not None else ""
        words = set(re.findall(r"[\w']+", answer.lower()))
        if words & set(self.text["no"]):
            return False
        return bool(words & set(self.text["yes"]))

    def prompt_by_voice(self, question):
        self.speak(question)
        self.mic.clear()
        self.detector.reset()
        self.notch.state("listening", self.text["listening"])
        samples = self.record(start_timeout=12)
        self.notch.state("thinking", self.text["thinking"])
        return self.transcribe(samples) if samples is not None else ""

    # ---------- cérebro ----------

    def system_prompt(self):
        return (
            f"You are {self.name}, a personal voice assistant running locally on the user's Linux computer.\n"
            f"Always reply in {self.lang['prompt_name']}, whatever language the tools return.\n"
            "Be natural, helpful and concise: this is a spoken conversation, so keep answers short "
            "and never use markdown, lists or emojis.\n"
            "You have tools to open and close applications, search the internet, open websites and folders, "
            "control volume and media, take screenshots, lock the screen"
            + (" and run terminal commands" if actions.allow_commands else "") + ".\n"
            "When the user asks for an action, call the right tool instead of explaining how to do it.\n"
            "When asked to create code, use create_project to write real files. For requested code edits, use "
            "edit_project_files. Do not recite generated code; summarize the saved location and changed files. "
            "Ask before choosing a location if the user did not provide one, and open the code editor only when asked.\n"
            "Never use run_command to create or edit project code or to launch applications; use the dedicated tools instead.\n"
            "For current facts, news, weather or prices, call web_search and answer from its results.\n"
            "For questions about visible UI or deciding what is currently on screen, call take_screenshot and inspect its attached image before answering.\n"
            "If the user asks to show or search in a named browser, call web_search with open_browser=true and pass that browser name.\n"
            "For a specific page, channel, video or item, search first, then open only the exact URL from a search result. "
            "Never invent or guess a URL or page path. A request to open a site's homepage may use open_url directly.\n"
            "Only say you did something if the tool confirmed it. If a tool fails, say so.\n"
            "Do not make up information you don't know.\n"
            f"Current date and time: {datetime.now():%Y-%m-%d %H:%M}."
        )

    def chat(self, messages, enable_tools=True):
        payload = {
            "model": self.cfg["ollama_model"], "messages": messages,
            "tools": actions.tools() if enable_tools else [],
            "stream": False, "think": False, "keep_alive": "15m",
            "options": {"num_ctx": 8192, "temperature": 0.4},
        }
        request = Request(self.cfg["ollama_url"].rstrip("/") + "/api/chat",
                          data=json.dumps(payload).encode("utf-8"),
                          headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
        took = result.get("total_duration", 0) / 1e9
        log(f"Ollama respondeu em {took:.1f}s")
        return result.get("message", {})

    def tool_result_message(self, name, output):
        if isinstance(output, dict):
            content = str(output.get("message", "Tool completed."))
        else:
            content = str(output)
        message = {"role": "tool", "tool_name": name, "content": content}
        if name == "take_screenshot" and isinstance(output, dict):
            image_path = output.get("image_path")
            if image_path:
                try:
                    image = Path(image_path).read_bytes()
                    message["images"] = [base64.b64encode(image).decode("ascii")]
                except OSError as error:
                    log(f"Não foi possível anexar o screenshot: {error}")
                    message["content"] += " The screenshot could not be attached."
        return message

    def ask(self, user_text):
        # Modelos pequenos tendem a responder no idioma da pergunta; o lembrete
        # junto da mensagem mantém o idioma configurado.
        reminder = f"\n\n(Reply in {self.lang['prompt_name']}.)"
        messages = [{"role": "system", "content": self.system_prompt()}, *self.conversation,
                    {"role": "user", "content": user_text + reminder}]
        self.notch.state("thinking", self.text["thinking"])
        try:
            answer = ""
            for _ in range(MAX_TOOL_ROUNDS):
                message = self.chat(messages)
                calls = message.get("tool_calls") or []
                if not calls:
                    answer = (message.get("content") or "").strip()
                    break
                messages.append(message)
                for call in calls:
                    function = call.get("function", {})
                    name, arguments = function.get("name", ""), function.get("arguments", {})
                    log(f"Ação: {name} {json.dumps(arguments, ensure_ascii=False)}")
                    self.notch.state("thinking", self.text["actions"].get(name, self.text["thinking"]))
                    output = actions.call(name, arguments)
                    output_text = output.get("message", "") if isinstance(output, dict) else str(output)
                    log(f"Resultado: {output_text[:300]}")
                    self.notch.state("thinking", self.text["thinking"])
                    messages.append(self.tool_result_message(name, output))
            else:
                message = self.chat(messages, enable_tools=False)
                answer = (message.get("content") or self.text["tool_limit"]).strip()
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            log(f"Erro no Ollama: {error}")
            self.speak(self.text["llm_error"])
            return

        if not answer:
            return
        self.conversation = (self.conversation + [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": answer}])[-8:]
        log(f"{self.name}: {answer}")
        self.speak(answer, interruptible=True)

    # ---------- laço principal ----------

    def activation(self):
        self.notch.state("wake", self.name)
        audio.beep()
        self.mic.clear()
        self.notch.state("listening", self.text["listening"])
        samples = self.record()
        if samples is None:
            return
        self.notch.state("thinking", self.text["transcribing"])
        text = self.transcribe(samples)
        if text:
            self.ask(text)

    # ---------- bandeja ----------

    def tray_state(self):
        self.tray.send(name=self.name, phrase=self.cfg["wake_phrase"],
                       lang=self.language, paused=self.paused)

    def on_tray_action(self, action):
        if action in ("pause", "resume"):
            self.paused = action == "pause"
            log("Escuta pausada." if self.paused else "Escuta retomada.")
            self.tray_state()
        elif action in ("quick_settings", "settings"):
            if self.settings_proc and self.settings_proc.poll() is None:
                return  # janela já aberta
            flag = "--quick" if action == "quick_settings" else "--setup"
            self.settings_proc = subprocess.Popen([SELF, flag], start_new_session=True,
                                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif action == "quit":
            log("Encerrado pela bandeja.")
            self.quit_requested = True

    def resume_after_interruption(self):
        self.interrupted = False
        log(">>> Ouvindo nova solicitação")
        try:
            self.activation()
        except Exception as error:
            log(f"Erro durante a ativação: {error}")
        finally:
            self.notch.state("idle")
            self.mic.clear()
            self.detector.reset()

    # ---------- laço principal ----------

    def run(self):
        self.load()
        self.paused = False
        self.quit_requested = False
        self.settings_proc = None
        if self.cfg.get("notch", True):
            self.notch.start()
        self.tray = TrayClient(self.on_tray_action)
        self.tray.start()
        self.tray_state()
        self.mic.start()
        log(f"{self.name} pronto. Diga: \"{self.cfg['wake_phrase']}\"")
        last = 0.0
        try:
            while not self.quit_requested:
                if self.interrupted:
                    self.resume_after_interruption()
                    last = time.monotonic()
                    continue
                frame = self.mic.get()
                if frame is None or self.paused:
                    continue
                if not self.detector.feed(frame) or time.monotonic() - last < WAKE_COOLDOWN:
                    continue
                log(">>> Ativado")
                try:
                    self.activation()
                except Exception as error:
                    log(f"Erro durante a ativação: {error}")
                finally:
                    self.notch.state("idle")
                self.mic.clear()
                self.detector.reset()
                last = time.monotonic()
        finally:
            self.mic.stop()
            self.notch.stop()
            self.tray.stop()
            shutil.rmtree(self.tmp, ignore_errors=True)


def main():
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock = open(config.STATE_DIR / "engine.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("O assistente já está rodando.")
        return 3
    if not config.is_configured():
        log("Sem configuração. Rode a configuração primeiro (--setup).")
        return 2
    # SIGTERM (ex.: instalador reiniciando) encerra limpando notch e microfone
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    pid_file = config.STATE_DIR / "engine.pid"
    pid_file.write_text(str(os.getpid()))
    try:
        Assistant(config.load()).run()
    except KeyboardInterrupt:
        return 130
    finally:
        pid_file.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
