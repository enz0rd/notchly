"""
Catálogo de idiomas, modelos e textos.

Só biblioteca padrão: é importado tanto pelo motor (Python embutido) quanto
pelo instalador gráfico (Python do sistema).
"""

APP_ID = "notchly"
APP_NAME = "Notchly"
APPIMAGE_NAME = "Notchly.AppImage"

PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
VOSK = "https://alphacephei.com/vosk/models"
WHISPER = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main"

# Frases com detector dedicado (openWakeWord), embutido na AppImage.
# Qualquer outra frase usa o Vosk com gramática restrita.
DEDICATED_WAKE = {
    "hey jarvis": "hey_jarvis_v0.1.onnx",
}


# Supertonic 3: um único modelo ONNX (~390 MB) fala todos os idiomas, com voz
# bem mais natural que a Piper e ~5x mais rápido que o tempo real na CPU.
# Revisão fixa do repositório no Hugging Face (o projeto foi arquivado).
SUPERTONIC_REV = "724fb5abbf5502583fb520898d45929e62f02c0b"
SUPERTONIC = f"https://huggingface.co/Supertone/supertonic-3/resolve/{SUPERTONIC_REV}"
SUPERTONIC_DIR = "supertonic3"
SUPERTONIC_FILES = [
    "onnx/tts.json", "onnx/unicode_indexer.json", "onnx/duration_predictor.onnx",
    "onnx/text_encoder.onnx", "onnx/vector_estimator.onnx", "onnx/vocoder.onnx",
]
SUPERTONIC_WORDS = {
    "pt": ("Natural", "feminina", "masculina"),
    "en": ("Natural", "female", "male"),
    "es": ("Natural", "femenina", "masculina"),
    "fr": ("Naturelle", "féminine", "masculine"),
    "de": ("Natürlich", "weiblich", "männlich"),
    "it": ("Naturale", "femminile", "maschile"),
}


def supertonic_voices(lang):
    """Vozes Supertonic com rótulos no idioma (F1..F5, M1..M5)."""
    natural, female, male = SUPERTONIC_WORDS[lang]
    voices = []
    for prefix, gender in (("F", female), ("M", male)):
        for n in range(1, 6):
            style = f"{prefix}{n}"
            voices.append({
                "id": f"supertonic-{style}",
                "engine": "supertonic",
                "style": style,
                "label": f"{natural} {n} ({gender})",
                # (url, caminho relativo à pasta de modelos)
                "files": [(f"{SUPERTONIC}/{f}", f"{SUPERTONIC_DIR}/{f}") for f in SUPERTONIC_FILES]
                + [(f"{SUPERTONIC}/voice_styles/{style}.json", f"{SUPERTONIC_DIR}/voice_styles/{style}.json")],
                "size_mb": 380,
            })
    return voices


def piper_voice(lang_dir, locale, speaker, quality, label):
    voice_id = f"{locale}-{speaker}-{quality}"
    base = f"{PIPER}/{lang_dir}/{locale}/{speaker}/{quality}/{voice_id}"
    return {
        "id": voice_id,
        "engine": "piper",
        "label": f"{label} · Piper",
        "files": [(base + ".onnx.json", f"voices/{voice_id}.onnx.json"),
                  (base + ".onnx", f"voices/{voice_id}.onnx")],
        "size_mb": 63,
    }


def find_voice(voice_id):
    for language in LANGUAGES.values():
        for voice in language["voices"]:
            if voice["id"] == voice_id:
                return voice
    return None


LANGUAGES = {
    "pt-BR": {
        "label": "Português (Brasil)",
        "prompt_name": "Brazilian Portuguese",
        "whisper": "pt",
        "wake_prefix": "ei",
        "vosk": {"name": "vosk-model-small-pt-0.3", "url": f"{VOSK}/vosk-model-small-pt-0.3.zip", "size_mb": 32},
        "voices": [
            *supertonic_voices("pt"),
            piper_voice("pt", "pt_BR", "faber", "medium", "Faber (masculina)"),
            piper_voice("pt", "pt_BR", "cadu", "medium", "Cadu (masculina)"),
            piper_voice("pt", "pt_BR", "jeff", "medium", "Jeff (masculina)"),
        ],
    },
    "en-US": {
        "label": "English (US)",
        "prompt_name": "English",
        "whisper": "en",
        "wake_prefix": "hey",
        "vosk": {"name": "vosk-model-small-en-us-0.15", "url": f"{VOSK}/vosk-model-small-en-us-0.15.zip", "size_mb": 41},
        "voices": [
            *supertonic_voices("en"),
            piper_voice("en", "en_US", "lessac", "medium", "Lessac (female)"),
            piper_voice("en", "en_US", "ryan", "medium", "Ryan (male)"),
            piper_voice("en", "en_US", "amy", "medium", "Amy (female)"),
        ],
    },
    "es-ES": {
        "label": "Español",
        "prompt_name": "Spanish",
        "whisper": "es",
        "wake_prefix": "oye",
        "vosk": {"name": "vosk-model-small-es-0.42", "url": f"{VOSK}/vosk-model-small-es-0.42.zip", "size_mb": 40},
        "voices": [
            *supertonic_voices("es"),
            piper_voice("es", "es_ES", "davefx", "medium", "Davefx (masculina)"),
            piper_voice("es", "es_MX", "claude", "high", "Claude (México)"),
        ],
    },
    "fr-FR": {
        "label": "Français",
        "prompt_name": "French",
        "whisper": "fr",
        "wake_prefix": "dis",
        "vosk": {"name": "vosk-model-small-fr-0.22", "url": f"{VOSK}/vosk-model-small-fr-0.22.zip", "size_mb": 42},
        "voices": [
            *supertonic_voices("fr"),
            piper_voice("fr", "fr_FR", "siwis", "medium", "Siwis (féminine)"),
        ],
    },
    "de-DE": {
        "label": "Deutsch",
        "prompt_name": "German",
        "whisper": "de",
        "wake_prefix": "hallo",
        "vosk": {"name": "vosk-model-small-de-0.15", "url": f"{VOSK}/vosk-model-small-de-0.15.zip", "size_mb": 46},
        "voices": [
            *supertonic_voices("de"),
            piper_voice("de", "de_DE", "thorsten", "medium", "Thorsten (männlich)"),
        ],
    },
    "it-IT": {
        "label": "Italiano",
        "prompt_name": "Italian",
        "whisper": "it",
        "wake_prefix": "ehi",
        "vosk": {"name": "vosk-model-small-it-0.22", "url": f"{VOSK}/vosk-model-small-it-0.22.zip", "size_mb": 50},
        "voices": [
            *supertonic_voices("it"),
            piper_voice("it", "it_IT", "paola", "medium", "Paola (femminile)"),
        ],
    },
}

WHISPER_MODELS = {
    "base": {"file": "ggml-base.bin", "url": f"{WHISPER}/ggml-base.bin", "size_mb": 148},
    "small": {"file": "ggml-small.bin", "url": f"{WHISPER}/ggml-small.bin", "size_mb": 488},
    "turbo": {"file": "ggml-large-v3-turbo-q5_0.bin", "url": f"{WHISPER}/ggml-large-v3-turbo-q5_0.bin", "size_mb": 574},
}

SUGGESTED_LLMS = ["qwen3.5:4b", "qwen3.5:9b", "llama3.2:3b", "gemma3:4b"]


# ==========================================
# TEXTOS DO ASSISTENTE (falados ou no notch)
# ==========================================

STRINGS = {
    "pt": {
        "listening": "Ouvindo", "thinking": "Pensando", "speaking": "Falando",
        "transcribing": "Transcrevendo", "confirm_label": "Confirma?", "understanding": "Entendendo",
        "confirm_run": "Vou executar o comando: {command}. Confirma?",
        "confirm_key": "Vou apertar {keys}. Confirma?",
        "confirm_close": "Posso fechar o {app}?",
        "project_location": "Em qual pasta devo colocar o projeto? Diga o caminho completo ou o nome de uma pasta pessoal.",
        "confirm_project": "Vou criar {name} em {path}. Confirma?",
        "confirm_edit": "Vou atualizar {files} em {path}. Confirma?",
        "updated": "Atualizei para a versão {version}.",
        "llm_error": "Não consegui falar com o modelo de IA.",
        "claude_missing": "Não encontrei o Claude Code instalado.",
        "claude_login": "O Claude Code não está conectado à sua conta; entre pela configuração do Notchly.",
        "claude_limit": "O limite de uso da sua assinatura do Claude foi atingido.",
        "claude_error": "O Claude Code não respondeu.",
        "tool_limit": "Cheguei ao limite de etapas e não consegui concluir. Tente reformular o pedido.",
        "yes": ["sim", "confirmo", "confirma", "pode", "claro", "manda", "ok", "beleza", "positivo"],
        "no": ["nao", "não", "cancela", "cancelar", "pare", "negativo"],
        "actions": {
            "computer": "Usando o computador", "open_app": "Abrindo app", "close_app": "Fechando app", "web_search": "Pesquisando",
            "open_url": "Abrindo site", "open_folder": "Abrindo pasta", "set_volume": "Volume",
            "create_project": "Criando projeto", "edit_project_files": "Editando código",
            "media_control": "Mídia", "take_screenshot": "Capturando", "lock_screen": "Bloqueando",
            "run_command": "Executando", "read_file": "Lendo arquivo", "read_page": "Lendo página", "write_file": "Salvando arquivo",
        },
        "aliases": {
            "navegador": "browser", "internet": "browser", "terminal": "terminal",
            "arquivos": "files", "gerenciador de arquivos": "files", "pastas": "files",
            "configuracoes": "settings", "calculadora": "calculator", "editor de texto": "editor",
            "bloco de notas": "editor",
        },
    },
    "en": {
        "listening": "Listening", "thinking": "Thinking", "speaking": "Speaking",
        "transcribing": "Transcribing", "confirm_label": "Confirm?", "understanding": "Understanding",
        "confirm_run": "I'm going to run the command: {command}. Do you confirm?",
        "confirm_key": "I'm going to press {keys}. Do you confirm?",
        "confirm_close": "May I close {app}?",
        "project_location": "In which folder should I put the project? Say the full path or a personal folder name.",
        "confirm_project": "I will create {name} in {path}. Do you confirm?",
        "confirm_edit": "I will update {files} in {path}. Do you confirm?",
        "updated": "Updated to version {version}.",
        "llm_error": "I couldn't reach the AI model.",
        "claude_missing": "I couldn't find Claude Code installed.",
        "claude_login": "Claude Code is not signed in to your account; sign in from the Notchly settings.",
        "claude_limit": "Your Claude subscription usage limit has been reached.",
        "claude_error": "Claude Code did not answer.",
        "tool_limit": "I reached the step limit and couldn't finish. Please rephrase the request.",
        "yes": ["yes", "yeah", "confirm", "sure", "ok", "okay", "go", "do"],
        "no": ["no", "cancel", "stop", "don't", "nope"],
        "actions": {
            "computer": "Using the computer", "open_app": "Opening app", "close_app": "Closing app", "web_search": "Searching",
            "open_url": "Opening site", "open_folder": "Opening folder", "set_volume": "Volume",
            "create_project": "Creating project", "edit_project_files": "Editing code",
            "media_control": "Media", "take_screenshot": "Capturing", "lock_screen": "Locking",
            "run_command": "Running", "read_file": "Reading file", "read_page": "Reading page", "write_file": "Saving file",
        },
        "aliases": {
            "web browser": "browser", "browser": "browser", "internet": "browser",
            "terminal": "terminal", "files": "files", "file manager": "files",
            "settings": "settings", "calculator": "calculator", "text editor": "editor",
        },
    },
    "es": {
        "listening": "Escuchando", "thinking": "Pensando", "speaking": "Hablando",
        "transcribing": "Transcribiendo", "confirm_label": "¿Confirmas?", "understanding": "Entendiendo",
        "confirm_run": "Voy a ejecutar el comando: {command}. ¿Confirmas?",
        "confirm_key": "Voy a pulsar {keys}. ¿Confirmas?",
        "confirm_close": "¿Puedo cerrar {app}?",
        "project_location": "¿En qué carpeta guardo el proyecto? Di la ruta completa o el nombre de una carpeta personal.",
        "confirm_project": "Voy a crear {name} en {path}. ¿Confirmas?",
        "confirm_edit": "Voy a actualizar {files} en {path}. ¿Confirmas?",
        "updated": "Actualizado a la versión {version}.",
        "llm_error": "No pude comunicarme con el modelo de IA.",
        "claude_missing": "No encontré Claude Code instalado.",
        "claude_login": "Claude Code no está conectado a tu cuenta; inicia sesión desde la configuración de Notchly.",
        "claude_limit": "Se alcanzó el límite de uso de tu suscripción de Claude.",
        "claude_error": "Claude Code no respondió.",
        "tool_limit": "Llegué al límite de pasos y no pude terminar. Reformula la solicitud.",
        "yes": ["si", "sí", "confirmo", "claro", "vale", "ok", "dale"],
        "no": ["no", "cancela", "cancelar", "para"],
        "actions": {
            "computer": "Usando el equipo", "open_app": "Abriendo app", "close_app": "Cerrando app", "web_search": "Buscando",
            "open_url": "Abriendo sitio", "open_folder": "Abriendo carpeta", "set_volume": "Volumen",
            "create_project": "Creando proyecto", "edit_project_files": "Editando código",
            "media_control": "Multimedia", "take_screenshot": "Capturando", "lock_screen": "Bloqueando",
            "run_command": "Ejecutando", "read_file": "Leyendo archivo", "read_page": "Leyendo página", "write_file": "Guardando archivo",
        },
        "aliases": {"navegador": "browser", "terminal": "terminal", "archivos": "files",
                    "configuracion": "settings", "calculadora": "calculator"},
    },
    "fr": {
        "listening": "J'écoute", "thinking": "Je réfléchis", "speaking": "Je parle",
        "transcribing": "Transcription", "confirm_label": "Confirmer ?", "understanding": "Compréhension",
        "confirm_run": "Je vais exécuter la commande : {command}. Tu confirmes ?",
        "confirm_key": "Je vais appuyer sur {keys}. Tu confirmes ?",
        "confirm_close": "Je peux fermer {app} ?",
        "project_location": "Dans quel dossier dois-je placer le projet ? Indique le chemin complet ou le nom d'un dossier personnel.",
        "confirm_project": "Je vais créer {name} dans {path}. Tu confirmes ?",
        "confirm_edit": "Je vais modifier {files} dans {path}. Tu confirmes ?",
        "updated": "Mis à jour vers la version {version}.",
        "llm_error": "Je n'ai pas pu joindre le modèle d'IA.",
        "claude_missing": "Je n'ai pas trouvé Claude Code installé.",
        "claude_login": "Claude Code n'est pas connecté à votre compte ; connectez-vous depuis les réglages de Notchly.",
        "claude_limit": "La limite d'utilisation de votre abonnement Claude est atteinte.",
        "claude_error": "Claude Code n'a pas répondu.",
        "tool_limit": "J'ai atteint la limite d'étapes sans terminer. Reformule ta demande.",
        "yes": ["oui", "confirme", "vas", "ok", "daccord", "d'accord"],
        "no": ["non", "annule", "annuler", "arrête"],
        "actions": {
            "computer": "J'utilise l'ordinateur", "open_app": "Ouverture", "close_app": "Fermeture", "web_search": "Recherche",
            "open_url": "Ouverture du site", "open_folder": "Dossier", "set_volume": "Volume",
            "create_project": "Création du projet", "edit_project_files": "Modification du code",
            "media_control": "Média", "take_screenshot": "Capture", "lock_screen": "Verrouillage",
            "run_command": "Exécution", "read_file": "Lecture du fichier", "read_page": "Lecture de la page", "write_file": "Enregistrement",
        },
        "aliases": {"navigateur": "browser", "terminal": "terminal", "fichiers": "files",
                    "parametres": "settings", "calculatrice": "calculator"},
    },
    "de": {
        "listening": "Ich höre zu", "thinking": "Denke nach", "speaking": "Spreche",
        "transcribing": "Transkribiere", "confirm_label": "Bestätigen?", "understanding": "Verstehe",
        "confirm_run": "Ich werde den Befehl ausführen: {command}. Bestätigst du?",
        "confirm_key": "Ich drücke {keys}. Bestätigst du?",
        "confirm_close": "Darf ich {app} schließen?",
        "project_location": "In welchem Ordner soll das Projekt gespeichert werden? Nenne den vollständigen Pfad oder einen persönlichen Ordner.",
        "confirm_project": "Ich erstelle {name} in {path}. Bestätigst du?",
        "confirm_edit": "Ich aktualisiere {files} in {path}. Bestätigst du?",
        "updated": "Auf Version {version} aktualisiert.",
        "llm_error": "Ich konnte das KI-Modell nicht erreichen.",
        "claude_missing": "Ich habe Claude Code nicht gefunden.",
        "claude_login": "Claude Code ist nicht mit deinem Konto verbunden; melde dich in den Notchly-Einstellungen an.",
        "claude_limit": "Das Nutzungslimit deines Claude-Abos ist erreicht.",
        "claude_error": "Claude Code hat nicht geantwortet.",
        "tool_limit": "Ich habe die maximale Zahl an Schritten erreicht und konnte die Aufgabe nicht beenden. Bitte formuliere die Anfrage neu.",
        "yes": ["ja", "bestätige", "klar", "ok", "okay", "mach"],
        "no": ["nein", "abbrechen", "stopp", "nicht"],
        "actions": {
            "computer": "Bediene den Computer", "open_app": "Öffne App", "close_app": "Schließe App", "web_search": "Suche",
            "open_url": "Öffne Seite", "open_folder": "Öffne Ordner", "set_volume": "Lautstärke",
            "create_project": "Projekt erstellen", "edit_project_files": "Code bearbeiten",
            "media_control": "Medien", "take_screenshot": "Bildschirmfoto", "lock_screen": "Sperre",
            "run_command": "Führe aus", "read_file": "Datei lesen", "read_page": "Seite lesen", "write_file": "Datei speichern",
        },
        "aliases": {"browser": "browser", "terminal": "terminal", "dateien": "files",
                    "einstellungen": "settings", "rechner": "calculator"},
    },
    "it": {
        "listening": "Ascolto", "thinking": "Penso", "speaking": "Parlo",
        "transcribing": "Trascrivo", "confirm_label": "Confermi?", "understanding": "Capisco",
        "confirm_run": "Sto per eseguire il comando: {command}. Confermi?",
        "confirm_key": "Sto per premere {keys}. Confermi?",
        "confirm_close": "Posso chiudere {app}?",
        "project_location": "In quale cartella devo salvare il progetto? Indica il percorso completo o il nome di una cartella personale.",
        "confirm_project": "Creo {name} in {path}. Confermi?",
        "confirm_edit": "Aggiorno {files} in {path}. Confermi?",
        "updated": "Aggiornato alla versione {version}.",
        "llm_error": "Non sono riuscito a contattare il modello di IA.",
        "claude_missing": "Non ho trovato Claude Code installato.",
        "claude_login": "Claude Code non è collegato al tuo account; accedi dalle impostazioni di Notchly.",
        "claude_limit": "Hai raggiunto il limite di utilizzo del tuo abbonamento Claude.",
        "claude_error": "Claude Code non ha risposto.",
        "tool_limit": "Ho raggiunto il limite di passaggi senza completare l'attività. Riformula la richiesta.",
        "yes": ["si", "sì", "confermo", "certo", "ok", "vai"],
        "no": ["no", "annulla", "ferma"],
        "actions": {
            "computer": "Uso il computer", "open_app": "Apro app", "close_app": "Chiudo app", "web_search": "Cerco",
            "open_url": "Apro sito", "open_folder": "Apro cartella", "set_volume": "Volume",
            "create_project": "Creo progetto", "edit_project_files": "Modifico codice",
            "media_control": "Media", "take_screenshot": "Cattura", "lock_screen": "Blocco",
            "run_command": "Eseguo", "read_file": "Lettura file", "read_page": "Lettura pagina", "write_file": "Salvataggio file",
        },
        "aliases": {"browser": "browser", "terminale": "terminal", "file": "files",
                    "impostazioni": "settings", "calcolatrice": "calculator"},
    },
}

# Palavras usadas para achar apps genéricos nos arquivos .desktop (Categories)
GENERIC_APPS = {
    "browser": ["WebBrowser"],
    "terminal": ["TerminalEmulator"],
    "files": ["FileManager"],
    "settings": ["Settings"],
    "calculator": ["Calculator"],
    "editor": ["TextEditor"],
}


def strings_for(language):
    return STRINGS.get(language.split("-")[0], STRINGS["en"])


def default_phrase(language, name):
    prefix = LANGUAGES[language]["wake_prefix"]
    return f"{prefix} {name}".strip()
