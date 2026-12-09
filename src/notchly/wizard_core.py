"""
Lógica do instalador sem toolkit: textos, downloads e os passos da instalação.
Usada pelo assistente em GTK (setup_wizard.py) e em Qt (wizard_qt.py).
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

from notchly import config, system  # noqa: E402
from notchly.catalog import (APP_ID, APP_NAME, APPIMAGE_NAME, DEDICATED_WAKE,  # noqa: E402
                             LANGUAGES, SUGGESTED_LLMS, WHISPER_MODELS, default_phrase)

APPDIR = Path(os.environ.get("NOTCHLY_APPDIR", Path(__file__).resolve().parents[3]))
SELF = os.environ.get("NOTCHLY_SELF", str(APPDIR / "AppRun"))
RUNNING_FROM_APPIMAGE = bool(os.environ.get("APPIMAGE"))
BUNDLED_PYTHON = APPDIR / "usr" / "python" / "bin" / "python3"
RUN_PY = APPDIR / "usr" / "app" / "run.py"
ICON = APPDIR / f"{APP_ID}.svg"
HOME = Path.home()

STEP_PAGES = ("name", "voice", "ai", "options", "summary")
INSTALL_STEPS = ("copy", "whisper", "voice", "vosk", "ollama", "files")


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
        "voice_volume": "Volume da voz",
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
        "ollama_auto": "Ele será instalado junto, no passo de instalação.",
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
        "computer_browser": "Neste sistema é um navegador separado, com perfil próprio; apps não abrem nele.",
        "computer_browser_missing": "Neste sistema precisa do Google Chrome, Chromium, Brave ou Edge instalado.",
        "auto_mode": "Modo automático: executar comandos seguros e gravar arquivos na pasta pessoal sem perguntar",
        "auto_mode_hint": "Leitura (ls, df, git status…) e escritas que só criam arquivos na sua pasta pessoal. sudo, rm, sobrescrever com comandos e qualquer coisa fora da pasta pessoal continuam pedindo confirmação.",
        "notch": "Mostrar o notch animado no topo da tela",
        "notch_missing": "O notch precisa de gtk4-layer-shell no sistema e de um ambiente KDE, Hyprland, Sway ou similar.",
        "notch_missing_gnome": "No GNOME e no X11 o notch precisa do PySide6 (Qt) instalado no sistema.",
        "notch_missing_libs": "Para o notch, faltam no sistema: {libs}",
        "notch_missing_qt": "O notch precisa do layer-shell-qt (KDE, Hyprland, Sway ou similar) ou de um servidor X.",
        "auto_update": "Buscar e instalar atualizações automaticamente",
        "alerts": "Avisar quando a memória, o disco ou a temperatura estiverem altos",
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
        "voice_volume": "Voice volume",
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
        "ollama_auto": "It will be installed during the installation step.",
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
        "computer_browser": "On this system it is a separate browser with its own profile; apps do not open in it.",
        "computer_browser_missing": "On this system it needs Google Chrome, Chromium, Brave or Edge installed.",
        "auto_mode": "Automatic mode: run safe commands and save files in your home folder without asking",
        "auto_mode_hint": "Read-only commands (ls, df, git status…) and writes that only create files in your home folder. sudo, rm, overwriting with commands and anything outside your home folder are still confirmed.",
        "notch": "Show the animated notch at the top of the screen",
        "notch_missing": "The notch needs gtk4-layer-shell and a KDE, Hyprland, Sway or similar desktop.",
        "notch_missing_gnome": "On GNOME and X11 the notch needs PySide6 (Qt) installed on the system.",
        "notch_missing_libs": "For the notch, the system is missing: {libs}",
        "notch_missing_qt": "The notch needs layer-shell-qt (KDE, Hyprland, Sway or similar) or an X server.",
        "auto_update": "Check for and install updates automatically",
        "alerts": "Warn when memory, disk or temperature run high",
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
        "voice_volume": "Volumen de la voz",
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
        "ollama_auto": "Se instalará durante el paso de instalación.",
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
        "computer_browser": "En este sistema es un navegador aparte, con perfil propio; las apps no se abren en él.",
        "computer_browser_missing": "En este sistema necesita Google Chrome, Chromium, Brave o Edge instalado.",
        "auto_mode": "Modo automático: ejecutar comandos seguros y guardar archivos en tu carpeta personal sin preguntar",
        "auto_mode_hint": "Lectura (ls, df, git status…) y escrituras que solo crean archivos en tu carpeta personal. sudo, rm, sobrescribir con comandos y todo lo de fuera de tu carpeta siguen pidiendo confirmación.",
        "notch": "Mostrar el notch animado en la parte superior de la pantalla",
        "notch_missing": "El notch necesita gtk4-layer-shell y un escritorio KDE, Hyprland, Sway o similar.",
        "notch_missing_gnome": "En GNOME y X11 el notch necesita PySide6 (Qt) instalado en el sistema.",
        "notch_missing_libs": "Para el notch, faltan en el sistema: {libs}",
        "notch_missing_qt": "El notch necesita layer-shell-qt (KDE, Hyprland, Sway o similar) o un servidor X.",
        "auto_update": "Buscar e instalar actualizaciones automáticamente",
        "alerts": "Avisar cuando la memoria, el disco o la temperatura estén altos",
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
        "voice_volume": "Volume de la voix",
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
        "ollama_auto": "Il sera installé pendant l’installation.",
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
        "computer_browser": "Sur ce système, c'est un navigateur séparé avec son propre profil ; les applications ne s'y ouvrent pas.",
        "computer_browser_missing": "Sur ce système, il faut Google Chrome, Chromium, Brave ou Edge.",
        "auto_mode": "Mode automatique : exécuter les commandes sûres et enregistrer les fichiers du dossier personnel sans demander",
        "auto_mode_hint": "Lecture (ls, df, git status…) et écritures qui ne font que créer des fichiers dans ton dossier personnel. sudo, rm, l'écrasement par commande et tout ce qui est hors du dossier restent confirmés.",
        "notch": "Afficher le notch animé en haut de l'écran",
        "notch_missing": "Le notch nécessite gtk4-layer-shell et un bureau KDE, Hyprland, Sway ou similaire.",
        "notch_missing_gnome": "Sous GNOME et X11, le notch nécessite PySide6 (Qt) installé sur le système.",
        "notch_missing_libs": "Pour le notch, il manque sur le système : {libs}",
        "notch_missing_qt": "Le notch nécessite layer-shell-qt (KDE, Hyprland, Sway ou similaire) ou un serveur X.",
        "auto_update": "Rechercher et installer les mises à jour automatiquement",
        "alerts": "Prévenir quand la mémoire, le disque ou la température sont élevés",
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
        "voice_volume": "Lautstärke der Stimme",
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
        "ollama_auto": "Es wird bei der Installation mitinstalliert.",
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
        "computer_browser": "Auf diesem System ist es ein separater Browser mit eigenem Profil; Apps öffnen sich darin nicht.",
        "computer_browser_missing": "Auf diesem System wird Google Chrome, Chromium, Brave oder Edge benötigt.",
        "auto_mode": "Automatischer Modus: sichere Befehle ausführen und Dateien im Home-Ordner ohne Nachfrage speichern",
        "auto_mode_hint": "Lesebefehle (ls, df, git status…) und Schreibvorgänge, die nur Dateien im Home-Ordner anlegen. sudo, rm, Überschreiben per Befehl und alles außerhalb des Home-Ordners werden weiter bestätigt.",
        "notch": "Animierte Notch oben am Bildschirm anzeigen",
        "notch_missing": "Die Notch braucht gtk4-layer-shell und einen KDE-, Hyprland-, Sway- oder ähnlichen Desktop.",
        "notch_missing_gnome": "Unter GNOME und X11 braucht die Notch ein installiertes PySide6 (Qt).",
        "notch_missing_libs": "Für die Notch fehlen im System: {libs}",
        "notch_missing_qt": "Die Notch braucht layer-shell-qt (KDE, Hyprland, Sway oder ähnlich) oder einen X-Server.",
        "auto_update": "Updates automatisch suchen und installieren",
        "alerts": "Warnen, wenn Arbeitsspeicher, Festplatte oder Temperatur hoch sind",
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
        "voice_volume": "Volume della voce",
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
        "ollama_auto": "Verrà installato durante l’installazione.",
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
        "computer_browser": "Su questo sistema è un browser separato, con un profilo proprio; le app non si aprono lì.",
        "computer_browser_missing": "Su questo sistema serve Google Chrome, Chromium, Brave o Edge.",
        "auto_mode": "Modalità automatica: eseguire i comandi sicuri e salvare i file nella cartella personale senza chiedere",
        "auto_mode_hint": "Lettura (ls, df, git status…) e scritture che creano solo file nella cartella personale. sudo, rm, sovrascrivere con comandi e tutto ciò che è fuori dalla cartella chiedono sempre conferma.",
        "notch": "Mostra il notch animato in cima allo schermo",
        "notch_missing": "Il notch richiede gtk4-layer-shell e un desktop KDE, Hyprland, Sway o simile.",
        "notch_missing_gnome": "Su GNOME e X11 il notch richiede PySide6 (Qt) installato nel sistema.",
        "notch_missing_libs": "Per il notch, mancano nel sistema: {libs}",
        "notch_missing_qt": "Il notch richiede layer-shell-qt (KDE, Hyprland, Sway o simile) o un server X.",
        "auto_update": "Cerca e installa gli aggiornamenti automaticamente",
        "alerts": "Avvisa quando memoria, disco o temperatura sono alti",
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



OLLAMA_WINDOWS = "https://ollama.com/download/OllamaSetup.exe"
OLLAMA_MAC = "https://ollama.com/download/Ollama-darwin.zip"


def xdg_config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")


def xdg_data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")


def logo_path():
    for path in (ICON, Path(__file__).resolve().parent.parent / "notchly.svg"):
        if path.exists():
            return path
    return None


# ==========================================
# DOWNLOADS E CONSULTAS
# ==========================================

def bundled(*args):
    """Roda um helper no Python da AppImage e devolve o JSON."""
    python, script = BUNDLED_PYTHON, RUN_PY
    if not system.LINUX:    # um Python só, e o código do jeito que foi extraído
        python, script = sys.executable, Path(__file__).resolve().parents[1] / "run.py"
    out = subprocess.run([str(python), "-s", "-E", str(script), "helper", *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         env=config.clean_env())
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


def auto_phrase(language, name):
    """Frase sugerida: usa o detector dedicado quando o nome for Jarvis."""
    if name.strip().lower() == "jarvis":
        return "hey jarvis"
    return default_phrase(language, name.strip()).lower()


def phrase_too_short(phrase):
    return len(phrase.split()) < 2 and len(phrase) < 3


def needs_vosk(phrase):
    return phrase not in DEDICATED_WAKE


def list_microphones(default_label):
    """(node.name, descrição) das entradas do PipeWire; o primeiro item é o padrão."""
    if not system.LINUX:
        from notchly import audio_portable
        return [("", default_label)] + audio_portable.list_microphones()
    try:
        out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5,
                             env=config.clean_env()).stdout
        nodes = json.loads(out)
    except Exception:
        nodes = []
    mics = [("", default_label)]
    for node in nodes:
        props = node.get("info", {}).get("props", {}) or {}
        if props.get("media.class") == "Audio/Source":
            mics.append((props.get("node.name", ""), props.get("node.description", "")))
    return mics


class MicMeter:
    """Nível do microfone (0 a 1). `on_level` é chamado numa thread de leitura."""

    def __init__(self, on_level):
        self.on_level = on_level
        self.proc = None

    def start(self, target):
        self.stop()
        if not system.LINUX:
            from notchly import audio_portable
            try:
                self.proc = audio_portable.capture(target, 16000, 1600, self._frame)
            except RuntimeError:
                pass
            return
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
            self._level(array.array("h", data[: len(data) // 2 * 2]))

    def _frame(self, frame):
        if frame is not None:
            self._level(array.array("h", frame.tobytes()))

    def _level(self, samples):
        rms = math.sqrt(sum(s * s for s in samples) / max(len(samples), 1)) / 32768
        db = 20 * math.log10(max(rms, 1e-6))
        self.on_level(min(max((db + 60) / 50, 0.0), 1.0))

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc = None


def ollama_app():
    """O Ollama.app já instalado no macOS, ou None."""
    for folder in (Path("/Applications"), HOME / "Applications"):
        if (folder / "Ollama.app").exists():
            return folder / "Ollama.app"
    return None


def install_ollama_mac(progress=None):
    app = ollama_app()
    if app is None:
        folder = Path("/Applications")
        if not os.access(folder, os.W_OK):      # usuário sem administrador
            folder = HOME / "Applications"
        folder.mkdir(exist_ok=True)
        archive = config.DATA_DIR / "Ollama-darwin.zip"
        archive.unlink(missing_ok=True)         # sempre a versão atual
        download(OLLAMA_MAC, archive, progress)
        try:
            # o ditto preserva a assinatura do app, que o zipfile do Python perderia
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(folder)], check=True)
        finally:
            archive.unlink(missing_ok=True)
        app = folder / "Ollama.app"
    subprocess.run(["/usr/bin/open", "-g", str(app)], check=True)


def ollama_windows():
    """Os programas do Ollama no Windows (app, ollama.exe), ou None. O instalador dele é por
    usuário, e o PATH novo não chega aos programas que já estavam abertos."""
    folders = [Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama"] if os.environ.get("LOCALAPPDATA") else []
    command = shutil.which("ollama")
    if command:
        folders.append(Path(command).parent)
    for folder in folders:
        if (folder / "ollama.exe").exists():
            app = folder / "ollama app.exe"
            return (app if app.exists() else None), folder / "ollama.exe"
    return None


def start_ollama_windows():
    found = ollama_windows()
    if found is None:
        return
    app, command = found
    # o app (ícone na bandeja) se houver; senão só o servidor, sem janela
    subprocess.Popen([str(app)] if app else [str(command), "serve"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=config.clean_env(),
                     creationflags=0x08000000 | 0x200)    # sem console, grupo próprio


def install_ollama(progress=None):
    if system.WINDOWS:
        # O instalador oficial, com a janela de progresso dele
        setup = config.DATA_DIR / "OllamaSetup.exe"
        setup.unlink(missing_ok=True)     # sempre a versão atual
        download(OLLAMA_WINDOWS, setup, progress)
        try:
            subprocess.run([str(setup), "/SILENT", "/NORESTART"], check=True)
        finally:
            setup.unlink(missing_ok=True)
        return
    if system.MAC:
        install_ollama_mac(progress)
        return
    subprocess.run(["pkexec", "sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"],
                   env=config.clean_env())


# ==========================================
# CONFIGURAÇÃO E RESUMO
# ==========================================

def ensure_ollama(url, progress=None, wait=90):
    """Windows e macOS: instala o Ollama se ele não responder, e espera o serviço subir."""
    try:
        ollama_get(url, "/api/version")
        return
    except (OSError, ValueError):
        pass
    if system.WINDOWS:
        if ollama_windows() is None:
            install_ollama(progress)
        start_ollama_windows()      # instalado mas fechado, ou o instalador silencioso não o abriu
    elif system.MAC or shutil.which("ollama") is None:    # no macOS também abre o já instalado
        install_ollama(progress)
    deadline = time.monotonic() + wait
    while True:
        try:
            ollama_get(url, "/api/version")
            return
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                raise RuntimeError(f"O Ollama não respondeu em {url}. Abra o Ollama e tente de novo.")
            time.sleep(2)


def build_config(previous, values):
    """Junta as respostas do assistente à configuração anterior."""
    cfg = dict(previous)
    cfg.update(values)
    for key in ("name", "searxng_url", "brave_api_key"):
        cfg[key] = cfg.get(key, "").strip()
    cfg["wake_engine"] = "vosk" if needs_vosk(cfg["wake_phrase"]) else "openwakeword"
    cfg["auto_mode"] = bool(cfg.get("allow_commands") and cfg.get("auto_mode"))
    return cfg


def install_path():
    # Fora de ~/Applications: o AppImageLauncher renomeia o que estiver lá
    # e quebraria o caminho usado no autostart e no menu.
    return config.DATA_DIR / APPIMAGE_NAME


def download_mb(cfg, voice, installed_models):
    whisper = WHISPER_MODELS[cfg["whisper_model"]]
    mb = 0
    if not config.whisper_path(whisper["file"]).exists():
        mb += whisper["size_mb"]
    if not config.voice_ready(voice):
        mb += voice.get("size_mb", 63)
    vosk = LANGUAGES[cfg["language"]]["vosk"]
    if needs_vosk(cfg["wake_phrase"]) and not config.vosk_path(vosk["name"]).exists():
        mb += vosk["size_mb"]
    if cfg.get("ai_provider") != "claude_code" and cfg["ollama_model"] not in installed_models:
        mb += 3000  # estimativa: modelos de ~4B ocupam cerca de 3 GB
    return mb


def summary_lines(T, cfg, voice, installed_models):
    """(linhas "rótulo, valor", rodapé com o total dos downloads)."""
    model = (f"Claude Code ({cfg['claude_code_model']})" if cfg.get("ai_provider") == "claude_code"
             else cfg["ollama_model"])
    text = T["summary"].format(
        name=cfg["name"], phrase=cfg["wake_phrase"], language=LANGUAGES[cfg["language"]]["label"],
        voice=voice["label"], model=model, whisper=T[f"whisper_{cfg['whisper_model']}"],
        mb=download_mb(cfg, voice, installed_models))
    lines = [line for line in text.splitlines() if line.strip()]
    total = lines.pop() if len(lines) > 1 and "MB" in lines[-1] else ""
    return [(key.strip(), value.strip()) for key, _, value in (line.partition(":") for line in lines)], total


# ==========================================
# INSTALAÇÃO
# ==========================================

def copy_appimage():
    """Devolve o comando que os atalhos devem chamar."""
    source = os.environ.get("APPIMAGE")
    if not source:
        return SELF
    target = install_path()
    if Path(source).resolve() != target.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        shutil.copy2(source, tmp)
        tmp.chmod(0o755)
        tmp.replace(target)
    return str(target)


def pull_model(cfg, progress):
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


def write_desktop_files(T, cfg, launcher, autostart, menu):
    data_home, config_home = xdg_data_home(), xdg_config_home()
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
    from .manage_core import texts as manage_texts
    manage = manage_texts(cfg.get("language", "en-US"))["menu"]

    menu_file = data_home / "applications" / f"{APP_ID}.desktop"
    if menu:
        menu_file.parent.mkdir(parents=True, exist_ok=True)
        menu_file.write_text(
            "[Desktop Entry]\nType=Application\n"
            f"Name={name}\nComment={APP_NAME}\nExec={quoted}\nIcon={APP_ID}\n"
            "Terminal=false\nCategories=Utility;Accessibility;\nActions=configure;manage;\n\n"
            f"[Desktop Action configure]\nName={configure} {name}\nExec={quoted} --setup\n\n"
            f"[Desktop Action manage]\nName={manage}\nExec={quoted} --manage\n")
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


def disable_old_jarvis(paths):
    for path in paths:
        text = path.read_text(errors="ignore").rstrip("\n")
        path.write_text(text + "\nHidden=true\n")
    for pattern in ("jarvis-voz", "jarvis_voice.py"):
        subprocess.run(["pkill", "-f", pattern], env=config.clean_env())


def run_install(T, cfg, voice, options, on_step):
    """Todos os passos, fora da thread da interface. `on_step(passo, estado, fração)`,
    estado em "run" | "ok" | "skip" | "fail". Devolve (comando dos atalhos, erro)."""
    step = "copy"

    def progress(fraction):
        on_step(step, "run", fraction)

    try:
        on_step(step, "run", None)
        if system.LINUX:
            launcher = copy_appimage()
        else:
            from notchly import setup_extras
            launcher = None
            setup_extras.ensure_runtime(download, extract_zip, progress)
        on_step(step, "ok", None)

        step = "whisper"
        on_step(step, "run", None)
        model = WHISPER_MODELS[cfg["whisper_model"]]
        download(model["url"], config.whisper_path(model["file"]), progress)
        on_step(step, "ok", None)

        step = "voice"
        on_step(step, "run", None)
        ensure_voice(voice, progress)
        on_step(step, "ok", None)

        step = "vosk"
        if cfg["wake_engine"] == "vosk":
            on_step(step, "run", None)
            ensure_vosk(cfg["language"], progress)
            on_step(step, "ok", None)
        else:
            on_step(step, "skip", None)

        step = "ollama"
        if cfg.get("ai_provider") == "claude_code":
            on_step(step, "skip", None)   # com o Claude Code, o Ollama é opcional
        else:
            on_step(step, "run", None)
            if not system.LINUX:
                ensure_ollama(cfg["ollama_url"], progress)
            pull_model(cfg, progress)
            on_step(step, "ok", None)

        step = "files"
        on_step(step, "run", None)
        config.save(cfg)
        if system.LINUX:
            write_desktop_files(T, cfg, launcher, options["autostart"], options["menu"])
        else:
            from notchly import setup_extras
            setup_extras.set_autostart(options["autostart"])
        if options.get("old_autostart"):
            disable_old_jarvis(options["old_autostart"])
        on_step(step, "ok", None)
    except Exception as error:
        on_step(step, "fail", None)
        return None, error
    return launcher, None


def start_assistant(cfg, launcher=SELF):
    """Encerra o motor em execução e inicia o novo, avisando que está ouvindo."""
    if not system.LINUX:
        from notchly import launcher as portable
        portable.restart()
        from notchly import mac, windows
        (windows if system.WINDOWS else mac).notify(*listening_message(cfg))
        return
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
    subprocess.Popen([launcher, "--run"], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if shutil.which("notify-send"):
        title, body = listening_message(cfg)
        try:
            subprocess.Popen(
                ["notify-send", "--app-name=Notchly", "--icon=notchly", title, body],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True, env=config.clean_env(),
            )
        except OSError:
            pass


def listening_message(cfg):
    messages = {
        "pt-BR": ("Notchly está ouvindo", "Diga “{phrase}” para falar com {name}."),
        "en-US": ("Notchly is listening", "Say “{phrase}” to talk to {name}."),
        "es-ES": ("Notchly está escuchando", "Di “{phrase}” para hablar con {name}."),
        "fr-FR": ("Notchly écoute", "Dites “{phrase}” pour parler à {name}."),
        "de-DE": ("Notchly hört zu", "Sage “{phrase}”, um mit {name} zu sprechen."),
        "it-IT": ("Notchly è in ascolto", "Di “{phrase}” per parlare con {name}."),
    }
    title, body = messages.get(cfg["language"], messages["pt-BR"])
    return title, body.format(name=cfg["name"], phrase=cfg["wake_phrase"])
