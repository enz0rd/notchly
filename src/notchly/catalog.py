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
        "reminder_due": "Lembrete: {text}.",
        "reminder_late": "Lembrete atrasado, das {time}: {text}.",
        "timer": "seu timer",
        "timer_done": "O timer terminou.",
        "alert_memory": "A memória está em {value} por cento.",
        "alert_disk": "O disco {name} está {value} por cento cheio.",
        "alert_temp": "A temperatura da {name} está em {value} graus.",
        "confirm_delete": "Posso apagar {what}?",
        "confirm_remember": "Posso guardar na memória: {text}?",
        "yes": ["sim", "confirmo", "confirma", "pode", "claro", "manda", "ok", "beleza", "positivo"],
        "no": ["nao", "não", "cancela", "cancelar", "pare", "negativo"],
        "actions": {
            "reminder": "Lembrete", "calendar": "Agenda", "notes": "Notas", "routine": "Rotina", "preferences": "Memória", "alerts": "Alertas", "action_history": "Histórico",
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
        "reminder_due": "Reminder: {text}.",
        "reminder_late": "Missed reminder from {time}: {text}.",
        "timer": "your timer",
        "timer_done": "The timer is done.",
        "alert_memory": "Memory is at {value} percent.",
        "alert_disk": "Disk {name} is {value} percent full.",
        "alert_temp": "The {name} temperature is {value} degrees.",
        "confirm_delete": "May I delete {what}?",
        "confirm_remember": "Should I remember this: {text}?",
        "yes": ["yes", "yeah", "confirm", "sure", "ok", "okay", "go", "do"],
        "no": ["no", "cancel", "stop", "don't", "nope"],
        "actions": {
            "reminder": "Reminder", "calendar": "Calendar", "notes": "Notes", "routine": "Routine", "preferences": "Memory", "alerts": "Alerts", "action_history": "History",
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
        "reminder_due": "Recordatorio: {text}.",
        "reminder_late": "Recordatorio atrasado, de las {time}: {text}.",
        "timer": "tu temporizador",
        "timer_done": "El temporizador ha terminado.",
        "alert_memory": "La memoria está al {value} por ciento.",
        "alert_disk": "El disco {name} está lleno al {value} por ciento.",
        "alert_temp": "La temperatura de la {name} es de {value} grados.",
        "confirm_delete": "¿Puedo borrar {what}?",
        "confirm_remember": "¿Guardo esto en la memoria: {text}?",
        "yes": ["si", "sí", "confirmo", "claro", "vale", "ok", "dale"],
        "no": ["no", "cancela", "cancelar", "para"],
        "actions": {
            "reminder": "Recordatorio", "calendar": "Agenda", "notes": "Notas", "routine": "Rutina", "preferences": "Memoria", "alerts": "Alertas", "action_history": "Historial",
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
        "reminder_due": "Rappel : {text}.",
        "reminder_late": "Rappel manqué, de {time} : {text}.",
        "timer": "ton minuteur",
        "timer_done": "Le minuteur est terminé.",
        "alert_memory": "La mémoire est à {value} pour cent.",
        "alert_disk": "Le disque {name} est plein à {value} pour cent.",
        "alert_temp": "La température du {name} est de {value} degrés.",
        "confirm_delete": "Puis-je supprimer {what} ?",
        "confirm_remember": "Dois-je retenir ceci : {text} ?",
        "yes": ["oui", "confirme", "vas", "ok", "daccord", "d'accord"],
        "no": ["non", "annule", "annuler", "arrête"],
        "actions": {
            "reminder": "Rappel", "calendar": "Agenda", "notes": "Notes", "routine": "Routine", "preferences": "Mémoire", "alerts": "Alertes", "action_history": "Historique",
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
        "reminder_due": "Erinnerung: {text}.",
        "reminder_late": "Verpasste Erinnerung von {time}: {text}.",
        "timer": "dein Timer",
        "timer_done": "Der Timer ist abgelaufen.",
        "alert_memory": "Der Arbeitsspeicher ist zu {value} Prozent belegt.",
        "alert_disk": "Das Laufwerk {name} ist zu {value} Prozent voll.",
        "alert_temp": "Die Temperatur der {name} beträgt {value} Grad.",
        "confirm_delete": "Darf ich {what} löschen?",
        "confirm_remember": "Soll ich mir das merken: {text}?",
        "yes": ["ja", "bestätige", "klar", "ok", "okay", "mach"],
        "no": ["nein", "abbrechen", "stopp", "nicht"],
        "actions": {
            "reminder": "Erinnerung", "calendar": "Kalender", "notes": "Notizen", "routine": "Routine", "preferences": "Gedächtnis", "alerts": "Warnungen", "action_history": "Verlauf",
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
        "reminder_due": "Promemoria: {text}.",
        "reminder_late": "Promemoria in ritardo, delle {time}: {text}.",
        "timer": "il tuo timer",
        "timer_done": "Il timer è terminato.",
        "alert_memory": "La memoria è al {value} per cento.",
        "alert_disk": "Il disco {name} è pieno al {value} per cento.",
        "alert_temp": "La temperatura della {name} è di {value} gradi.",
        "confirm_delete": "Posso eliminare {what}?",
        "confirm_remember": "Devo ricordare questo: {text}?",
        "yes": ["si", "sì", "confermo", "certo", "ok", "vai"],
        "no": ["no", "annulla", "ferma"],
        "actions": {
            "reminder": "Promemoria", "calendar": "Agenda", "notes": "Note", "routine": "Routine", "preferences": "Memoria", "alerts": "Avvisi", "action_history": "Cronologia",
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


# Textos do painel abaixo do notch
PANEL_STRINGS = {
    "pt": {"note_saved": "Nota salva", "new_item": "novo", "all_day": "Dia inteiro", "reminder_item": "lembrete", "empty_day": "Nada neste dia.",
           "reminders_title": "Lembretes", "agenda_title": "Agenda", "notes_title": "Notas", "memory_title": "Preferências memorizadas", "routines_title": "Rotinas", "history_title": "O que foi feito", "alert_title": "Aviso do computador", "delete": "Apagar?", "remember": "Memorizar?",
           "close": "Fechar", "approve": "Aprovar", "deny": "Recusar", "copy": "Copiar", "copied": "Copiado ✓",
           "system_title": "Uso do sistema", "cpu": "Processador", "memory": "Memória", "swap": "Swap",
           "vram": "VRAM", "disk": "Disco", "top": "Processos que mais usam",
           "command": "Executar comando?", "file": "Gravar arquivos?", "key": "Apertar teclas?",
           "close_app": "Fechar aplicativo?",
           "auto_hint": "Comando seguro: no modo automático (menu da bandeja) ele rodaria sem perguntar.",
           "danger": "Este comando pode alterar o sistema. Confira antes de aprovar.",
           "auto_title": "Ativar o modo automático?",
           "auto_question": "O assistente vai executar sem perguntar comandos de leitura (ls, df, git status…) e "
                            "escritas que só criam ou acrescentam arquivos na sua pasta pessoal, fora de pastas "
                            "ocultas. Também vai gravar os arquivos e projetos que você pedir sem confirmar.",
           "auto_detail": "Continuam pedindo confirmação: sudo, apagar (rm), sobrescrever arquivos com comandos, "
                          "qualquer coisa fora da sua pasta pessoal e comandos que ele não reconhece.",
           "auto_on": "Modo automático ativado.", "auto_off": "Modo automático desativado.",
           "process": "Processo", "uptime": "Ligado há", "load": "Carga"},
    "en": {"note_saved": "Note saved", "new_item": "new", "all_day": "All day", "reminder_item": "reminder", "empty_day": "Nothing on this day.",
           "reminders_title": "Reminders", "agenda_title": "Calendar", "notes_title": "Notes", "memory_title": "Memorized preferences", "routines_title": "Routines", "history_title": "What was done", "alert_title": "Computer warning", "delete": "Delete?", "remember": "Remember?",
           "close": "Close", "approve": "Approve", "deny": "Deny", "copy": "Copy", "copied": "Copied ✓",
           "system_title": "System usage", "cpu": "Processor", "memory": "Memory", "swap": "Swap",
           "vram": "VRAM", "disk": "Disk", "top": "Busiest processes",
           "command": "Run command?", "file": "Write files?", "key": "Press keys?", "close_app": "Close app?",
           "auto_hint": "Safe command: in automatic mode (tray menu) it would run without asking.",
           "danger": "This command may change the system. Check it before approving.",
           "auto_title": "Turn on automatic mode?",
           "auto_question": "The assistant will run read-only commands (ls, df, git status…) and writes that only "
                            "create or append files inside your home folder, outside hidden folders, without "
                            "asking. It will also save the files and projects you ask for without confirming.",
           "auto_detail": "Still asked every time: sudo, deleting (rm), overwriting files with commands, anything "
                          "outside your home folder and commands it does not recognize.",
           "auto_on": "Automatic mode on.", "auto_off": "Automatic mode off.",
           "process": "Process", "uptime": "Up", "load": "Load"},
    "es": {"note_saved": "Nota guardada", "new_item": "nuevo", "all_day": "Todo el día", "reminder_item": "recordatorio", "empty_day": "Nada este día.",
           "reminders_title": "Recordatorios", "agenda_title": "Agenda", "notes_title": "Notas", "memory_title": "Preferencias guardadas", "routines_title": "Rutinas", "history_title": "Lo que se hizo", "alert_title": "Aviso del equipo", "delete": "¿Borrar?", "remember": "¿Memorizar?",
           "close": "Cerrar", "approve": "Aprobar", "deny": "Rechazar", "copy": "Copiar", "copied": "Copiado ✓",
           "system_title": "Uso del sistema", "cpu": "Procesador", "memory": "Memoria", "swap": "Swap",
           "vram": "VRAM", "disk": "Disco", "top": "Procesos que más usan",
           "command": "¿Ejecutar comando?", "file": "¿Guardar archivos?", "key": "¿Pulsar teclas?",
           "close_app": "¿Cerrar aplicación?",
           "auto_hint": "Comando seguro: en modo automático (menú de la bandeja) se ejecutaría sin preguntar.",
           "danger": "Este comando puede cambiar el sistema. Revísalo antes de aprobar.",
           "auto_title": "¿Activar el modo automático?",
           "auto_question": "El asistente ejecutará sin preguntar comandos de lectura (ls, df, git status…) y "
                            "escrituras que solo crean o añaden archivos en tu carpeta personal, fuera de carpetas "
                            "ocultas. También guardará los archivos y proyectos que pidas sin confirmar.",
           "auto_detail": "Siguen pidiendo confirmación: sudo, borrar (rm), sobrescribir archivos con comandos, "
                          "cualquier cosa fuera de tu carpeta personal y comandos que no reconoce.",
           "auto_on": "Modo automático activado.", "auto_off": "Modo automático desactivado.",
           "process": "Proceso", "uptime": "Encendido hace", "load": "Carga"},
    "fr": {"note_saved": "Note enregistrée", "new_item": "nouveau", "all_day": "Toute la journée", "reminder_item": "rappel", "empty_day": "Rien ce jour-là.",
           "reminders_title": "Rappels", "agenda_title": "Agenda", "notes_title": "Notes", "memory_title": "Préférences mémorisées", "routines_title": "Routines", "history_title": "Ce qui a été fait", "alert_title": "Alerte de l'ordinateur", "delete": "Supprimer ?", "remember": "Mémoriser ?",
           "close": "Fermer", "approve": "Approuver", "deny": "Refuser", "copy": "Copier", "copied": "Copié ✓",
           "system_title": "Utilisation du système", "cpu": "Processeur", "memory": "Mémoire", "swap": "Swap",
           "vram": "VRAM", "disk": "Disque", "top": "Processus les plus gourmands",
           "command": "Exécuter la commande ?", "file": "Enregistrer les fichiers ?", "key": "Appuyer sur les touches ?",
           "close_app": "Fermer l'application ?",
           "auto_hint": "Commande sûre : en mode automatique (menu de la barre) elle s'exécuterait sans demander.",
           "danger": "Cette commande peut modifier le système. Vérifie-la avant d'approuver.",
           "auto_title": "Activer le mode automatique ?",
           "auto_question": "L'assistant exécutera sans demander les commandes de lecture (ls, df, git status…) et "
                            "les écritures qui ne font que créer ou compléter des fichiers dans ton dossier personnel, "
                            "hors dossiers cachés. Il enregistrera aussi les fichiers et projets demandés sans confirmer.",
           "auto_detail": "Toujours demandé : sudo, suppression (rm), écrasement de fichiers par commande, tout ce "
                          "qui est hors de ton dossier personnel et les commandes qu'il ne reconnaît pas.",
           "auto_on": "Mode automatique activé.", "auto_off": "Mode automatique désactivé.",
           "process": "Processus", "uptime": "Allumé depuis", "load": "Charge"},
    "de": {"note_saved": "Notiz gespeichert", "new_item": "neu", "all_day": "Ganztägig", "reminder_item": "Erinnerung", "empty_day": "Nichts an diesem Tag.",
           "reminders_title": "Erinnerungen", "agenda_title": "Kalender", "notes_title": "Notizen", "memory_title": "Gemerkte Vorlieben", "routines_title": "Routinen", "history_title": "Was getan wurde", "alert_title": "Warnung des Computers", "delete": "Löschen?", "remember": "Merken?",
           "close": "Schließen", "approve": "Erlauben", "deny": "Ablehnen", "copy": "Kopieren",
           "copied": "Kopiert ✓", "system_title": "Systemauslastung", "cpu": "Prozessor", "memory": "Arbeitsspeicher",
           "swap": "Swap", "vram": "VRAM", "disk": "Datenträger", "top": "Prozesse mit der höchsten Last",
           "command": "Befehl ausführen?", "file": "Dateien speichern?", "key": "Tasten drücken?",
           "close_app": "App schließen?",
           "auto_hint": "Sicherer Befehl: im automatischen Modus (Tray-Menü) liefe er ohne Nachfrage.",
           "danger": "Dieser Befehl kann das System verändern. Prüfe ihn vor dem Erlauben.",
           "auto_title": "Automatischen Modus einschalten?",
           "auto_question": "Der Assistent führt Lesebefehle (ls, df, git status…) und Schreibvorgänge, die nur "
                            "Dateien in deinem Home-Ordner außerhalb versteckter Ordner anlegen oder ergänzen, ohne "
                            "Nachfrage aus. Gewünschte Dateien und Projekte speichert er ebenfalls ohne Bestätigung.",
           "auto_detail": "Weiterhin mit Nachfrage: sudo, Löschen (rm), Überschreiben per Befehl, alles außerhalb "
                          "deines Home-Ordners und Befehle, die er nicht kennt.",
           "auto_on": "Automatischer Modus an.", "auto_off": "Automatischer Modus aus.",
           "process": "Prozess", "uptime": "Läuft seit", "load": "Last"},
    "it": {"note_saved": "Nota salvata", "new_item": "nuovo", "all_day": "Tutto il giorno", "reminder_item": "promemoria", "empty_day": "Niente in questo giorno.",
           "reminders_title": "Promemoria", "agenda_title": "Agenda", "notes_title": "Note", "memory_title": "Preferenze memorizzate", "routines_title": "Routine", "history_title": "Cosa è stato fatto", "alert_title": "Avviso del computer", "delete": "Eliminare?", "remember": "Memorizzare?",
           "close": "Chiudi", "approve": "Approva", "deny": "Rifiuta", "copy": "Copia", "copied": "Copiato ✓",
           "system_title": "Uso del sistema", "cpu": "Processore", "memory": "Memoria", "swap": "Swap",
           "vram": "VRAM", "disk": "Disco", "top": "Processi che usano di più",
           "command": "Eseguire il comando?", "file": "Salvare i file?", "key": "Premere i tasti?",
           "close_app": "Chiudere l'app?",
           "auto_hint": "Comando sicuro: in modalità automatica (menu della barra) partirebbe senza chiedere.",
           "danger": "Questo comando può modificare il sistema. Controllalo prima di approvare.",
           "auto_title": "Attivare la modalità automatica?",
           "auto_question": "L'assistente eseguirà senza chiedere i comandi di lettura (ls, df, git status…) e le "
                            "scritture che creano o aggiungono file solo nella tua cartella personale, fuori dalle "
                            "cartelle nascoste. Salverà anche i file e i progetti richiesti senza conferma.",
           "auto_detail": "Chiedono sempre conferma: sudo, eliminare (rm), sovrascrivere file con comandi, tutto ciò "
                          "che è fuori dalla cartella personale e i comandi che non riconosce.",
           "auto_on": "Modalità automatica attivata.", "auto_off": "Modalità automatica disattivata.",
           "process": "Processo", "uptime": "Acceso da", "load": "Carico"},
}


def panel_strings(language):
    return PANEL_STRINGS.get(language.split("-")[0], PANEL_STRINGS["en"])


def strings_for(language):
    return STRINGS.get(language.split("-")[0], STRINGS["en"])


def default_phrase(language, name):
    prefix = LANGUAGES[language]["wake_prefix"]
    return f"{prefix} {name}".strip()
