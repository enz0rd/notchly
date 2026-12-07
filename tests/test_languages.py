import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np

from notchly import engine, textlang, tts
from notchly.catalog import LANGUAGES, strings_for


class SentenceLanguageTests(unittest.TestCase):
    def test_detects_each_language_and_keeps_current_when_unsure(self):
        cases = [("pt", "Guten Tag! Wie kann ich Ihnen heute helfen?", "de"),
                 ("de", "Das Wetter in Berlin ist heute sonnig und warm.", "de"),
                 ("de", "Okay.", "de"),
                 ("pt", "Hola, ¿cómo estás? Estoy muy bien, gracias.", "es"),
                 ("pt", "Bonjour, je suis très content de vous parler.", "fr"),
                 ("pt", "Ciao! Oggi a Roma il tempo è molto bello.", "it"),
                 ("pt", "Hello! How are you doing today?", "en"),
                 ("pt", "A placa RTX 4070 custa cerca de 4 mil reais.", "pt")]
        for current, text, expected in cases:
            self.assertEqual(textlang.detect(text, current), expected, text)

    def test_explicit_requests_to_change_language(self):
        self.assertEqual(textlang.requested_language("Agora fala comigo em alemão, por favor."), "de")
        self.assertEqual(textlang.requested_language("Volta a falar português."), "pt")
        self.assertEqual(textlang.requested_language("Can you speak English?"), "en")
        self.assertEqual(textlang.requested_language("Sprich bitte Deutsch."), "de")
        self.assertIsNone(textlang.requested_language("Traduz casa para o inglês"))
        self.assertIsNone(textlang.requested_language("Abre o site da Alemanha"))


class FakeMultilingualVoice:
    multilingual = True
    lang = "pt"
    sample_rate = 1000

    def __init__(self):
        self.calls = []

    def synthesize(self, text, lang=None):
        self.calls.append((lang, text))
        return np.ones(10, dtype=np.float32)


class AccentSwitchTests(unittest.TestCase):
    def test_each_sentence_is_spoken_with_its_own_accent(self):
        voice = FakeMultilingualVoice()
        sentences = ["Claro, vou falar em alemão a partir de agora com você.",
                     "Hallo! Ich bin Jarvis, dein persönlicher Assistent.",
                     "Wie kann ich dir heute helfen?"]
        list(tts.stream(voice, iter(sentences), threading.Event()))
        self.assertEqual([lang for lang, _ in voice.calls], ["pt", "de", "de"])

    def test_voice_starts_in_the_expected_language(self):
        voice = FakeMultilingualVoice()
        list(tts.stream(voice, iter(["Attualmente sono le 17:02 a Roma."]), threading.Event(), language="it"))
        self.assertEqual(voice.calls[0][0], "it")

    def test_german_dates_are_not_cut_in_half(self):
        feed = tts.SentenceFeed()
        for piece in ["Die aktuelle Zeit ist 17:01 Uhr am 7. ", "Dezember 2026. Morgen ", "wird es kalt."]:
            feed.add(piece)
        feed.close()
        self.assertEqual(list(feed.sentences(threading.Event())),
                         ["Die aktuelle Zeit ist 17:01 Uhr am 7. Dezember 2026.", "Morgen wird es kalt."])


def assistant():
    a = object.__new__(engine.Assistant)
    a.cfg = {}
    a.language = "pt-BR"
    a.lang = LANGUAGES["pt-BR"]
    a.text = strings_for("pt-BR")
    a.tmp = Path("/tmp")
    a.whisper_model = Path("model.bin")
    a.whisper_env = {}
    return a


def whisper_result(language, certainty, text):
    return SimpleNamespace(returncode=0, stdout=text,
                           stderr=f"whisper_full_with_state: auto-detected language: {language} (p = {certainty})")


class SpeechRecognitionTests(unittest.TestCase):
    def transcribe(self, a, *results):
        with patch.object(a, "run_whisper", side_effect=list(results)) as run, \
                patch.object(engine.wave, "open"):
            text = a.transcribe(np.zeros(10, dtype=np.int16))
        return text, [c.args[2] for c in run.call_args_list]

    def test_other_language_is_understood(self):
        a = assistant()
        text, runs = self.transcribe(a, whisper_result("de", 0.99, "Wie spät ist es?"))
        self.assertEqual((text, runs, a.heard_language), ("Wie spät ist es?", ["auto"], "de"))

    def test_unsure_or_unsupported_detection_falls_back_to_the_configured_language(self):
        for language, certainty in (("zh", 0.4), ("es", 0.5), ("ja", 0.99)):
            a = assistant()
            _, runs = self.transcribe(a, whisper_result(language, certainty, "Sing"),
                                      whisper_result("pt", 1.0, "Sim!"))
            self.assertEqual(runs, ["auto", "pt"])
            self.assertEqual(a.heard_language, "pt")

    def test_detection_can_be_turned_off(self):
        a = assistant()
        a.cfg = {"listen_any_language": False}
        _, runs = self.transcribe(a, whisper_result("pt", 1.0, "Oi"))
        self.assertEqual(runs, ["pt"])

    def test_confirmation_accepts_yes_in_the_language_spoken(self):
        a = assistant()
        a.heard_language = "de"
        with patch.object(a, "speak"), patch.object(a, "record", return_value=np.zeros(1)), \
                patch.object(a, "transcribe", return_value="Ja, bitte."), \
                patch.object(a, "mic", Mock(), create=True), patch.object(a, "notch", Mock(), create=True):
            self.assertTrue(a._confirm_by_voice("Confirma?"))


class ReplyLanguageTests(unittest.TestCase):
    def ask(self, a, text):
        seen = []

        def chat(messages, enable_tools=True, on_text=None):
            seen.append(messages[-1]["content"])
            return {"content": a.next_answer}

        a.chat = chat
        a.play_speech = Mock()
        a.ask(text)
        return seen[0]

    def make(self):
        a = assistant()
        a.name = "Jarvis"
        a.conversation = []
        a.interrupted = False
        a.notch = Mock()
        return a

    def test_conversation_stays_in_the_requested_language_until_asked_back(self):
        a = self.make()
        a.heard_language = "pt"
        a.next_answer = "Hallo! Ich bin Jarvis, dein persönlicher Assistent."
        self.assertIn("asked you to speak German", self.ask(a, "Fala comigo em alemão."))
        a.next_answer = "Zwölf mal zwölf ist hundertvierundvierzig."
        self.assertIn("Keep replying in German", self.ask(a, "Quanto é doze vezes doze?"))
        a.next_answer = "Claro, voltei a falar português com você."
        self.assertIn("asked you to speak Brazilian Portuguese", self.ask(a, "Volta a falar português."))
        a.next_answer = "São cinco horas."
        self.assertIn("Reply in Brazilian Portuguese", self.ask(a, "Que horas são?"))

    def test_speaking_another_language_gets_a_reply_in_it(self):
        a = self.make()
        a.heard_language = "it"
        a.next_answer = "Sono le cinque."
        self.assertIn("The user spoke Italian", self.ask(a, "Che ore sono?"))


if __name__ == "__main__":
    unittest.main()
