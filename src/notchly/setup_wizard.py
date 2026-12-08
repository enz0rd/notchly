#!/usr/bin/python3
"""
Instalador interativo (GTK4) do assistente de voz.

Roda no Python do sistema. Tarefas que precisam das bibliotecas embutidas
(validar vocabulário do Vosk, ouvir a voz) são feitas pelo Python da AppImage
via `run.py helper`.
"""

import array
import json
import locale
import math
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402


def load_fonts():
    """Fontes da identidade do Notchly (Bricolage Grotesque e Onest, licença OFL), só para
    este processo. Precisa rodar antes de o GTK medir qualquer texto."""
    import ctypes
    folder = Path(__file__).resolve().parent / "fonts"
    try:
        fontconfig = ctypes.CDLL("libfontconfig.so.1")
        fontconfig.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    except (OSError, AttributeError):
        return
    for font in sorted(folder.glob("*.ttf")):
        fontconfig.FcConfigAppFontAddFile(None, str(font).encode())


load_fonts()

from notchly import config  # noqa: E402
from notchly.catalog import (APP_ID, APP_NAME, APPIMAGE_NAME, DEDICATED_WAKE,  # noqa: E402
                               LANGUAGES, SUGGESTED_LLMS, WHISPER_MODELS, default_phrase)

APPDIR = Path(os.environ.get("NOTCHLY_APPDIR", Path(__file__).resolve().parents[3]))
SELF = os.environ.get("NOTCHLY_SELF", str(APPDIR / "AppRun"))
RUNNING_FROM_APPIMAGE = bool(os.environ.get("APPIMAGE"))
BUNDLED_PYTHON = APPDIR / "usr" / "python" / "bin" / "python3"
RUN_PY = APPDIR / "usr" / "app" / "run.py"
ICON = APPDIR / f"{APP_ID}.svg"
HOME = Path.home()


# ==========================================
# TEXTOS DO INSTALADOR
# ==========================================

UI = {
    "pt": {
        "title": "Notchly — configuração",
        "quick_title": "Notchly — nome e idioma",
        "back": "Voltar", "next": "Avançar", "install": "Instalar", "close": "Fechar", "apply": "Aplicar",
        "start_now": "Iniciar agora",
        "step_of": "Passo {n} de {total}", "listening": "Ouvindo", "setup_tag": "Configuração",
        "welcome_h": "Seu assistente de voz, rodando no seu PC",
        "welcome_p": ("Ele acorda quando você o chama, escuta até você terminar de falar e responde em voz alta "
                      "usando uma IA local (Ollama). Também abre aplicativos, pesquisa na internet e faz tarefas "
                      "no computador.\n\nNas próximas telas você escolhe o nome, o idioma, a voz e o modelo de IA. "
                      "Os modelos são baixados no final."),
        "name_h": "Nome e idioma",
        "language": "Idioma das respostas",
        "name": "Como você quer chamar a IA?",
        "phrase": "Frase de ativação",
        "phrase_hint_dedicated": "✓ Esta frase tem um detector dedicado (mais preciso).",
        "phrase_hint_vosk": "Esta frase usa reconhecimento genérico. Ao avançar eu confiro se as palavras são conhecidas.",
        "phrase_checking": "Baixando o modelo de reconhecimento do idioma ({size} MB) e conferindo as palavras…",
        "phrase_missing": ("Estas palavras não estão no vocabulário do idioma: {words}.\n"
                           "Tente escrever como se pronuncia, ou escolha outro nome."),
        "phrase_short": "Use pelo menos duas palavras ou um nome com 3+ letras (evita ativações por engano).",
        "voice_h": "Voz e microfone",
        "voice": "Voz",
        "preview": "Ouvir",
        "preview_text": "Olá! Eu sou {name}. Diga {phrase} quando precisar de mim.",
        "preview_dl": "Baixando a voz…",
        "mic": "Microfone",
        "mic_default": "Padrão do sistema",
        "mic_hint": "Fale algo: a barra deve se mexer.",
        "ai_h": "Inteligência artificial",
        "ollama_ok": "✓ Ollama encontrado ({version}).",
        "ollama_missing": "✗ Ollama não encontrado em {url}.",
        "ollama_install": "Instalar Ollama",
        "ollama_retry": "Verificar de novo",
        "ollama_installing": "Instalando o Ollama (vai pedir sua senha)…",
        "model": "Modelo de IA (Ollama)",
        "provider": "Cérebro da IA",
        "provider_ollama": "Ollama (local, no seu computador)",
        "provider_claude": "Claude Code instalado, com a sua conta Claude (experimental)",
        "claude_hint": "Usa o Claude Code oficial que você instalou e os limites da sua assinatura. O Notchly não vê nem guarda suas credenciais. O Claude usa as ferramentas do Notchly (pesquisar, ler páginas, arquivos, apps, área de trabalho da IA), com as mesmas confirmações por voz. Se ele falhar, o modelo local responde.",
        "claude_missing_ui": "✗ Claude Code não encontrado. Instale pelas instruções oficiais: {url}",
        "claude_logged_out": "Claude Code {version} encontrado, mas sem conta conectada.",
        "claude_ok": "✓ Claude Code {version} conectado (plano {plan}).",
        "claude_api": "✓ Claude Code {version} conectado com cobrança pela API (Console).",
        "claude_login_btn": "Entrar na conta (abre o terminal)",
        "claude_model": "Modelo do Claude",
        "claude_needed": "Instale o Claude Code e entre na sua conta, ou escolha o Ollama.",
        "model_hint": "Modelos já baixados aparecem primeiro. Modelos maiores respondem melhor, mas são mais lentos.",
        "whisper": "Precisão do reconhecimento de fala",
        "whisper_base": "Rápido (148 MB)",
        "whisper_small": "Equilibrado (488 MB)",
        "whisper_turbo": "Preciso (574 MB)",
        "options_h": "Opções",
        "autostart": "Iniciar junto com o sistema",
        "menu": "Adicionar ao menu de aplicativos",
        "commands": "Permitir comandos no terminal (sempre com confirmação por voz)",
        "computer": "Dar à IA uma área de trabalho própria (janela separada, com mouse e teclado só dela)",
        "auto_mode": "Modo automático: executar comandos seguros e gravar arquivos na pasta pessoal sem perguntar",
        "auto_mode_hint": "Leitura (ls, df, git status…) e escritas que só criam arquivos na sua pasta pessoal. sudo, rm, sobrescrever com comandos e qualquer coisa fora da pasta pessoal continuam pedindo confirmação.",
        "notch": "Mostrar o notch animado no topo da tela",
        "notch_missing": "O notch precisa de gtk4-layer-shell no sistema e de um ambiente KDE, Hyprland, Sway ou similar.",
        "auto_update": "Buscar e instalar atualizações automaticamente",
        "search_h": "Pesquisa na internet (opcional; sem isso usa o DuckDuckGo, que às vezes pede verificação)",
        "searxng": "Endereço de uma instância SearXNG (ex.: http://localhost:8888)",
        "brave_key": "Chave da API do Brave Search",
        "old_jarvis": "Desativar o Jarvis antigo que inicia com o sistema ({file})",
        "location": "A AppImage será copiada para {path}",
        "summary_h": "Pronto para instalar",
        "summary": ("Nome: {name}\nAtivação: “{phrase}”\nIdioma: {language}\nVoz: {voice}\n"
                    "Modelo de IA: {model}\nReconhecimento: {whisper}\n\nDownloads necessários: ~{mb} MB"),
        "installing_h": "Instalando…",
        "done_h": "Tudo pronto!",
        "done_p": "Diga “{phrase}” e comece a falar. O notch aparece no topo da tela enquanto {name} escuta.",
        "step_copy": "Copiando a AppImage", "step_whisper": "Baixando reconhecimento de fala",
        "step_voice": "Baixando a voz", "step_vosk": "Baixando o detector da frase",
        "step_ollama": "Baixando o modelo de IA", "step_files": "Criando atalhos e configuração",
        "error": "Erro: {error}",
        "ollama_needed": "Instale ou inicie o Ollama antes de continuar.",
        "configure": "Configurar",
    },
    "en": {
        "title": "Notchly setup",
        "quick_title": "Notchly — name and language",
        "back": "Back", "next": "Next", "install": "Install", "close": "Close", "apply": "Apply",
        "start_now": "Start now",
        "step_of": "Step {n} of {total}", "listening": "Listening", "setup_tag": "Setup",
        "welcome_h": "Your voice assistant, running on your PC",
        "welcome_p": ("It wakes up when you call it, listens until you finish speaking and answers out loud "
                      "using a local AI (Ollama). It can also open apps, search the web and do tasks on your "
                      "computer.\n\nIn the next screens you choose the name, language, voice and AI model. "
                      "Models are downloaded at the end."),
        "name_h": "Name and language",
        "language": "Reply language",
        "name": "What do you want to call the AI?",
        "phrase": "Wake phrase",
        "phrase_hint_dedicated": "✓ This phrase has a dedicated detector (more accurate).",
        "phrase_hint_vosk": "This phrase uses generic recognition. When you continue I'll check the words are known.",
        "phrase_checking": "Downloading the language recognition model ({size} MB) and checking the words…",
        "phrase_missing": ("These words aren't in the language vocabulary: {words}.\n"
                           "Try spelling them as they sound, or pick another name."),
        "phrase_short": "Use at least two words, or a name with 3+ letters (avoids false activations).",
        "voice_h": "Voice and microphone",
        "voice": "Voice",
        "preview": "Listen",
        "preview_text": "Hi! I'm {name}. Say {phrase} whenever you need me.",
        "preview_dl": "Downloading the voice…",
        "mic": "Microphone",
        "mic_default": "System default",
        "mic_hint": "Say something: the bar should move.",
        "ai_h": "Artificial intelligence",
        "ollama_ok": "✓ Ollama found ({version}).",
        "ollama_missing": "✗ Ollama not found at {url}.",
        "ollama_install": "Install Ollama",
        "ollama_retry": "Check again",
        "ollama_installing": "Installing Ollama (it will ask for your password)…",
        "model": "AI model (Ollama)",
        "provider": "AI brain",
        "provider_ollama": "Ollama (local, on your computer)",
        "provider_claude": "Installed Claude Code, with your Claude account (experimental)",
        "claude_hint": "Uses the official Claude Code you installed and your subscription's limits. Notchly never sees or stores your credentials. Claude uses Notchly's tools (search, read pages, files, apps, the AI desktop) with the same voice confirmations. If it fails, the local model answers.",
        "claude_missing_ui": "✗ Claude Code not found. Install it with the official instructions: {url}",
        "claude_logged_out": "Claude Code {version} found, but no account is signed in.",
        "claude_ok": "✓ Claude Code {version} signed in ({plan} plan).",
        "claude_api": "✓ Claude Code {version} signed in with API billing (Console).",
        "claude_login_btn": "Sign in (opens a terminal)",
        "claude_model": "Claude model",
        "claude_needed": "Install Claude Code and sign in, or choose Ollama.",
        "model_hint": "Models you already have are listed first. Bigger models answer better but are slower.",
        "whisper": "Speech recognition accuracy",
        "whisper_base": "Fast (148 MB)",
        "whisper_small": "Balanced (488 MB)",
        "whisper_turbo": "Accurate (574 MB)",
        "options_h": "Options",
        "autostart": "Start with the system",
        "menu": "Add to the application menu",
        "commands": "Allow terminal commands (always confirmed by voice)",
        "computer": "Give the AI its own desktop (a separate window with its own mouse and keyboard)",
        "auto_mode": "Automatic mode: run safe commands and save files in your home folder without asking",
        "auto_mode_hint": "Read-only commands (ls, df, git status…) and writes that only create files in your home folder. sudo, rm, overwriting with commands and anything outside your home folder are still confirmed.",
        "notch": "Show the animated notch at the top of the screen",
        "notch_missing": "The notch needs gtk4-layer-shell and a KDE, Hyprland, Sway or similar desktop.",
        "auto_update": "Check for and install updates automatically",
        "search_h": "Web search (optional; without it DuckDuckGo is used, which sometimes asks for verification)",
        "searxng": "SearXNG instance address (e.g. http://localhost:8888)",
        "brave_key": "Brave Search API key",
        "old_jarvis": "Disable the old Jarvis that starts with the system ({file})",
        "location": "The AppImage will be copied to {path}",
        "summary_h": "Ready to install",
        "summary": ("Name: {name}\nWake phrase: “{phrase}”\nLanguage: {language}\nVoice: {voice}\n"
                    "AI model: {model}\nRecognition: {whisper}\n\nDownloads needed: ~{mb} MB"),
        "installing_h": "Installing…",
        "done_h": "All set!",
        "done_p": "Say “{phrase}” and start talking. The notch shows at the top of the screen while {name} listens.",
        "step_copy": "Copying the AppImage", "step_whisper": "Downloading speech recognition",
        "step_voice": "Downloading the voice", "step_vosk": "Downloading the wake phrase detector",
        "step_ollama": "Downloading the AI model", "step_files": "Creating shortcuts and settings",
        "error": "Error: {error}",
        "ollama_needed": "Install or start Ollama before continuing.",
        "configure": "Configure",
    },
    "es": {
        "title": "Notchly — configuración",
        "quick_title": "Notchly — nombre e idioma",
        "back": "Atrás", "next": "Siguiente", "install": "Instalar", "close": "Cerrar", "apply": "Aplicar",
        "start_now": "Iniciar ahora",
        "step_of": "Paso {n} de {total}", "listening": "Escuchando", "setup_tag": "Configuración",
        "welcome_h": "Tu asistente de voz, funcionando en tu PC",
        "welcome_p": ("Se activa cuando lo llamas, escucha hasta que terminas de hablar y responde en voz alta "
                      "usando una IA local (Ollama). También abre aplicaciones, busca en internet y hace tareas "
                      "en el ordenador.\n\nEn las siguientes pantallas eliges el nombre, el idioma, la voz y el "
                      "modelo de IA. Los modelos se descargan al final."),
        "name_h": "Nombre e idioma",
        "language": "Idioma de las respuestas",
        "name": "¿Cómo quieres llamar a la IA?",
        "phrase": "Frase de activación",
        "phrase_hint_dedicated": "✓ Esta frase tiene un detector dedicado (más preciso).",
        "phrase_hint_vosk": "Esta frase usa reconocimiento genérico. Al continuar compruebo que las palabras sean conocidas.",
        "phrase_checking": "Descargando el modelo de reconocimiento del idioma ({size} MB) y comprobando las palabras…",
        "phrase_missing": ("Estas palabras no están en el vocabulario del idioma: {words}.\n"
                           "Prueba a escribirlas como se pronuncian, o elige otro nombre."),
        "phrase_short": "Usa al menos dos palabras o un nombre de 3+ letras (evita activaciones por error).",
        "voice_h": "Voz y micrófono",
        "voice": "Voz",
        "preview": "Escuchar",
        "preview_text": "¡Hola! Soy {name}. Di {phrase} cuando me necesites.",
        "preview_dl": "Descargando la voz…",
        "mic": "Micrófono",
        "mic_default": "Predeterminado del sistema",
        "mic_hint": "Di algo: la barra debería moverse.",
        "ai_h": "Inteligencia artificial",
        "ollama_ok": "✓ Ollama encontrado ({version}).",
        "ollama_missing": "✗ Ollama no encontrado en {url}.",
        "ollama_install": "Instalar Ollama",
        "ollama_retry": "Comprobar de nuevo",
        "ollama_installing": "Instalando Ollama (pedirá tu contraseña)…",
        "model": "Modelo de IA (Ollama)",
        "provider": "Cerebro de la IA",
        "provider_ollama": "Ollama (local, en tu computadora)",
        "provider_claude": "Claude Code instalado, con tu cuenta de Claude (experimental)",
        "claude_hint": "Usa el Claude Code oficial que instalaste y los límites de tu suscripción. Notchly no ve ni guarda tus credenciales. Claude usa las herramientas de Notchly (buscar, leer páginas, archivos, aplicaciones, el escritorio de la IA), con las mismas confirmaciones por voz. Si falla, responde el modelo local.",
        "claude_missing_ui": "✗ No se encontró Claude Code. Instálalo con las instrucciones oficiales: {url}",
        "claude_logged_out": "Claude Code {version} encontrado, pero sin cuenta conectada.",
        "claude_ok": "✓ Claude Code {version} conectado (plan {plan}).",
        "claude_api": "✓ Claude Code {version} conectado con facturación por API (Console).",
        "claude_login_btn": "Iniciar sesión (abre la terminal)",
        "claude_model": "Modelo de Claude",
        "claude_needed": "Instala Claude Code e inicia sesión, o elige Ollama.",
        "model_hint": "Los modelos ya descargados aparecen primero. Los más grandes responden mejor, pero son más lentos.",
        "whisper": "Precisión del reconocimiento de voz",
        "whisper_base": "Rápido (148 MB)",
        "whisper_small": "Equilibrado (488 MB)",
        "whisper_turbo": "Preciso (574 MB)",
        "options_h": "Opciones",
        "autostart": "Iniciar con el sistema",
        "menu": "Añadir al menú de aplicaciones",
        "commands": "Permitir comandos en la terminal (siempre con confirmación por voz)",
        "computer": "Dar a la IA su propio escritorio (ventana aparte, con ratón y teclado solo suyos)",
        "auto_mode": "Modo automático: ejecutar comandos seguros y guardar archivos en tu carpeta personal sin preguntar",
        "auto_mode_hint": "Lectura (ls, df, git status…) y escrituras que solo crean archivos en tu carpeta personal. sudo, rm, sobrescribir con comandos y todo lo de fuera de tu carpeta siguen pidiendo confirmación.",
        "notch": "Mostrar el notch animado en la parte superior de la pantalla",
        "notch_missing": "El notch necesita gtk4-layer-shell y un escritorio KDE, Hyprland, Sway o similar.",
        "auto_update": "Buscar e instalar actualizaciones automáticamente",
        "search_h": "Búsqueda en internet (opcional; sin esto se usa DuckDuckGo, que a veces pide verificación)",
        "searxng": "Dirección de una instancia SearXNG (ej.: http://localhost:8888)",
        "brave_key": "Clave de la API de Brave Search",
        "old_jarvis": "Desactivar el Jarvis antiguo que se inicia con el sistema ({file})",
        "location": "La AppImage se copiará a {path}",
        "summary_h": "Listo para instalar",
        "summary": ("Nombre: {name}\nActivación: “{phrase}”\nIdioma: {language}\nVoz: {voice}\n"
                    "Modelo de IA: {model}\nReconocimiento: {whisper}\n\nDescargas necesarias: ~{mb} MB"),
        "installing_h": "Instalando…",
        "done_h": "¡Todo listo!",
        "done_p": "Di “{phrase}” y empieza a hablar. El notch aparece arriba mientras {name} escucha.",
        "step_copy": "Copiando la AppImage", "step_whisper": "Descargando el reconocimiento de voz",
        "step_voice": "Descargando la voz", "step_vosk": "Descargando el detector de la frase",
        "step_ollama": "Descargando el modelo de IA", "step_files": "Creando accesos directos y configuración",
        "error": "Error: {error}",
        "ollama_needed": "Instala o inicia Ollama antes de continuar.",
        "configure": "Configurar",
    },
    "fr": {
        "title": "Notchly — configuration",
        "quick_title": "Notchly — nom et langue",
        "back": "Retour", "next": "Suivant", "install": "Installer", "close": "Fermer", "apply": "Appliquer",
        "start_now": "Démarrer maintenant",
        "step_of": "Étape {n} sur {total}", "listening": "À l'écoute", "setup_tag": "Configuration",
        "welcome_h": "Votre assistant vocal, sur votre PC",
        "welcome_p": ("Il se réveille quand vous l'appelez, écoute jusqu'à ce que vous ayez fini de parler et "
                      "répond à voix haute grâce à une IA locale (Ollama). Il ouvre aussi des applications, "
                      "cherche sur internet et effectue des tâches sur l'ordinateur.\n\nDans les écrans suivants, "
                      "vous choisissez le nom, la langue, la voix et le modèle d'IA. Les modèles sont "
                      "téléchargés à la fin."),
        "name_h": "Nom et langue",
        "language": "Langue des réponses",
        "name": "Comment voulez-vous appeler l'IA ?",
        "phrase": "Phrase d'activation",
        "phrase_hint_dedicated": "✓ Cette phrase a un détecteur dédié (plus précis).",
        "phrase_hint_vosk": "Cette phrase utilise une reconnaissance générique. En continuant, je vérifie que les mots sont connus.",
        "phrase_checking": "Téléchargement du modèle de reconnaissance de la langue ({size} Mo) et vérification des mots…",
        "phrase_missing": ("Ces mots ne sont pas dans le vocabulaire de la langue : {words}.\n"
                           "Essayez de les écrire comme ils se prononcent, ou choisissez un autre nom."),
        "phrase_short": "Utilisez au moins deux mots ou un nom de 3+ lettres (évite les activations par erreur).",
        "voice_h": "Voix et microphone",
        "voice": "Voix",
        "preview": "Écouter",
        "preview_text": "Bonjour ! Je suis {name}. Dites {phrase} quand vous avez besoin de moi.",
        "preview_dl": "Téléchargement de la voix…",
        "mic": "Microphone",
        "mic_default": "Par défaut du système",
        "mic_hint": "Dites quelque chose : la barre doit bouger.",
        "ai_h": "Intelligence artificielle",
        "ollama_ok": "✓ Ollama trouvé ({version}).",
        "ollama_missing": "✗ Ollama introuvable à {url}.",
        "ollama_install": "Installer Ollama",
        "ollama_retry": "Vérifier à nouveau",
        "ollama_installing": "Installation d'Ollama (votre mot de passe sera demandé)…",
        "model": "Modèle d'IA (Ollama)",
        "provider": "Cerveau de l'IA",
        "provider_ollama": "Ollama (local, sur votre ordinateur)",
        "provider_claude": "Claude Code installé, avec votre compte Claude (expérimental)",
        "claude_hint": "Utilise le Claude Code officiel que vous avez installé et les limites de votre abonnement. Notchly ne voit ni ne conserve vos identifiants. Claude utilise les outils de Notchly (recherche, lecture de pages, fichiers, applications, bureau de l'IA), avec les mêmes confirmations vocales. En cas d'échec, le modèle local répond.",
        "claude_missing_ui": "✗ Claude Code introuvable. Installez-le avec les instructions officielles : {url}",
        "claude_logged_out": "Claude Code {version} trouvé, mais aucun compte connecté.",
        "claude_ok": "✓ Claude Code {version} connecté (forfait {plan}).",
        "claude_api": "✓ Claude Code {version} connecté avec facturation API (Console).",
        "claude_login_btn": "Se connecter (ouvre un terminal)",
        "claude_model": "Modèle Claude",
        "claude_needed": "Installez Claude Code et connectez-vous, ou choisissez Ollama.",
        "model_hint": "Les modèles déjà téléchargés apparaissent en premier. Les plus grands répondent mieux mais sont plus lents.",
        "whisper": "Précision de la reconnaissance vocale",
        "whisper_base": "Rapide (148 Mo)",
        "whisper_small": "Équilibré (488 Mo)",
        "whisper_turbo": "Précis (574 Mo)",
        "options_h": "Options",
        "autostart": "Démarrer avec le système",
        "menu": "Ajouter au menu des applications",
        "commands": "Autoriser les commandes du terminal (toujours confirmées à la voix)",
        "computer": "Donner à l'IA son propre bureau (fenêtre séparée, avec sa propre souris et son propre clavier)",
        "auto_mode": "Mode automatique : exécuter les commandes sûres et enregistrer les fichiers du dossier personnel sans demander",
        "auto_mode_hint": "Lecture (ls, df, git status…) et écritures qui ne font que créer des fichiers dans ton dossier personnel. sudo, rm, l'écrasement par commande et tout ce qui est hors du dossier restent confirmés.",
        "notch": "Afficher le notch animé en haut de l'écran",
        "notch_missing": "Le notch nécessite gtk4-layer-shell et un bureau KDE, Hyprland, Sway ou similaire.",
        "auto_update": "Rechercher et installer les mises à jour automatiquement",
        "search_h": "Recherche sur internet (facultatif ; sinon DuckDuckGo, qui demande parfois une vérification)",
        "searxng": "Adresse d'une instance SearXNG (ex. : http://localhost:8888)",
        "brave_key": "Clé de l'API Brave Search",
        "old_jarvis": "Désactiver l'ancien Jarvis qui démarre avec le système ({file})",
        "location": "L'AppImage sera copiée dans {path}",
        "summary_h": "Prêt à installer",
        "summary": ("Nom : {name}\nActivation : « {phrase} »\nLangue : {language}\nVoix : {voice}\n"
                    "Modèle d'IA : {model}\nReconnaissance : {whisper}\n\nTéléchargements nécessaires : ~{mb} Mo"),
        "installing_h": "Installation…",
        "done_h": "Tout est prêt !",
        "done_p": "Dites « {phrase} » et commencez à parler. Le notch apparaît en haut de l'écran pendant que {name} écoute.",
        "step_copy": "Copie de l'AppImage", "step_whisper": "Téléchargement de la reconnaissance vocale",
        "step_voice": "Téléchargement de la voix", "step_vosk": "Téléchargement du détecteur de la phrase",
        "step_ollama": "Téléchargement du modèle d'IA", "step_files": "Création des raccourcis et de la configuration",
        "error": "Erreur : {error}",
        "ollama_needed": "Installez ou démarrez Ollama avant de continuer.",
        "configure": "Configurer",
    },
    "de": {
        "title": "Notchly — Einrichtung",
        "quick_title": "Notchly — Name und Sprache",
        "back": "Zurück", "next": "Weiter", "install": "Installieren", "close": "Schließen", "apply": "Übernehmen",
        "start_now": "Jetzt starten",
        "step_of": "Schritt {n} von {total}", "listening": "Hört zu", "setup_tag": "Einrichtung",
        "welcome_h": "Dein Sprachassistent, direkt auf deinem PC",
        "welcome_p": ("Er wacht auf, wenn du ihn rufst, hört zu, bis du fertig gesprochen hast, und antwortet "
                      "laut mit einer lokalen KI (Ollama). Er öffnet auch Programme, sucht im Internet und "
                      "erledigt Aufgaben am Computer.\n\nIn den nächsten Schritten wählst du Name, Sprache, "
                      "Stimme und KI-Modell. Die Modelle werden am Ende heruntergeladen."),
        "name_h": "Name und Sprache",
        "language": "Sprache der Antworten",
        "name": "Wie soll die KI heißen?",
        "phrase": "Aktivierungsphrase",
        "phrase_hint_dedicated": "✓ Für diese Phrase gibt es einen eigenen Detektor (genauer).",
        "phrase_hint_vosk": "Diese Phrase nutzt allgemeine Erkennung. Beim Weiter prüfe ich, ob die Wörter bekannt sind.",
        "phrase_checking": "Lade das Erkennungsmodell der Sprache ({size} MB) und prüfe die Wörter…",
        "phrase_missing": ("Diese Wörter sind nicht im Wortschatz der Sprache: {words}.\n"
                           "Schreib sie so, wie man sie ausspricht, oder wähle einen anderen Namen."),
        "phrase_short": "Nutze mindestens zwei Wörter oder einen Namen mit 3+ Buchstaben (verhindert Fehlaktivierungen).",
        "voice_h": "Stimme und Mikrofon",
        "voice": "Stimme",
        "preview": "Anhören",
        "preview_text": "Hallo! Ich bin {name}. Sag {phrase}, wenn du mich brauchst.",
        "preview_dl": "Lade die Stimme herunter…",
        "mic": "Mikrofon",
        "mic_default": "Systemstandard",
        "mic_hint": "Sag etwas: Der Balken sollte sich bewegen.",
        "ai_h": "Künstliche Intelligenz",
        "ollama_ok": "✓ Ollama gefunden ({version}).",
        "ollama_missing": "✗ Ollama nicht gefunden unter {url}.",
        "ollama_install": "Ollama installieren",
        "ollama_retry": "Erneut prüfen",
        "ollama_installing": "Installiere Ollama (fragt nach deinem Passwort)…",
        "model": "KI-Modell (Ollama)",
        "provider": "KI-Gehirn",
        "provider_ollama": "Ollama (lokal, auf deinem Computer)",
        "provider_claude": "Installiertes Claude Code mit deinem Claude-Konto (experimentell)",
        "claude_hint": "Nutzt das offizielle Claude Code, das du installiert hast, und die Limits deines Abos. Notchly sieht und speichert deine Zugangsdaten nicht. Claude nutzt die Werkzeuge von Notchly (Suche, Seiten lesen, Dateien, Programme, den KI-Desktop) mit denselben Sprachbestätigungen. Fällt es aus, antwortet das lokale Modell.",
        "claude_missing_ui": "✗ Claude Code nicht gefunden. Installiere es nach der offiziellen Anleitung: {url}",
        "claude_logged_out": "Claude Code {version} gefunden, aber kein Konto angemeldet.",
        "claude_ok": "✓ Claude Code {version} angemeldet (Tarif {plan}).",
        "claude_api": "✓ Claude Code {version} mit API-Abrechnung (Console) angemeldet.",
        "claude_login_btn": "Anmelden (öffnet ein Terminal)",
        "claude_model": "Claude-Modell",
        "claude_needed": "Installiere Claude Code und melde dich an, oder wähle Ollama.",
        "model_hint": "Bereits heruntergeladene Modelle stehen oben. Größere Modelle antworten besser, sind aber langsamer.",
        "whisper": "Genauigkeit der Spracherkennung",
        "whisper_base": "Schnell (148 MB)",
        "whisper_small": "Ausgewogen (488 MB)",
        "whisper_turbo": "Genau (574 MB)",
        "options_h": "Optionen",
        "autostart": "Mit dem System starten",
        "menu": "Zum Anwendungsmenü hinzufügen",
        "commands": "Terminalbefehle erlauben (immer mit Sprachbestätigung)",
        "computer": "Der KI einen eigenen Desktop geben (separates Fenster mit eigener Maus und Tastatur)",
        "auto_mode": "Automatischer Modus: sichere Befehle ausführen und Dateien im Home-Ordner ohne Nachfrage speichern",
        "auto_mode_hint": "Lesebefehle (ls, df, git status…) und Schreibvorgänge, die nur Dateien im Home-Ordner anlegen. sudo, rm, Überschreiben per Befehl und alles außerhalb des Home-Ordners werden weiter bestätigt.",
        "notch": "Animierte Notch oben am Bildschirm anzeigen",
        "notch_missing": "Die Notch braucht gtk4-layer-shell und einen KDE-, Hyprland-, Sway- oder ähnlichen Desktop.",
        "auto_update": "Updates automatisch suchen und installieren",
        "search_h": "Websuche (optional; sonst wird DuckDuckGo verwendet, das manchmal eine Prüfung verlangt)",
        "searxng": "Adresse einer SearXNG-Instanz (z. B. http://localhost:8888)",
        "brave_key": "Brave-Search-API-Schlüssel",
        "old_jarvis": "Den alten Jarvis deaktivieren, der mit dem System startet ({file})",
        "location": "Die AppImage wird nach {path} kopiert",
        "summary_h": "Bereit zur Installation",
        "summary": ("Name: {name}\nAktivierung: „{phrase}“\nSprache: {language}\nStimme: {voice}\n"
                    "KI-Modell: {model}\nErkennung: {whisper}\n\nBenötigte Downloads: ~{mb} MB"),
        "installing_h": "Installiere…",
        "done_h": "Alles bereit!",
        "done_p": "Sag „{phrase}“ und fang an zu sprechen. Die Notch erscheint oben, während {name} zuhört.",
        "step_copy": "Kopiere die AppImage", "step_whisper": "Lade die Spracherkennung herunter",
        "step_voice": "Lade die Stimme herunter", "step_vosk": "Lade den Phrasen-Detektor herunter",
        "step_ollama": "Lade das KI-Modell herunter", "step_files": "Erstelle Verknüpfungen und Einstellungen",
        "error": "Fehler: {error}",
        "ollama_needed": "Installiere oder starte Ollama, bevor du weitermachst.",
        "configure": "Einrichten",
    },
    "it": {
        "title": "Notchly — configurazione",
        "quick_title": "Notchly — nome e lingua",
        "back": "Indietro", "next": "Avanti", "install": "Installa", "close": "Chiudi", "apply": "Applica",
        "start_now": "Avvia ora",
        "step_of": "Passo {n} di {total}", "listening": "In ascolto", "setup_tag": "Configurazione",
        "welcome_h": "Il tuo assistente vocale, sul tuo PC",
        "welcome_p": ("Si attiva quando lo chiami, ascolta finché non hai finito di parlare e risponde a voce "
                      "usando un'IA locale (Ollama). Apre anche applicazioni, cerca su internet e svolge "
                      "attività sul computer.\n\nNelle prossime schermate scegli il nome, la lingua, la voce e "
                      "il modello di IA. I modelli vengono scaricati alla fine."),
        "name_h": "Nome e lingua",
        "language": "Lingua delle risposte",
        "name": "Come vuoi chiamare l'IA?",
        "phrase": "Frase di attivazione",
        "phrase_hint_dedicated": "✓ Questa frase ha un rilevatore dedicato (più preciso).",
        "phrase_hint_vosk": "Questa frase usa un riconoscimento generico. Proseguendo controllo che le parole siano conosciute.",
        "phrase_checking": "Scarico il modello di riconoscimento della lingua ({size} MB) e controllo le parole…",
        "phrase_missing": ("Queste parole non sono nel vocabolario della lingua: {words}.\n"
                           "Prova a scriverle come si pronunciano, o scegli un altro nome."),
        "phrase_short": "Usa almeno due parole o un nome di 3+ lettere (evita attivazioni per errore).",
        "voice_h": "Voce e microfono",
        "voice": "Voce",
        "preview": "Ascolta",
        "preview_text": "Ciao! Sono {name}. Di' {phrase} quando hai bisogno di me.",
        "preview_dl": "Scarico la voce…",
        "mic": "Microfono",
        "mic_default": "Predefinito di sistema",
        "mic_hint": "Di' qualcosa: la barra dovrebbe muoversi.",
        "ai_h": "Intelligenza artificiale",
        "ollama_ok": "✓ Ollama trovato ({version}).",
        "ollama_missing": "✗ Ollama non trovato su {url}.",
        "ollama_install": "Installa Ollama",
        "ollama_retry": "Controlla di nuovo",
        "ollama_installing": "Installo Ollama (verrà chiesta la password)…",
        "model": "Modello di IA (Ollama)",
        "provider": "Cervello dell'IA",
        "provider_ollama": "Ollama (locale, sul tuo computer)",
        "provider_claude": "Claude Code installato, con il tuo account Claude (sperimentale)",
        "claude_hint": "Usa il Claude Code ufficiale che hai installato e i limiti del tuo abbonamento. Notchly non vede né conserva le tue credenziali. Claude usa gli strumenti di Notchly (ricerca, lettura di pagine, file, applicazioni, desktop dell'IA), con le stesse conferme vocali. Se non funziona, risponde il modello locale.",
        "claude_missing_ui": "✗ Claude Code non trovato. Installalo con le istruzioni ufficiali: {url}",
        "claude_logged_out": "Claude Code {version} trovato, ma nessun account collegato.",
        "claude_ok": "✓ Claude Code {version} collegato (piano {plan}).",
        "claude_api": "✓ Claude Code {version} collegato con fatturazione API (Console).",
        "claude_login_btn": "Accedi (apre un terminale)",
        "claude_model": "Modello Claude",
        "claude_needed": "Installa Claude Code e accedi, oppure scegli Ollama.",
        "model_hint": "I modelli già scaricati compaiono per primi. Quelli più grandi rispondono meglio ma sono più lenti.",
        "whisper": "Precisione del riconoscimento vocale",
        "whisper_base": "Veloce (148 MB)",
        "whisper_small": "Bilanciato (488 MB)",
        "whisper_turbo": "Preciso (574 MB)",
        "options_h": "Opzioni",
        "autostart": "Avvia con il sistema",
        "menu": "Aggiungi al menu delle applicazioni",
        "commands": "Consenti comandi nel terminale (sempre con conferma vocale)",
        "computer": "Dai all'IA un desktop tutto suo (finestra separata, con mouse e tastiera propri)",
        "auto_mode": "Modalità automatica: eseguire i comandi sicuri e salvare i file nella cartella personale senza chiedere",
        "auto_mode_hint": "Lettura (ls, df, git status…) e scritture che creano solo file nella cartella personale. sudo, rm, sovrascrivere con comandi e tutto ciò che è fuori dalla cartella chiedono sempre conferma.",
        "notch": "Mostra il notch animato in cima allo schermo",
        "notch_missing": "Il notch richiede gtk4-layer-shell e un desktop KDE, Hyprland, Sway o simile.",
        "auto_update": "Cerca e installa gli aggiornamenti automaticamente",
        "search_h": "Ricerca su internet (facoltativa; altrimenti si usa DuckDuckGo, che a volte chiede una verifica)",
        "searxng": "Indirizzo di un'istanza SearXNG (es.: http://localhost:8888)",
        "brave_key": "Chiave dell'API di Brave Search",
        "old_jarvis": "Disattiva il vecchio Jarvis che si avvia con il sistema ({file})",
        "location": "L'AppImage verrà copiata in {path}",
        "summary_h": "Pronto per l'installazione",
        "summary": ("Nome: {name}\nAttivazione: “{phrase}”\nLingua: {language}\nVoce: {voice}\n"
                    "Modello di IA: {model}\nRiconoscimento: {whisper}\n\nDownload necessari: ~{mb} MB"),
        "installing_h": "Installazione…",
        "done_h": "Tutto pronto!",
        "done_p": "Di' “{phrase}” e inizia a parlare. Il notch appare in alto mentre {name} ascolta.",
        "step_copy": "Copio l'AppImage", "step_whisper": "Scarico il riconoscimento vocale",
        "step_voice": "Scarico la voce", "step_vosk": "Scarico il rilevatore della frase",
        "step_ollama": "Scarico il modello di IA", "step_files": "Creo collegamenti e impostazioni",
        "error": "Errore: {error}",
        "ollama_needed": "Installa o avvia Ollama prima di continuare.",
        "configure": "Configura",
    },
}


def ui_for(language):
    """Textos do instalador no idioma escolhido (pt-BR -> pt; desconhecido -> en)."""
    return UI.get((language or "en").split("-")[0].split("_")[0].lower(), UI["en"])


def system_language():
    """Idioma do sistema entre os suportados pela IA (para a primeira configuração)."""
    code = (locale.getlocale()[0] or os.environ.get("LANG", "en")).split(".")[0].replace("_", "-")
    prefix = code.split("-")[0].lower()
    return next((c for c in LANGUAGES if c.lower() == code.lower()), None) or \
        next((c for c in LANGUAGES if c.split("-")[0] == prefix), None)


T = ui_for(system_language())


# Mesma identidade do site (notchly.enz0rd.com): fundo azul-noite, cor do notch "ouvindo",
# títulos em Bricolage Grotesque, texto em Onest, botões em pílula e bordas finas.
CSS = """
window.wizard {
    background-color: #060912;
    background-image: radial-gradient(ellipse farthest-corner at 100% 0%, rgba(72,198,255,0.16), transparent 55%),
                      radial-gradient(ellipse farthest-corner at 0% 100%, rgba(167,150,255,0.12), transparent 50%);
    color: #eef2f8;
    font-family: Onest, Inter, Cantarell, sans-serif;
    font-size: 15px;
}
.wizard label { color: #c9d1e0; }
.wizard .heading { font-family: "Bricolage Grotesque", Onest, Inter, sans-serif; font-size: 30px;
    font-weight: 700; letter-spacing: -0.6px; color: #eef2f8; }
.wizard .eyebrow { font-size: 12px; font-weight: 600; letter-spacing: 1.4px; color: #48c6ff; }
.wizard .body { font-size: 15px; color: #c9d1e0; }
.wizard .lead { font-size: 16px; color: #c9d1e0; }
.wizard .hint { font-size: 13px; color: #9ea9bf; }
.wizard .ok { color: #5ee6a8; }
.wizard .bad { color: #ff8f8f; }
.wizard .field-label { font-size: 14px; font-weight: 600; color: #eef2f8; margin-top: 14px; margin-bottom: 2px; }

/* trilho lateral */
.wizard .rail { background-color: rgba(255,255,255,0.018); border-right: 1px solid rgba(206,220,255,0.08); }
.wizard .brand { font-family: "Bricolage Grotesque", Onest, sans-serif; font-size: 21px; font-weight: 700;
    letter-spacing: -0.4px; color: #eef2f8; }
.wizard .brand-tag { font-size: 13px; color: #9ea9bf; }
.wizard .step { padding: 9px 10px; border-radius: 12px; transition: background-color 250ms; }
.wizard .step.current { background-color: rgba(72,198,255,0.09); }
.wizard .step .step-title { font-size: 14px; color: #9ea9bf; }
.wizard .step.current .step-title { color: #eef2f8; font-weight: 600; }
.wizard .step.done .step-title { color: #c9d1e0; }
.wizard .step-dot { min-width: 26px; min-height: 26px; border-radius: 999px; font-size: 12px; font-weight: 700;
    color: #9ea9bf; border: 1px solid rgba(206,220,255,0.18); }
.wizard .step.current .step-dot { color: #03121c; background-color: #48c6ff; border-color: #48c6ff;
    box-shadow: 0 0 18px rgba(72,198,255,0.55); }
.wizard .step.done .step-dot { color: #48c6ff; background-color: rgba(72,198,255,0.12);
    border-color: rgba(72,198,255,0.35); }
.wizard .site { font-size: 12px; color: #6f7a92; }

/* barra de navegação */
.wizard .nav { border-top: 1px solid rgba(206,220,255,0.08); }

/* botões em pílula */
.wizard button.pill { border-radius: 999px; min-height: 42px; padding: 0 22px; font-weight: 600; font-size: 15px;
    color: #eef2f8; background-color: rgba(255,255,255,0.03); background-image: none;
    border: 1px solid rgba(206,220,255,0.18); box-shadow: none;
    transition: background-color 200ms, border-color 200ms, box-shadow 200ms; }
.wizard button.pill:hover { background-color: rgba(255,255,255,0.08); border-color: rgba(206,220,255,0.28); }
.wizard button.pill.small { min-height: 36px; padding: 0 16px; font-size: 14px; }
.wizard button.pill.primary { color: #03121c; background-color: #48c6ff; border-color: #48c6ff;
    box-shadow: 0 8px 20px -10px rgba(0,0,0,0.8); }
.wizard button.pill.primary:hover { background-color: #6ad2ff; border-color: #6ad2ff;
    box-shadow: 0 0 0 4px rgba(72,198,255,0.16), 0 8px 20px -10px rgba(0,0,0,0.8); }
.wizard button.pill:disabled { opacity: 0.45; }
.wizard button label, .wizard switch label { color: inherit; }

/* campos */
.wizard entry, .wizard dropdown > button, .wizard combobox > box > entry, .wizard combobox > box > button,
.wizard passwordentry {
    min-height: 42px; border-radius: 12px; color: #eef2f8; background-color: rgba(255,255,255,0.035);
    background-image: none; border: 1px solid rgba(206,220,255,0.12); box-shadow: none; outline: none;
    transition: border-color 200ms, box-shadow 200ms, background-color 200ms; }
.wizard entry, .wizard passwordentry { padding: 0 14px; }
.wizard dropdown > button { padding: 0 14px; }
.wizard entry:hover, .wizard dropdown > button:hover, .wizard combobox > box > button:hover,
.wizard passwordentry:hover { border-color: rgba(206,220,255,0.22); background-color: rgba(255,255,255,0.05); }
.wizard entry:focus-within, .wizard passwordentry:focus-within, .wizard combobox > box > entry:focus-within {
    border-color: #48c6ff; box-shadow: 0 0 0 3px rgba(72,198,255,0.18); }
.wizard passwordentry > text, .wizard passwordentry entry { border: none; box-shadow: none; background: none;
    min-height: 0; padding: 0; }
.wizard combobox > box > entry { border-top-right-radius: 0; border-bottom-right-radius: 0; border-right-width: 0; }
.wizard combobox > box > button { border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 0 12px; }
.wizard entry selection, .wizard text selection { background-color: rgba(72,198,255,0.35); }
.wizard popover > contents { background-color: #0e1424; border: 1px solid rgba(206,220,255,0.18);
    border-radius: 14px; box-shadow: 0 24px 60px -24px rgba(0,0,0,0.95); padding: 6px; }
.wizard popover listview, .wizard popover modelbutton { background: none; }
.wizard popover listview > row, .wizard popover modelbutton { border-radius: 9px; padding: 8px 10px; color: #c9d1e0; }
.wizard popover listview > row:hover, .wizard popover modelbutton:hover { background-color: rgba(255,255,255,0.06); }
.wizard popover listview > row:selected { background-color: rgba(72,198,255,0.16); color: #eef2f8; }

/* interruptores e cartões de opções */
.wizard .card { background-color: rgba(14,20,36,0.72); border: 1px solid rgba(206,220,255,0.10);
    border-radius: 18px; }
.wizard .setting { padding: 14px 18px; }
.wizard .setting.sep { border-top: 1px solid rgba(206,220,255,0.07); }
.wizard .setting-title { font-size: 15px; color: #eef2f8; }
.wizard .setting:disabled .setting-title, .wizard .setting:disabled .hint { color: #5d6780; }
.wizard switch { min-width: 46px; min-height: 26px; border-radius: 999px; border: none; padding: 0;
    background-color: rgba(255,255,255,0.12); background-image: none; box-shadow: none; transition: background-color 220ms; }
.wizard switch:checked { background-color: #48c6ff; }
.wizard switch:disabled { opacity: 0.45; }
.wizard switch > slider { min-width: 20px; min-height: 20px; margin: 3px; border-radius: 999px; border: none;
    background-color: #eef2f8; background-image: none; box-shadow: 0 2px 6px rgba(0,0,0,0.45); }
.wizard switch:checked > slider { background-color: #03121c; }
.wizard switch image { opacity: 0; }
.wizard .section-label { font-size: 12px; font-weight: 600; letter-spacing: 1.2px; color: #9ea9bf;
    margin-top: 22px; margin-bottom: 8px; }

/* barras */
.wizard progressbar > trough, .wizard levelbar > trough { min-height: 6px; border-radius: 999px; border: none;
    background-color: rgba(255,255,255,0.06); background-image: none; box-shadow: none; padding: 0; }
.wizard progressbar > trough > progress { min-height: 6px; border-radius: 999px; border: none;
    background-color: #48c6ff; background-image: linear-gradient(90deg, #48c6ff, #5ee6a8); }
.wizard levelbar > trough > block { min-height: 6px; border-radius: 999px; border: none; }
.wizard levelbar > trough > block.filled { background-color: #48c6ff;
    background-image: linear-gradient(90deg, #48c6ff, #5ee6a8); }
.wizard levelbar > trough > block.empty { background-color: transparent; }

/* resumo e instalação */
.wizard .kv-key { font-size: 14px; color: #9ea9bf; }
.wizard .kv-value { font-size: 15px; color: #eef2f8; font-weight: 500; }
.wizard .kv { padding: 13px 18px; }
.wizard .kv.sep { border-top: 1px solid rgba(206,220,255,0.07); }
.wizard .total { font-size: 14px; color: #9ea9bf; margin-top: 14px; }
.wizard .status-icon { min-width: 24px; min-height: 24px; border-radius: 999px; font-size: 12px; font-weight: 700;
    color: #6f7a92; border: 1px solid rgba(206,220,255,0.15); }
.wizard .status-icon.run { color: #48c6ff; border-color: #48c6ff; box-shadow: 0 0 14px rgba(72,198,255,0.45); }
.wizard .status-icon.ok { color: #03121c; background-color: #5ee6a8; border-color: #5ee6a8; }
.wizard .status-icon.skip { color: #9ea9bf; }
.wizard .status-icon.fail { color: #ffffff; background-color: #e5484d; border-color: #e5484d; }
.wizard .install-title { font-size: 15px; color: #c9d1e0; }
.wizard .error-box { background-color: rgba(229,72,77,0.10); border: 1px solid rgba(229,72,77,0.35);
    border-radius: 14px; padding: 12px 16px; color: #ffb4b4; }

/* palco do notch (boas-vindas e fim) */
.wizard .stage { border-radius: 22px; border: 1px solid rgba(206,220,255,0.10);
    background-color: #070b16;
    background-image: radial-gradient(ellipse farthest-side at 50% 0%, rgba(72,198,255,0.22), transparent 80%); }
.wizard .stage.speak { background-image: radial-gradient(ellipse farthest-side at 50% 0%, rgba(94,230,168,0.20), transparent 80%); }
.wizard .orb { min-width: 72px; min-height: 72px; border-radius: 999px;
    background-image: radial-gradient(circle at 35% 30%, #ffffff, #48c6ff 40%, #1b3f8f 100%);
    box-shadow: 0 0 40px rgba(72,198,255,0.45); }
.wizard scrollbar { background: none; border: none; }
.wizard scrollbar slider { background-color: rgba(255,255,255,0.16); min-width: 6px; border-radius: 999px; border: none; }
"""


# ==========================================
# UTILITÁRIOS
# ==========================================

def bundled(*args):
    """Roda um helper no Python da AppImage e devolve o JSON."""
    out = subprocess.run([str(BUNDLED_PYTHON), "-s", "-E", str(RUN_PY), "helper", *args],
                         capture_output=True, text=True, env=config.clean_env())
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (out.stderr or out.stdout)[-400:]}


def download(url, dest, progress=None):
    """Baixa para .part e renomeia no fim. Pula se já existir."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    request = Request(url, headers={"User-Agent": f"{APP_ID}-installer"})
    with urlopen(request, timeout=60) as response, open(part, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    part.replace(dest)
    return dest


def extract_zip(zip_path, target_dir):
    target_dir = Path(target_dir).resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            path = (target_dir / member).resolve()
            if not str(path).startswith(str(target_dir) + os.sep) and path != target_dir:
                raise ValueError(f"Arquivo inseguro no zip: {member}")
        archive.extractall(target_dir)


def ensure_vosk(language, progress=None):
    info = LANGUAGES[language]["vosk"]
    model_dir = config.vosk_path(info["name"])
    if model_dir.is_dir():
        return model_dir
    zip_path = config.MODELS_DIR / "vosk" / (info["name"] + ".zip")
    download(info["url"], zip_path, progress)
    extract_zip(zip_path, model_dir.parent)
    zip_path.unlink(missing_ok=True)
    return model_dir


def ensure_voice(voice, progress=None):
    """Baixa os arquivos da voz. O progresso é contado só nos arquivos grandes."""
    files = config.voice_files(voice)
    big = [(url, dest) for url, dest in files if dest.suffix == ".onnx"]
    for url, dest in files:
        if (url, dest) not in big:
            download(url, dest)
    for i, (url, dest) in enumerate(big):
        step = None
        if progress:
            step = lambda f, i=i: progress((i + f) / len(big))
        download(url, dest, step)


def ollama_get(url, path, timeout=3):
    with urlopen(url.rstrip("/") + path, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def old_jarvis_autostart():
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "autostart"
    found = []
    if folder.is_dir():
        for path in folder.glob("*.desktop"):
            if path.name == f"{APP_ID}.desktop":
                continue
            text = path.read_text(errors="ignore")
            if ("jarvis-voz" in text or "jarvis_voice" in text) and "Hidden=true" not in text:
                found.append(path)
    return found


def layer_shell_available():
    try:
        out = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True).stdout
    except OSError:
        return False
    return "libgtk4-layer-shell" in out


def auto_phrase(language, name):
    """Frase sugerida: usa o detector dedicado quando o nome for Jarvis."""
    if name.strip().lower() == "jarvis":
        return "hey jarvis"
    return default_phrase(language, name.strip()).lower()


def label(text, css=None, wrap=True, xalign=0.0):
    widget = Gtk.Label(label=text, xalign=xalign)
    widget.set_wrap(wrap)
    if css:
        for c in css.split():
            widget.add_css_class(c)
    return widget


def pill(text, primary=False, small=False):
    """Botão em pílula, como no site."""
    button = Gtk.Button(label=text)
    button.add_css_class("pill")
    if primary:
        button.add_css_class("primary")
    if small:
        button.add_css_class("small")
    return button


def setting_row(text, active, hint=None, sensitive=True, first=False):
    """Linha de opção com interruptor. Devolve (linha, interruptor); o interruptor tem a
    mesma API (get_active/set_active/"active") que o CheckButton de antes."""
    row = Gtk.Box(spacing=16)
    row.add_css_class("setting")
    if not first:
        row.add_css_class("sep")
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True, valign=Gtk.Align.CENTER)
    texts.append(label(text, "setting-title"))
    if hint:
        texts.append(label(hint, "hint"))
    row.append(texts)
    switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER, sensitive=sensitive)
    row.append(switch)
    # o texto acompanha o interruptor quando ele fica indisponível
    switch.bind_property("sensitive", row, "sensitive", 2)   # SYNC_CREATE
    click = Gtk.GestureClick()
    click.connect("released", lambda *_: switch.get_sensitive() and switch.set_active(not switch.get_active()))
    texts.add_controller(click)
    return row, switch


def card():
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.add_css_class("card")
    return box


def logo_path():
    for path in (ICON, Path(__file__).resolve().parent.parent / "notchly.svg"):
        if path.exists():
            return path
    return None


def notch_stage(state, text):
    """O notch de verdade (notch.py), animado, num palco: o mesmo visual do topo da tela.
    Sem gtk4-layer-shell instalado o módulo não carrega, e o palco mostra o orbe."""
    stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.FILL)
    stage.add_css_class("stage")
    if state == "speaking":
        stage.add_css_class("speak")
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from notch import Notch   # noqa: E402
    except (ImportError, ValueError):
        orb = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=34, margin_bottom=34)
        orb.add_css_class("orb")
        stage.append(orb)
        return stage
    widget = Notch()
    widget.set_halign(Gtk.Align.CENTER)
    widget.set_content_height(96)
    widget.set_state(state, text)
    stage.append(widget)
    started = time.monotonic()

    def speak():
        # voz sintética só para a onda se mexer; para quando a janela é refeita/fechada
        if widget.get_root() is None:
            return GLib.SOURCE_REMOVE
        if widget.get_mapped():
            t = time.monotonic() - started
            syllable = max(0.0, math.sin(t * 7.3)) * (0.55 + 0.45 * math.sin(t * 1.7))
            widget.set_level(10 ** ((syllable * 34 - 46) / 20))
        return GLib.SOURCE_CONTINUE
    GLib.timeout_add(70, speak)
    return stage


def string_dropdown(items, selected=0):
    dropdown = Gtk.DropDown.new_from_strings(items)
    dropdown.set_selected(selected)
    return dropdown


# ==========================================
# MEDIDOR DE MICROFONE
# ==========================================

class MicMeter:

    def __init__(self, on_level):
        self.on_level = on_level
        self.proc = None

    def start(self, target):
        self.stop()
        cmd = ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16"]
        if target:
            cmd += ["--target", target]
        try:
            self.proc = subprocess.Popen(cmd + ["-"], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env=config.clean_env())
        except OSError:
            return
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        while proc.poll() is None:
            data = proc.stdout.read(3200)
            if not data:
                break
            samples = array.array("h", data[: len(data) // 2 * 2])
            rms = math.sqrt(sum(s * s for s in samples) / max(len(samples), 1)) / 32768
            db = 20 * math.log10(max(rms, 1e-6))
            GLib.idle_add(self.on_level, min(max((db + 60) / 50, 0.0), 1.0))

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc = None


# ==========================================
# JANELA
# ==========================================

class Wizard(Gtk.ApplicationWindow):

    def __init__(self, app, quick=False):
        global T
        # quick: só nome, frase, idioma e voz (aberto pela bandeja com o Notchly rodando)
        self.quick = quick and config.is_configured()
        self.cfg = config.load()
        if not config.is_configured():
            # Primeira vez: começa no idioma do sistema, se a IA o suporta
            language = system_language()
            if language:
                self.cfg["language"] = language
                self.cfg["wake_phrase"] = auto_phrase(language, self.cfg["name"])
        # A interface acompanha o idioma escolhido para a IA
        T = ui_for(self.cfg["language"])
        super().__init__(application=app, title=T["quick_title"] if self.quick else T["title"])
        self.add_css_class("wizard")
        self.set_default_size(920, 640)

        # A frase acompanha o nome enquanto for a frase padrão
        self.phrase_edited = self.cfg["wake_phrase"] != auto_phrase(self.cfg["language"], self.cfg["name"])
        self.ollama_ok = False
        self.busy = False
        self.mics = []
        self.meter = MicMeter(self.on_mic_level)

        # Depuração: NOTCHLY_WIZARD_PAGE=n abre direto numa página
        self.index = int(os.environ.get("NOTCHLY_WIZARD_PAGE", 0))
        self.build()
        self.connect("close-request", self.on_close)

    def build(self):
        """Monta a janela com os textos de T (de novo quando o idioma muda)."""
        root = Gtk.Box()
        self.set_child(root)
        self.wrappers = {}

        # trilho lateral: marca e etapas
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, width_request=250)
        rail.add_css_class("rail")
        brand = Gtk.Box(spacing=12, margin_top=28, margin_start=24, margin_end=24, margin_bottom=26)
        logo = logo_path()
        if logo:
            image = Gtk.Image.new_from_file(str(logo))
            image.set_pixel_size(38)
            brand.append(image)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        names.append(label(APP_NAME, "brand", wrap=False))
        names.append(label(T["setup_tag"], "brand-tag", wrap=False))
        brand.append(names)
        rail.append(brand)
        self.steps_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=14, margin_end=14)
        self.steps_bar.add_css_class("steps")
        rail.append(self.steps_bar)
        rail.append(Gtk.Box(vexpand=True))
        rail.append(label("notchly.enz0rd.com", "site", wrap=False, xalign=0.0))
        rail.get_last_child().set_margin_start(24)
        rail.get_last_child().set_margin_bottom(22)
        root.append(rail)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        root.append(main)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               transition_duration=320, vexpand=True)
        main.append(self.stack)

        nav = Gtk.Box(spacing=12)
        nav.add_css_class("nav")
        for side in ("start", "end"):
            getattr(nav, f"set_margin_{side}")(0)
        inner = Gtk.Box(spacing=12, hexpand=True, margin_top=16, margin_bottom=18, margin_start=40, margin_end=40)
        nav.append(inner)
        self.back_btn = pill(T["back"])
        self.back_btn.connect("clicked", lambda *_: self.go(-1))
        self.status = label("", "hint bad")
        self.status.set_hexpand(True)
        self.status.set_valign(Gtk.Align.CENTER)
        self.next_btn = pill(T["next"], primary=True)
        self.next_btn.connect("clicked", lambda *_: self.go(+1))
        inner.append(self.back_btn)
        inner.append(self.status)
        inner.append(self.next_btn)
        main.append(nav)

        self.pages = [
            ("welcome", self.page_welcome()),
            ("name", self.page_name()),
            ("voice", self.page_voice()),
            ("ai", self.page_ai()),
            ("options", self.page_options()),
            ("summary", self.page_summary()),
            ("install", self.page_install()),
            ("done", self.page_done()),
        ]
        if self.quick:
            self.pages = [p for p in self.pages if p[0] in ("name", "voice", "install")]
            self.steps_bar.set_visible(False)
            self.check_ollama()          # preenche os modelos instalados
        for name, widget in self.pages:
            self.stack.add_named(self.wrappers.get(widget, widget), name)
        self.show_page()

    def switch_ui_language(self):
        """Refaz a janela no idioma escolhido, mantendo tudo o que já foi preenchido."""
        global T
        if not hasattr(self, "options_ready"):
            return GLib.SOURCE_REMOVE
        kept = {"autostart": self.autostart_cb.get_active(), "menu": self.menu_cb.get_active(),
                "old": self.old_cb.get_active() if self.old_cb else None}
        self.cfg = self.collect()
        T = ui_for(self.cfg["language"])
        self.set_title(T["quick_title"] if self.quick else T["title"])
        self.meter.stop()
        self.mics = []          # "Padrão do sistema" também muda de idioma
        self.build()
        self.autostart_cb.set_active(kept["autostart"])
        self.menu_cb.set_active(kept["menu"])
        if self.old_cb is not None and kept["old"] is not None:
            self.old_cb.set_active(kept["old"])
        if getattr(self, "installed_models", None):
            for name in self.installed_models:
                self.model_entry.append_text(name)
        return GLib.SOURCE_REMOVE

    # ---------- páginas ----------

    STEP_PAGES = ("name", "voice", "ai", "options", "summary")

    def page(self, heading, key=None):
        """Página com rolagem (as opções passam da altura da janela)."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                      margin_top=34, margin_bottom=24, margin_start=40, margin_end=40)
        if key in self.STEP_PAGES and not self.quick:
            box.append(label(T["step_of"].format(n=self.STEP_PAGES.index(key) + 1,
                                                 total=len(self.STEP_PAGES)).upper(), "eyebrow"))
        title = label(heading, "heading")
        title.set_margin_bottom(6)
        box.append(title)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroll.set_child(box)
        self.wrappers[box] = scroll
        return box

    def page_welcome(self):
        box = self.page(T["welcome_h"])
        box.prepend(notch_stage("listening", T["listening"]))
        box.get_first_child().set_margin_bottom(22)
        box.append(label(T["welcome_p"], "lead"))
        return box

    def page_name(self):
        box = self.page(T["name_h"], "name")
        codes = list(LANGUAGES)
        self.lang_codes = codes
        current = codes.index(self.cfg["language"]) if self.cfg["language"] in codes else 0
        box.append(label(T["language"], "field-label"))
        self.lang_dd = string_dropdown([LANGUAGES[c]["label"] for c in codes], current)
        self.lang_dd.connect("notify::selected", self.on_language_changed)
        box.append(self.lang_dd)

        box.append(label(T["name"], "field-label"))
        self.name_entry = Gtk.Entry(text=self.cfg["name"])
        self.name_entry.connect("changed", self.on_name_changed)
        box.append(self.name_entry)

        box.append(label(T["phrase"], "field-label"))
        self.phrase_entry = Gtk.Entry(text=self.cfg["wake_phrase"])
        self.phrase_entry.connect("changed", self.on_phrase_changed)
        box.append(self.phrase_entry)
        self.phrase_hint = label("", "hint")
        box.append(self.phrase_hint)
        self.update_phrase_hint()
        return box

    def page_voice(self):
        box = self.page(T["voice_h"], "voice")
        box.append(label(T["voice"], "field-label"))
        row = Gtk.Box(spacing=8)
        self.voice_dd = Gtk.DropDown()
        self.voice_dd.set_hexpand(True)
        row.append(self.voice_dd)
        self.preview_btn = pill("▶  " + T["preview"])
        self.preview_btn.connect("clicked", self.on_preview)
        row.append(self.preview_btn)
        box.append(row)
        self.voice_progress = Gtk.ProgressBar(visible=False)
        box.append(self.voice_progress)
        self.fill_voices()

        box.append(label(T["mic"], "field-label"))
        self.mic_dd = Gtk.DropDown()
        self.mic_dd.connect("notify::selected", lambda *_: self.restart_meter())
        box.append(self.mic_dd)
        self.level = Gtk.LevelBar(min_value=0, max_value=1, margin_top=8)
        box.append(self.level)
        box.append(label(T["mic_hint"], "hint"))
        return box

    def page_ai(self):
        box = self.page(T["ai_h"], "ai")
        box.append(label(T["provider"], "field-label"))
        self.provider_keys = ["ollama", "claude_code"]
        current = self.cfg.get("ai_provider", "ollama")
        self.provider_dd = string_dropdown([T["provider_ollama"], T["provider_claude"]],
                                           self.provider_keys.index(current) if current in self.provider_keys else 0)
        self.provider_dd.connect("notify::selected", lambda *_: self.on_provider_changed())
        box.append(self.provider_dd)

        # Claude Code do usuário: o login é feito pelo próprio CLI, num terminal
        self.claude_ok = False
        self.claude_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=4)
        self.claude_label = label("", "body")
        self.claude_label.set_selectable(True)
        self.claude_box.append(self.claude_label)
        claude_row = Gtk.Box(spacing=8, margin_top=4)
        self.claude_login_btn = pill(T["claude_login_btn"], small=True)
        self.claude_login_btn.connect("clicked", self.on_claude_login)
        claude_retry = pill(T["ollama_retry"], small=True)
        claude_retry.connect("clicked", lambda *_: self.check_claude())
        claude_row.append(self.claude_login_btn)
        claude_row.append(claude_retry)
        self.claude_box.append(claude_row)
        self.claude_box.append(label(T["claude_model"], "field-label"))
        self.claude_model_entry = Gtk.ComboBoxText.new_with_entry()
        for alias in ("sonnet", "opus", "haiku"):
            self.claude_model_entry.append_text(alias)
        self.claude_model_entry.get_child().set_text(self.cfg.get("claude_code_model") or "sonnet")
        self.claude_box.append(self.claude_model_entry)
        self.claude_box.append(label(T["claude_hint"], "hint"))
        self.claude_box.set_visible(current == "claude_code")
        box.append(self.claude_box)

        self.ollama_label = label("", "body")
        self.ollama_label.set_margin_top(8)
        box.append(self.ollama_label)
        row = Gtk.Box(spacing=8)
        self.ollama_install_btn = pill(T["ollama_install"], small=True)
        self.ollama_install_btn.connect("clicked", self.on_install_ollama)
        retry = pill(T["ollama_retry"], small=True)
        retry.connect("clicked", lambda *_: self.check_ollama())
        row.append(self.ollama_install_btn)
        row.append(retry)
        box.append(row)

        box.append(label(T["model"], "field-label"))
        self.model_entry = Gtk.ComboBoxText.new_with_entry()
        self.model_entry.get_child().set_text(self.cfg["ollama_model"])
        box.append(self.model_entry)
        box.append(label(T["model_hint"], "hint"))

        box.append(label(T["whisper"], "field-label"))
        self.whisper_keys = list(WHISPER_MODELS)
        self.whisper_dd = string_dropdown([T[f"whisper_{k}"] for k in self.whisper_keys],
                                          self.whisper_keys.index(self.cfg["whisper_model"]))
        box.append(self.whisper_dd)
        return box

    def page_options(self):
        box = self.page(T["options_h"], "options")
        # Ao reconfigurar, mantém o que já estava instalado
        first = not config.is_configured()
        config_home = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
        data_home = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
        has_layer = layer_shell_available()
        system = card()
        row, self.autostart_cb = setting_row(
            T["autostart"], first or (config_home / "autostart" / f"{APP_ID}.desktop").exists(), first=True)
        system.append(row)
        row, self.menu_cb = setting_row(
            T["menu"], first or (data_home / "applications" / f"{APP_ID}.desktop").exists())
        system.append(row)
        row, self.notch_cb = setting_row(T["notch"], self.cfg["notch"] and has_layer,
                                         hint=None if has_layer else T["notch_missing"], sensitive=has_layer)
        system.append(row)
        row, self.update_cb = setting_row(T["auto_update"], self.cfg.get("auto_update", True))
        system.append(row)
        box.append(system)

        actions = card()
        actions.set_margin_top(14)
        row, self.commands_cb = setting_row(T["commands"], self.cfg["allow_commands"], first=True)
        actions.append(row)
        row, self.auto_cb = setting_row(T["auto_mode"], self.cfg.get("auto_mode", False), hint=T["auto_mode_hint"])
        self.commands_cb.bind_property("active", self.auto_cb, "sensitive", 2)  # SYNC_CREATE
        actions.append(row)
        row, self.computer_cb = setting_row(T["computer"], self.cfg.get("computer_control", True))
        actions.append(row)
        box.append(actions)

        box.append(label(T["search_h"], "hint", wrap=True))
        box.get_last_child().set_margin_top(18)
        self.searxng_entry = Gtk.Entry(text=self.cfg.get("searxng_url", ""), placeholder_text=T["searxng"])
        self.brave_entry = Gtk.PasswordEntry(text=self.cfg.get("brave_api_key", ""), show_peek_icon=True,
                                             placeholder_text=T["brave_key"])
        self.searxng_entry.set_margin_top(6)
        self.brave_entry.set_margin_top(8)
        box.append(self.searxng_entry)
        box.append(self.brave_entry)

        self.old_autostart = old_jarvis_autostart()
        self.old_cb = None
        if self.old_autostart:
            old = card()
            old.set_margin_top(14)
            row, self.old_cb = setting_row(
                T["old_jarvis"].format(file=", ".join(p.name for p in self.old_autostart)), first, first=True)
            old.append(row)
            box.append(old)

        if RUNNING_FROM_APPIMAGE:
            box.append(label(T["location"].format(path=self.install_path()), "hint"))
            box.get_last_child().set_margin_top(14)
        self.options_ready = True
        return box

    def page_summary(self):
        box = self.page(T["summary_h"], "summary")
        self.summary_card = card()
        box.append(self.summary_card)
        self.summary_total = label("", "total")
        box.append(self.summary_total)
        return box

    def page_install(self):
        box = self.page(T["installing_h"])
        self.install_rows = {}
        rows = card()
        for i, key in enumerate(("copy", "whisper", "voice", "vosk", "ollama", "files")):
            row = Gtk.Box(spacing=14)
            row.add_css_class("kv")
            if i:
                row.add_css_class("sep")
            icon = Gtk.Label(label=str(i + 1), valign=Gtk.Align.CENTER)
            icon.add_css_class("status-icon")
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, valign=Gtk.Align.CENTER)
            title = label(T[f"step_{key}"], "install-title")
            bar = Gtk.ProgressBar()
            texts.append(title)
            texts.append(bar)
            row.append(icon)
            row.append(texts)
            rows.append(row)
            self.install_rows[key] = (row, title, bar, icon)
        box.append(rows)
        self.install_error = label("", "error-box")
        self.install_error.set_margin_top(14)
        self.install_error.set_selectable(True)
        self.install_error.set_visible(False)
        box.append(self.install_error)
        return box

    def page_done(self):
        box = self.page(T["done_h"])
        box.prepend(notch_stage("speaking", self.cfg["name"]))
        box.get_first_child().set_margin_bottom(22)
        self.done_label = label("", "lead")
        box.append(self.done_label)
        return box

    # ---------- navegação ----------

    def show_page(self):
        name, _ = self.pages[self.index]
        self.stack.set_visible_child_name(name)
        self.status.set_text("")
        self.back_btn.set_visible(self.index > 0 and name not in ("welcome", "install", "done"))
        self.next_btn.set_visible(name != "install")
        upcoming = self.pages[self.index + 1][0] if self.index + 1 < len(self.pages) else ""
        if upcoming == "install":
            self.next_btn.set_label(T["apply"] if self.quick else T["install"])
        else:
            self.next_btn.set_label(T["start_now"] if name == "done" else T["next"])

        child = self.steps_bar.get_first_child()
        while child:
            self.steps_bar.remove(child)
            child = self.steps_bar.get_first_child()
        for i, key in enumerate(self.STEP_PAGES):
            item = Gtk.Box(spacing=12)
            item.add_css_class("step")
            step = i + 1   # as etapas são as páginas 1..5 (0 é a de boas-vindas)
            done = self.index > step
            dot = Gtk.Label(label="✓" if done else str(step), valign=Gtk.Align.CENTER)
            dot.add_css_class("step-dot")
            item.append(dot)
            item.append(label(T[f"{key}_h"], "step-title", wrap=False))
            if step == self.index:
                item.add_css_class("current")
            elif done:
                item.add_css_class("done")
            self.steps_bar.append(item)

        if name == "voice":
            self.fill_mics()
            self.restart_meter()
        else:
            self.meter.stop()
        if name == "ai":
            self.check_ollama()
            if self.provider() == "claude_code":
                self.check_claude()
        if name == "summary":
            self.fill_summary()
        if name == "install":
            self.start_install()

    def go(self, step):
        if self.busy:
            return
        name, _ = self.pages[self.index]
        if step > 0:
            if name == "done":
                self.start_assistant()
                self.get_application().quit()
                return
            if name == "name" and not self.validate_name():
                return
            if name == "ai" and self.provider() == "claude_code" and not self.claude_ok:
                self.status.set_text(T["claude_needed"])
                return
            if name == "ai" and self.provider() == "ollama" and not self.ollama_ok:
                self.status.set_text(T["ollama_needed"])
                return
        self.index = max(0, min(self.index + step, len(self.pages) - 1))
        self.show_page()

    def on_close(self, *_):
        self.meter.stop()
        return False

    # ---------- nome e frase ----------

    def language(self):
        return self.lang_codes[self.lang_dd.get_selected()]

    def on_language_changed(self, *_):
        if not self.phrase_edited:
            self.set_phrase(auto_phrase(self.language(), self.name_entry.get_text().strip()))
        self.fill_voices()
        self.update_phrase_hint()
        if ui_for(self.language()) is not T:
            # Fora do sinal: a janela é refeita e este seletor é substituído
            GLib.idle_add(self.switch_ui_language)

    def on_name_changed(self, *_):
        if not self.phrase_edited:
            self.set_phrase(auto_phrase(self.language(), self.name_entry.get_text().strip()))

    def set_phrase(self, text):
        self._setting_phrase = True
        self.phrase_entry.set_text(text.lower())
        self._setting_phrase = False

    def on_phrase_changed(self, *_):
        if not getattr(self, "_setting_phrase", False):
            self.phrase_edited = True
        self.update_phrase_hint()

    def phrase(self):
        return " ".join(self.phrase_entry.get_text().lower().split())

    def update_phrase_hint(self):
        dedicated = self.phrase() in DEDICATED_WAKE
        self.phrase_hint.set_text(T["phrase_hint_dedicated"] if dedicated else T["phrase_hint_vosk"])
        self.phrase_hint.remove_css_class("bad")

    def validate_name(self):
        phrase, name = self.phrase(), self.name_entry.get_text().strip()
        if not name:
            return False
        if phrase in DEDICATED_WAKE:
            return True
        if len(phrase.split()) < 2 and len(phrase) < 3:
            self.phrase_hint.set_text(T["phrase_short"])
            self.phrase_hint.add_css_class("bad")
            return False

        language = self.language()
        size = LANGUAGES[language]["vosk"]["size_mb"]
        self.phrase_hint.set_text(T["phrase_checking"].format(size=size))
        self.busy = True
        self.next_btn.set_sensitive(False)

        def work():
            try:
                model_dir = ensure_vosk(language)
                result = bundled("check-words", str(model_dir), phrase)
            except Exception as error:
                result = {"error": str(error)}
            GLib.idle_add(done, result)

        def done(result):
            self.busy = False
            self.next_btn.set_sensitive(True)
            if "error" in result:
                self.phrase_hint.set_text(T["error"].format(error=result["error"]))
                self.phrase_hint.add_css_class("bad")
            elif result["missing"]:
                self.phrase_hint.set_text(T["phrase_missing"].format(words=", ".join(result["missing"])))
                self.phrase_hint.add_css_class("bad")
            else:
                self.phrase_hint.set_text("✓")
                self.index += 1
                self.show_page()

        threading.Thread(target=work, daemon=True).start()
        return False

    # ---------- voz e microfone ----------

    def voices(self):
        return LANGUAGES[self.language()]["voices"]

    def fill_voices(self):
        voices = self.voices()
        ids = [v["id"] for v in voices]
        self.voice_dd.set_model(Gtk.StringList.new([v["label"] for v in voices]))
        self.voice_dd.set_selected(ids.index(self.cfg["voice"]) if self.cfg["voice"] in ids else 0)

    def voice(self):
        return self.voices()[self.voice_dd.get_selected()]

    def on_preview(self, *_):
        voice = self.voice()
        text = T["preview_text"].format(name=self.name_entry.get_text().strip(), phrase=self.phrase())
        self.preview_btn.set_sensitive(False)
        self.voice_progress.set_visible(True)
        self.voice_progress.set_fraction(0.0)
        self.status.set_text(T["preview_dl"])

        def work():
            try:
                ensure_voice(voice, lambda f: GLib.idle_add(self.voice_progress.set_fraction, f))
                GLib.idle_add(self.status.set_text, "")
                result = bundled("preview-voice", voice["id"], text, self.language())
            except Exception as error:
                result = {"error": str(error)}
            GLib.idle_add(done, result)

        def done(result):
            self.preview_btn.set_sensitive(True)
            self.voice_progress.set_visible(False)
            if "error" in result:
                self.status.set_text(T["error"].format(error=result["error"][:120]))
            else:
                self.voice_progress.set_fraction(1.0)

        threading.Thread(target=work, daemon=True).start()

    def fill_mics(self):
        if self.mics:
            return
        try:
            out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5,
                                 env=config.clean_env()).stdout
            nodes = json.loads(out)
        except Exception:
            nodes = []
        self.mics = [("", T["mic_default"])]
        for node in nodes:
            props = node.get("info", {}).get("props", {}) or {}
            if props.get("media.class") == "Audio/Source":
                self.mics.append((props.get("node.name", ""), props.get("node.description", "")))
        names = [m[0] for m in self.mics]
        self.mic_dd.set_model(Gtk.StringList.new([m[1] for m in self.mics]))
        current = self.cfg.get("microphone", "")
        self.mic_dd.set_selected(names.index(current) if current in names else 0)

    def microphone(self):
        if not self.mics:
            return self.cfg.get("microphone", "")
        return self.mics[self.mic_dd.get_selected()][0]

    def restart_meter(self):
        if self.pages[self.index][0] == "voice" and self.mics:
            self.meter.start(self.microphone())

    def on_mic_level(self, value):
        current = self.level.get_value()
        self.level.set_value(value if value > current else current * 0.85 + value * 0.15)
        return False

    # ---------- IA ----------

    def check_ollama(self):
        url = self.cfg["ollama_url"]

        def work():
            try:
                version = ollama_get(url, "/api/version").get("version", "?")
                models = [m["name"] for m in ollama_get(url, "/api/tags").get("models", [])]
                GLib.idle_add(done, version, models)
            except Exception:
                GLib.idle_add(done, None, [])

        def done(version, models):
            self.ollama_ok = version is not None
            if self.ollama_ok:
                self.ollama_label.set_text(T["ollama_ok"].format(version=version))
                self.ollama_label.add_css_class("ok")
                self.ollama_label.remove_css_class("bad")
            else:
                self.ollama_label.set_text(T["ollama_missing"].format(url=url))
                self.ollama_label.add_css_class("bad")
            self.ollama_install_btn.set_visible(not self.ollama_ok and shutil.which("ollama") is None)
            self.model_entry.remove_all()
            for name in models + [m for m in SUGGESTED_LLMS if m not in models]:
                self.model_entry.append_text(name)
            self.installed_models = models

        threading.Thread(target=work, daemon=True).start()

    def on_install_ollama(self, *_):
        self.ollama_label.set_text(T["ollama_installing"])
        self.ollama_install_btn.set_sensitive(False)

        def work():
            subprocess.run(["pkexec", "sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"],
                           env=config.clean_env())
            time.sleep(2)
            GLib.idle_add(self.check_ollama)
            GLib.idle_add(self.ollama_install_btn.set_sensitive, True)

        threading.Thread(target=work, daemon=True).start()

    def model(self):
        return self.model_entry.get_child().get_text().strip() or SUGGESTED_LLMS[0]

    def provider(self):
        return self.provider_keys[self.provider_dd.get_selected()]

    def claude_model(self):
        return self.claude_model_entry.get_child().get_text().strip() or "sonnet"

    def on_provider_changed(self):
        claude = self.provider() == "claude_code"
        self.claude_box.set_visible(claude)
        self.status.set_text("")
        if claude:
            self.check_claude()

    def check_claude(self, then=None):
        from notchly import claude_code

        setting = self.cfg.get("claude_code_executable", "")

        def work():
            GLib.idle_add(done, claude_code.diagnose(setting))

        def done(info):
            self.claude_ok = info["installed"] and info["logged_in"]
            version = info.get("version") or "?"
            if not info["installed"]:
                text = T["claude_missing_ui"].format(url=claude_code.INSTALL_URL)
            elif not info["logged_in"]:
                text = T["claude_logged_out"].format(version=version)
            elif info["method"] == "claude.ai":
                text = T["claude_ok"].format(version=version, plan=info["plan"] or "?")
            else:
                text = T["claude_api"].format(version=version)
            self.claude_label.set_text(text)
            for css, on in (("ok", self.claude_ok), ("bad", not self.claude_ok)):
                (self.claude_label.add_css_class if on else self.claude_label.remove_css_class)(css)
            self.claude_login_btn.set_visible(info["installed"] and not self.claude_ok)
            if then is not None:
                then(info)

        threading.Thread(target=work, daemon=True).start()

    def on_claude_login(self, *_):
        from notchly import claude_code

        try:
            claude_code.start_login(self.cfg.get("claude_code_executable", ""))
        except claude_code.ClaudeCodeError as error:
            self.status.set_text(T["error"].format(error=error))
            return
        # Confere a cada 3 s, por até 3 minutos, se o login no terminal terminou
        tries = [60]

        def poll():
            tries[0] -= 1
            self.check_claude(then=lambda info: None)
            return GLib.SOURCE_CONTINUE if tries[0] > 0 and not self.claude_ok else GLib.SOURCE_REMOVE

        GLib.timeout_add_seconds(3, poll)

    # ---------- resumo e instalação ----------

    def install_path(self):
        # Fora de ~/Applications: o AppImageLauncher renomeia o que estiver lá
        # e quebraria o caminho usado no autostart e no menu.
        return config.DATA_DIR / APPIMAGE_NAME

    def needs_vosk(self):
        return self.phrase() not in DEDICATED_WAKE

    def download_mb(self):
        whisper = WHISPER_MODELS[self.whisper_keys[self.whisper_dd.get_selected()]]
        mb = 0
        if not config.whisper_path(whisper["file"]).exists():
            mb += whisper["size_mb"]
        if not config.voice_ready(self.voice()):
            mb += self.voice().get("size_mb", 63)
        if self.needs_vosk() and not config.vosk_path(LANGUAGES[self.language()]["vosk"]["name"]).exists():
            mb += LANGUAGES[self.language()]["vosk"]["size_mb"]
        if self.provider() == "claude_code":
            return mb
        if not hasattr(self, "installed_models"):
            try:
                tags = ollama_get(self.cfg["ollama_url"], "/api/tags", timeout=2)
                self.installed_models = [m["name"] for m in tags.get("models", [])]
            except Exception:
                self.installed_models = []
        if self.model() not in self.installed_models:
            mb += 3000  # estimativa: modelos de ~4B ocupam cerca de 3 GB
        return mb

    def fill_summary(self):
        whisper = self.whisper_keys[self.whisper_dd.get_selected()]
        self.show_summary(T["summary"].format(
            name=self.name_entry.get_text().strip(), phrase=self.phrase(),
            language=LANGUAGES[self.language()]["label"], voice=self.voice()["label"],
            model=(f"Claude Code ({self.claude_model()})" if self.provider() == "claude_code" else self.model()),
            whisper=T[f"whisper_{whisper}"], mb=self.download_mb()))

    def show_summary(self, text):
        """O texto do resumo ("Rótulo: valor" por linha) vira linhas de um cartão."""
        child = self.summary_card.get_first_child()
        while child:
            self.summary_card.remove(child)
            child = self.summary_card.get_first_child()
        lines = [line for line in text.splitlines() if line.strip()]
        total = lines.pop() if len(lines) > 1 and "MB" in lines[-1] else ""
        for i, line in enumerate(lines):
            key, _, value = line.partition(":")
            row = Gtk.Box(spacing=18)
            row.add_css_class("kv")
            if i:
                row.add_css_class("sep")
            row.append(label(key.strip(), "kv-key", wrap=False))
            row.append(Gtk.Box(hexpand=True))
            value_label = label(value.strip(), "kv-value", wrap=True, xalign=1.0)
            value_label.set_selectable(True)
            row.append(value_label)
            self.summary_card.append(row)
        self.summary_total.set_text(total)
        self.summary_total.set_visible(bool(total))

    def collect(self):
        cfg = dict(self.cfg)
        cfg.update({
            "name": self.name_entry.get_text().strip(),
            "language": self.language(),
            "wake_phrase": self.phrase(),
            "wake_engine": "vosk" if self.needs_vosk() else "openwakeword",
            "voice": self.voice()["id"],
            "microphone": self.microphone(),
            "whisper_model": self.whisper_keys[self.whisper_dd.get_selected()],
            "ollama_model": self.model(),
            "ai_provider": self.provider(),
            "claude_code_model": self.claude_model(),
            "allow_commands": self.commands_cb.get_active(),
            "computer_control": self.computer_cb.get_active(),
            "auto_mode": self.commands_cb.get_active() and self.auto_cb.get_active(),
            "notch": self.notch_cb.get_active(),
            "auto_update": self.update_cb.get_active(),
            "searxng_url": self.searxng_entry.get_text().strip(),
            "brave_api_key": self.brave_entry.get_text().strip(),
        })
        return cfg

    def start_install(self):
        cfg = self.collect()
        voice = self.voice()
        disable_old = bool(self.old_cb and self.old_cb.get_active())
        autostart = self.autostart_cb.get_active()
        menu = self.menu_cb.get_active()
        self.busy = True

        pulse_sources = {}

        def stop_pulse(key):
            source = pulse_sources.pop(key, None)
            if source is not None:
                GLib.source_remove(source)

        def mark(key, state, fraction=None):
            _, title, bar, icon = self.install_rows[key]
            icon.set_text({"run": "•", "ok": "✓", "skip": "–", "fail": "✕"}[state])
            for css in ("run", "ok", "skip", "fail"):
                (icon.add_css_class if css == state else icon.remove_css_class)(css)
            if fraction is not None:
                stop_pulse(key)
                bar.set_fraction(fraction)
            elif state == "run" and key not in pulse_sources:
                def pulse_bar():
                    if key not in pulse_sources:
                        return GLib.SOURCE_REMOVE
                    self.install_rows[key][2].pulse()
                    return GLib.SOURCE_CONTINUE
                pulse_sources[key] = GLib.timeout_add(100, pulse_bar)
            elif state in ("ok", "skip", "fail"):
                stop_pulse(key)
                if state in ("ok", "skip"):
                    bar.set_fraction(1.0)
            return False

        def progress(key):
            return lambda f: GLib.idle_add(mark, key, "run", f)

        def work():
            step = "copy"
            try:
                GLib.idle_add(mark, step, "run")
                launcher = self.copy_appimage()
                GLib.idle_add(mark, step, "ok")

                step = "whisper"
                GLib.idle_add(mark, step, "run")
                model = WHISPER_MODELS[cfg["whisper_model"]]
                download(model["url"], config.whisper_path(model["file"]), progress(step))
                GLib.idle_add(mark, step, "ok")

                step = "voice"
                GLib.idle_add(mark, step, "run")
                ensure_voice(voice, progress(step))
                GLib.idle_add(mark, step, "ok")

                step = "vosk"
                if cfg["wake_engine"] == "vosk":
                    GLib.idle_add(mark, step, "run")
                    ensure_vosk(cfg["language"], progress(step))
                    GLib.idle_add(mark, step, "ok")
                else:
                    GLib.idle_add(mark, step, "skip")

                step = "ollama"
                if cfg.get("ai_provider") == "claude_code":
                    GLib.idle_add(mark, step, "skip")   # com o Claude Code, o Ollama é opcional
                else:
                    GLib.idle_add(mark, step, "run")
                    self.pull_model(cfg, progress(step))
                    GLib.idle_add(mark, step, "ok")

                step = "files"
                GLib.idle_add(mark, step, "run")
                config.save(cfg)
                self.write_desktop_files(cfg, launcher, autostart, menu)
                if disable_old:
                    self.disable_old_jarvis()
                GLib.idle_add(mark, step, "ok")
                GLib.idle_add(finished, None)
            except Exception as error:
                GLib.idle_add(mark, step, "fail")
                GLib.idle_add(finished, error)

        def finished(error):
            self.busy = False
            if error:
                self.install_error.set_text(T["error"].format(error=error))
                self.install_error.set_visible(True)
                self.back_btn.set_visible(True)
                return
            self.launcher = self.final_launcher
            self.cfg = cfg
            if self.quick:
                # Reinicia o Notchly com as novas opções e fecha
                self.start_assistant()
                self.get_application().quit()
                return
            self.done_label.set_text(T["done_p"].format(phrase=cfg["wake_phrase"], name=cfg["name"]))
            self.index += 1
            self.show_page()

        threading.Thread(target=work, daemon=True).start()

    def copy_appimage(self):
        source = os.environ.get("APPIMAGE")
        if not source:
            self.final_launcher = SELF
            return SELF
        target = self.install_path()
        if Path(source).resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            shutil.copy2(source, tmp)
            tmp.chmod(0o755)
            tmp.replace(target)
        self.final_launcher = str(target)
        return str(target)

    def pull_model(self, cfg, progress):
        url = cfg["ollama_url"].rstrip("/")
        names = [m["name"] for m in ollama_get(url, "/api/tags").get("models", [])]
        if cfg["ollama_model"] in names:
            return
        request = Request(url + "/api/pull", data=json.dumps({"model": cfg["ollama_model"]}).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=3600) as response:
            for line in response:
                if not line.strip():
                    continue
                event = json.loads(line)
                if "error" in event:
                    raise RuntimeError(event["error"])
                if event.get("total"):
                    progress(event.get("completed", 0) / event["total"])

    def write_desktop_files(self, cfg, launcher, autostart, menu):
        data_home = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
        config_home = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
        icon_dir = data_home / "icons" / "hicolor" / "scalable" / "apps"
        icon_dir.mkdir(parents=True, exist_ok=True)
        if ICON.exists():
            shutil.copy2(ICON, icon_dir / f"{APP_ID}.svg")

        quoted = '"' + launcher.replace('"', '\\"') + '"'
        if launcher.endswith(".AppImage"):
            # Sem isso o AppImageLauncher oferece "integrar" e cria cópias em ~/Applications
            quoted = "env APPIMAGELAUNCHER_DISABLE=1 " + quoted
        name = cfg["name"]
        configure = T["configure"]

        menu_file = data_home / "applications" / f"{APP_ID}.desktop"
        if menu:
            menu_file.parent.mkdir(parents=True, exist_ok=True)
            menu_file.write_text(
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\nComment={APP_NAME}\nExec={quoted}\nIcon={APP_ID}\n"
                "Terminal=false\nCategories=Utility;Accessibility;\nActions=configure;\n\n"
                f"[Desktop Action configure]\nName={configure} {name}\nExec={quoted} --setup\n")
        else:
            menu_file.unlink(missing_ok=True)

        auto_file = config_home / "autostart" / f"{APP_ID}.desktop"
        if autostart:
            auto_file.parent.mkdir(parents=True, exist_ok=True)
            auto_file.write_text(
                "[Desktop Entry]\nType=Application\n"
                f"Name={name}\nComment={APP_NAME}\nExec={quoted} --run\nIcon={APP_ID}\n"
                "Terminal=false\nX-KDE-autostart-after=panel\nX-GNOME-Autostart-enabled=true\n")
        else:
            auto_file.unlink(missing_ok=True)

    def disable_old_jarvis(self):
        for path in self.old_autostart:
            text = path.read_text(errors="ignore").rstrip("\n")
            path.write_text(text + "\nHidden=true\n")
        for pattern in ("jarvis-voz", "jarvis_voice.py"):
            subprocess.run(["pkill", "-f", pattern], env=config.clean_env())

    def start_assistant(self):
        pid_file = config.STATE_DIR / "engine.pid"
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text())
                os.kill(pid, signal.SIGTERM)
                # Espera o motor antigo soltar o lock antes de iniciar o novo
                for _ in range(50):
                    time.sleep(0.1)
                    os.kill(pid, 0)
            except (ValueError, ProcessLookupError, PermissionError):
                pass
        launcher = getattr(self, "final_launcher", SELF)
        subprocess.Popen([launcher, "--run"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if shutil.which("notify-send"):
            messages = {
                "pt-BR": ("Notchly está ouvindo", "Diga “{phrase}” para falar com {name}."),
                "en-US": ("Notchly is listening", "Say “{phrase}” to talk to {name}."),
                "es-ES": ("Notchly está escuchando", "Di “{phrase}” para hablar con {name}."),
                "fr-FR": ("Notchly écoute", "Dites “{phrase}” pour parler à {name}."),
                "de-DE": ("Notchly hört zu", "Sage “{phrase}”, um mit {name} zu sprechen."),
                "it-IT": ("Notchly è in ascolto", "Di “{phrase}” per parlare con {name}."),
            }
            title, body = messages.get(self.cfg["language"], messages["pt-BR"])
            try:
                subprocess.Popen(
                    ["notify-send", "--app-name=Notchly", "--icon=notchly", title,
                     body.format(name=self.cfg["name"], phrase=self.cfg["wake_phrase"])],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True, env=config.clean_env(),
                )
            except OSError:
                pass


class WizardApp(Gtk.Application):

    def __init__(self):
        super().__init__(application_id="local.notchly.setup",
                         flags=Gio.ApplicationFlags.NON_UNIQUE)

    def do_activate(self):
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", True)
        Wizard(self, quick="--quick" in sys.argv).present()


if __name__ == "__main__":
    sys.exit(WizardApp().run([sys.argv[0]]))  # argumentos são lidos de sys.argv
