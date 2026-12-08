"""
Tela de rotinas e agendas, sem toolkit: textos, tipos de passo, o que se edita e
o login das contas. As janelas são manage_qt.py e manage_gtk.py.
"""

import copy
import subprocess
import threading
import webbrowser
from pathlib import Path

from . import cloudcal, config, routines, system
from .store import load_json, save_json

TEXT = {
    "pt": {
        "menu": "Rotinas e agendas",
        "title": "Notchly — rotinas e agendas", "routines": "Rotinas", "calendars": "Agendas",
        "routines_lead": "Uma frase dispara várias ações. Diga o nome da rotina para o assistente.",
        "new_routine": "Nova rotina", "routine": "Rotina", "name": "Nome (é o que você diz)", "steps": "Passos",
        "add_step": "Adicionar passo", "save": "Salvar", "saved": "Salvo. Já vale para o próximo pedido.",
        "delete": "Excluir rotina", "delete_confirm": "Clique de novo para excluir", "no_routines": "Nenhuma rotina ainda.",
        "unsaved": "Há mudanças não salvas. Feche de novo para descartar.",
        "open_app": "Abrir programa", "close_app": "Fechar programa", "open_url": "Abrir site",
        "open_folder": "Abrir pasta", "volume": "Volume (%)", "mute": "Silenciar", "unmute": "Tirar do mudo",
        "media": "Controlar mídia", "wait": "Esperar (segundos)", "command": "Rodar comando",
        "lock": "Bloquear a tela", "custom": "Passo avançado",
        "play_pause": "Tocar/pausar", "next": "Próxima", "previous": "Anterior", "stop": "Parar",
        "ph_app": "nome do programa", "ph_url": "site ou endereço", "ph_folder": "downloads, documentos ou um caminho",
        "ph_command": "comando (o assistente pede confirmação)",
        "err_name": "Toda rotina precisa de um nome.", "err_duplicate": "Há duas rotinas com o mesmo nome.",
        "err_empty": "A rotina “{name}” não tem passos.", "err_field": "Preencha todos os passos de “{name}”.",
        "err_save": "Não consegui salvar: {error}",
        "calendars_lead": "Conecte suas contas para o assistente ler e criar compromissos nelas.",
        "new_events": "Novos compromissos vão para", "local": "Agenda local do Notchly",
        "write_calendar": "Agenda que recebe os novos", "not_connected": "Não conectado",
        "connected": "Conectado · {n} agenda(s)", "connect": "Conectar", "disconnect": "Desconectar",
        "cancel": "Cancelar", "waiting": "Termine o login no navegador…", "connecting": "Conectando…",
        "failed": "Não conectou: {error}", "open_page": "Abrir a página",
        "client_id": "ID do cliente", "client_secret": "Chave secreta do cliente",
        "apple_id": "Apple ID (e-mail)", "app_password": "Senha de app",
        "help_google": "No Google Cloud: ative a “Google Calendar API”, crie uma credencial OAuth do tipo "
                       "“App para computador” e cole aqui o ID e a chave. Na tela de consentimento, publique o app "
                       "(“Em produção”): em modo de teste o login expira em 7 dias. O Google avisa que o app não "
                       "foi verificado; é o seu próprio app.",
        "help_outlook": "No Microsoft Entra: Registros de aplicativo > Novo registro, aceitando contas "
                        "organizacionais e pessoais. Em Autenticação, adicione a plataforma “Aplicativos móveis e "
                        "de desktop” com http://localhost e cole aqui o ID do aplicativo (cliente).",
        "help_icloud": "Em account.apple.com > Início de sessão e segurança > Senhas específicas de apps, gere "
                       "uma senha para o Notchly. Não use a senha do seu Apple ID.",
    },
    "en": {
        "menu": "Routines and calendars",
        "title": "Notchly — routines and calendars", "routines": "Routines", "calendars": "Calendars",
        "routines_lead": "One phrase runs several actions. Say the routine's name to the assistant.",
        "new_routine": "New routine", "routine": "Routine", "name": "Name (what you say)", "steps": "Steps",
        "add_step": "Add step", "save": "Save", "saved": "Saved. It applies to your next request.",
        "delete": "Delete routine", "delete_confirm": "Click again to delete", "no_routines": "No routines yet.",
        "unsaved": "There are unsaved changes. Close again to discard them.",
        "open_app": "Open app", "close_app": "Close app", "open_url": "Open website", "open_folder": "Open folder",
        "volume": "Volume (%)", "mute": "Mute", "unmute": "Unmute", "media": "Control media",
        "wait": "Wait (seconds)", "command": "Run command", "lock": "Lock the screen", "custom": "Advanced step",
        "play_pause": "Play/pause", "next": "Next", "previous": "Previous", "stop": "Stop",
        "ph_app": "app name", "ph_url": "site or address", "ph_folder": "downloads, documents or a path",
        "ph_command": "command (the assistant asks before running)",
        "err_name": "Every routine needs a name.", "err_duplicate": "Two routines have the same name.",
        "err_empty": "The routine “{name}” has no steps.", "err_field": "Fill in every step of “{name}”.",
        "err_save": "Could not save: {error}",
        "calendars_lead": "Connect your accounts so the assistant can read and create events in them.",
        "new_events": "New events go to", "local": "Notchly's local calendar",
        "write_calendar": "Calendar that receives new events", "not_connected": "Not connected",
        "connected": "Connected · {n} calendar(s)", "connect": "Connect", "disconnect": "Disconnect",
        "cancel": "Cancel", "waiting": "Finish signing in in your browser…", "connecting": "Connecting…",
        "failed": "Not connected: {error}", "open_page": "Open the page",
        "client_id": "Client ID", "client_secret": "Client secret",
        "apple_id": "Apple ID (email)", "app_password": "App-specific password",
        "help_google": "In Google Cloud: enable the “Google Calendar API”, create an OAuth client of type "
                       "“Desktop app” and paste its ID and secret here. On the consent screen, publish the app "
                       "(“In production”): in testing mode the sign-in expires after 7 days. Google warns that the "
                       "app is unverified; it is your own app.",
        "help_outlook": "In Microsoft Entra: App registrations > New registration, accepting organizational and "
                        "personal accounts. Under Authentication, add the “Mobile and desktop applications” "
                        "platform with http://localhost, then paste the application (client) ID here.",
        "help_icloud": "At account.apple.com > Sign-In and Security > App-Specific Passwords, generate a password "
                       "for Notchly. Do not use your Apple ID password.",
    },
    "es": {
        "menu": "Rutinas y calendarios",
        "title": "Notchly — rutinas y calendarios", "routines": "Rutinas", "calendars": "Calendarios",
        "routines_lead": "Una frase ejecuta varias acciones. Di el nombre de la rutina al asistente.",
        "new_routine": "Nueva rutina", "routine": "Rutina", "name": "Nombre (lo que dices)", "steps": "Pasos",
        "add_step": "Añadir paso", "save": "Guardar", "saved": "Guardado. Ya vale para la próxima petición.",
        "delete": "Eliminar rutina", "delete_confirm": "Haz clic otra vez para eliminar",
        "no_routines": "Todavía no hay rutinas.",
        "unsaved": "Hay cambios sin guardar. Cierra otra vez para descartarlos.",
        "open_app": "Abrir programa", "close_app": "Cerrar programa", "open_url": "Abrir sitio",
        "open_folder": "Abrir carpeta", "volume": "Volumen (%)", "mute": "Silenciar", "unmute": "Quitar silencio",
        "media": "Controlar multimedia", "wait": "Esperar (segundos)", "command": "Ejecutar comando",
        "lock": "Bloquear la pantalla", "custom": "Paso avanzado",
        "play_pause": "Reproducir/pausar", "next": "Siguiente", "previous": "Anterior", "stop": "Detener",
        "ph_app": "nombre del programa", "ph_url": "sitio o dirección", "ph_folder": "descargas, documentos o una ruta",
        "ph_command": "comando (el asistente pide confirmación)",
        "err_name": "Toda rutina necesita un nombre.", "err_duplicate": "Hay dos rutinas con el mismo nombre.",
        "err_empty": "La rutina “{name}” no tiene pasos.", "err_field": "Completa todos los pasos de “{name}”.",
        "err_save": "No pude guardar: {error}",
        "calendars_lead": "Conecta tus cuentas para que el asistente lea y cree eventos en ellas.",
        "new_events": "Los eventos nuevos van a", "local": "Calendario local de Notchly",
        "write_calendar": "Calendario que recibe los nuevos", "not_connected": "Sin conectar",
        "connected": "Conectado · {n} calendario(s)", "connect": "Conectar", "disconnect": "Desconectar",
        "cancel": "Cancelar", "waiting": "Termina de iniciar sesión en el navegador…", "connecting": "Conectando…",
        "failed": "No se conectó: {error}", "open_page": "Abrir la página",
        "client_id": "ID de cliente", "client_secret": "Secreto del cliente",
        "apple_id": "Apple ID (correo)", "app_password": "Contraseña de app",
        "help_google": "En Google Cloud: activa la “Google Calendar API”, crea un cliente OAuth de tipo "
                       "“App de escritorio” y pega aquí el ID y el secreto. En la pantalla de consentimiento publica "
                       "la app (“En producción”): en modo de prueba la sesión caduca en 7 días. Google avisa de que "
                       "la app no está verificada; es tu propia app.",
        "help_outlook": "En Microsoft Entra: Registros de aplicaciones > Nuevo registro, aceptando cuentas "
                        "organizativas y personales. En Autenticación, añade la plataforma “Aplicaciones móviles y "
                        "de escritorio” con http://localhost y pega aquí el ID de aplicación (cliente).",
        "help_icloud": "En account.apple.com > Inicio de sesión y seguridad > Contraseñas específicas de apps, "
                       "genera una para Notchly. No uses la contraseña de tu Apple ID.",
    },
    "fr": {
        "menu": "Routines et agendas",
        "title": "Notchly — routines et agendas", "routines": "Routines", "calendars": "Agendas",
        "routines_lead": "Une phrase lance plusieurs actions. Dites le nom de la routine à l'assistant.",
        "new_routine": "Nouvelle routine", "routine": "Routine", "name": "Nom (ce que vous dites)", "steps": "Étapes",
        "add_step": "Ajouter une étape", "save": "Enregistrer",
        "saved": "Enregistré. Cela vaut dès la prochaine demande.", "delete": "Supprimer la routine",
        "delete_confirm": "Cliquez encore pour supprimer", "no_routines": "Aucune routine pour l'instant.",
        "unsaved": "Des changements ne sont pas enregistrés. Fermez à nouveau pour les abandonner.",
        "open_app": "Ouvrir une application", "close_app": "Fermer une application", "open_url": "Ouvrir un site",
        "open_folder": "Ouvrir un dossier", "volume": "Volume (%)", "mute": "Couper le son",
        "unmute": "Rétablir le son", "media": "Contrôler le média", "wait": "Attendre (secondes)",
        "command": "Lancer une commande", "lock": "Verrouiller l'écran", "custom": "Étape avancée",
        "play_pause": "Lecture/pause", "next": "Suivant", "previous": "Précédent", "stop": "Arrêter",
        "ph_app": "nom de l'application", "ph_url": "site ou adresse",
        "ph_folder": "téléchargements, documents ou un chemin",
        "ph_command": "commande (l'assistant demande confirmation)",
        "err_name": "Chaque routine a besoin d'un nom.", "err_duplicate": "Deux routines portent le même nom.",
        "err_empty": "La routine « {name} » n'a pas d'étapes.",
        "err_field": "Remplissez toutes les étapes de « {name} ».", "err_save": "Impossible d'enregistrer : {error}",
        "calendars_lead": "Connectez vos comptes pour que l'assistant y lise et crée des rendez-vous.",
        "new_events": "Les nouveaux rendez-vous vont dans", "local": "Agenda local de Notchly",
        "write_calendar": "Agenda qui reçoit les nouveaux", "not_connected": "Non connecté",
        "connected": "Connecté · {n} agenda(s)", "connect": "Connecter", "disconnect": "Déconnecter",
        "cancel": "Annuler", "waiting": "Terminez la connexion dans le navigateur…", "connecting": "Connexion…",
        "failed": "Échec de connexion : {error}", "open_page": "Ouvrir la page",
        "client_id": "ID client", "client_secret": "Code secret du client",
        "apple_id": "Identifiant Apple (e-mail)", "app_password": "Mot de passe d'application",
        "help_google": "Dans Google Cloud : activez la « Google Calendar API », créez un client OAuth de type "
                       "« Application de bureau » et collez ici l'ID et le code secret. Sur l'écran de consentement, "
                       "publiez l'application (« En production ») : en mode test la connexion expire au bout de "
                       "7 jours. Google signale une application non validée ; c'est la vôtre.",
        "help_outlook": "Dans Microsoft Entra : Inscriptions d'applications > Nouvelle inscription, en acceptant les "
                        "comptes professionnels et personnels. Dans Authentification, ajoutez la plateforme "
                        "« Applications mobiles et de bureau » avec http://localhost, puis collez ici l'ID client.",
        "help_icloud": "Sur account.apple.com > Connexion et sécurité > Mots de passe pour applications, créez-en un "
                       "pour Notchly. N'utilisez pas le mot de passe de votre compte Apple.",
    },
    "de": {
        "menu": "Routinen und Kalender",
        "title": "Notchly — Routinen und Kalender", "routines": "Routinen", "calendars": "Kalender",
        "routines_lead": "Ein Satz startet mehrere Aktionen. Sag dem Assistenten den Namen der Routine.",
        "new_routine": "Neue Routine", "routine": "Routine", "name": "Name (das sagst du)", "steps": "Schritte",
        "add_step": "Schritt hinzufügen", "save": "Speichern", "saved": "Gespeichert. Gilt ab der nächsten Anfrage.",
        "delete": "Routine löschen", "delete_confirm": "Zum Löschen erneut klicken",
        "no_routines": "Noch keine Routinen.",
        "unsaved": "Es gibt ungespeicherte Änderungen. Zum Verwerfen erneut schließen.",
        "open_app": "Programm öffnen", "close_app": "Programm schließen", "open_url": "Website öffnen",
        "open_folder": "Ordner öffnen", "volume": "Lautstärke (%)", "mute": "Stummschalten",
        "unmute": "Stummschaltung aufheben", "media": "Medien steuern", "wait": "Warten (Sekunden)",
        "command": "Befehl ausführen", "lock": "Bildschirm sperren", "custom": "Erweiterter Schritt",
        "play_pause": "Wiedergabe/Pause", "next": "Weiter", "previous": "Zurück", "stop": "Stopp",
        "ph_app": "Programmname", "ph_url": "Website oder Adresse", "ph_folder": "Downloads, Dokumente oder ein Pfad",
        "ph_command": "Befehl (der Assistent fragt vorher)",
        "err_name": "Jede Routine braucht einen Namen.", "err_duplicate": "Zwei Routinen haben denselben Namen.",
        "err_empty": "Die Routine „{name}“ hat keine Schritte.", "err_field": "Fülle alle Schritte von „{name}“ aus.",
        "err_save": "Speichern fehlgeschlagen: {error}",
        "calendars_lead": "Verbinde deine Konten, damit der Assistent dort Termine liest und anlegt.",
        "new_events": "Neue Termine gehen in", "local": "Lokaler Kalender von Notchly",
        "write_calendar": "Kalender für neue Termine", "not_connected": "Nicht verbunden",
        "connected": "Verbunden · {n} Kalender", "connect": "Verbinden", "disconnect": "Trennen",
        "cancel": "Abbrechen", "waiting": "Schließe die Anmeldung im Browser ab…", "connecting": "Verbinde…",
        "failed": "Nicht verbunden: {error}", "open_page": "Seite öffnen",
        "client_id": "Client-ID", "client_secret": "Clientschlüssel",
        "apple_id": "Apple-ID (E-Mail)", "app_password": "App-spezifisches Passwort",
        "help_google": "In Google Cloud: „Google Calendar API“ aktivieren, einen OAuth-Client vom Typ „Desktop-App“ "
                       "anlegen und ID und Schlüssel hier einfügen. Im Zustimmungsbildschirm die App veröffentlichen "
                       "(„In Produktion“): im Testmodus läuft die Anmeldung nach 7 Tagen ab. Google warnt, die App "
                       "sei nicht geprüft; es ist deine eigene.",
        "help_outlook": "In Microsoft Entra: App-Registrierungen > Neue Registrierung, für Organisations- und "
                        "persönliche Konten. Unter Authentifizierung die Plattform „Mobilgerät- und "
                        "Desktopanwendungen“ mit http://localhost hinzufügen und hier die Anwendungs-ID einfügen.",
        "help_icloud": "Auf account.apple.com > Anmeldung und Sicherheit > App-spezifische Passwörter eines für "
                       "Notchly erzeugen. Nicht das Passwort deiner Apple-ID verwenden.",
    },
    "it": {
        "menu": "Routine e calendari",
        "title": "Notchly — routine e calendari", "routines": "Routine", "calendars": "Calendari",
        "routines_lead": "Una frase avvia più azioni. Di' all'assistente il nome della routine.",
        "new_routine": "Nuova routine", "routine": "Routine", "name": "Nome (quello che dici)", "steps": "Passi",
        "add_step": "Aggiungi passo", "save": "Salva", "saved": "Salvato. Vale dalla prossima richiesta.",
        "delete": "Elimina routine", "delete_confirm": "Clicca di nuovo per eliminare",
        "no_routines": "Ancora nessuna routine.",
        "unsaved": "Ci sono modifiche non salvate. Chiudi di nuovo per scartarle.",
        "open_app": "Apri programma", "close_app": "Chiudi programma", "open_url": "Apri sito",
        "open_folder": "Apri cartella", "volume": "Volume (%)", "mute": "Silenzia", "unmute": "Riattiva audio",
        "media": "Controlla i media", "wait": "Attendi (secondi)", "command": "Esegui comando",
        "lock": "Blocca lo schermo", "custom": "Passo avanzato",
        "play_pause": "Riproduci/pausa", "next": "Successivo", "previous": "Precedente", "stop": "Ferma",
        "ph_app": "nome del programma", "ph_url": "sito o indirizzo", "ph_folder": "download, documenti o un percorso",
        "ph_command": "comando (l'assistente chiede conferma)",
        "err_name": "Ogni routine ha bisogno di un nome.", "err_duplicate": "Due routine hanno lo stesso nome.",
        "err_empty": "La routine “{name}” non ha passi.", "err_field": "Compila tutti i passi di “{name}”.",
        "err_save": "Non sono riuscito a salvare: {error}",
        "calendars_lead": "Collega i tuoi account perché l'assistente legga e crei appuntamenti.",
        "new_events": "I nuovi appuntamenti vanno in", "local": "Calendario locale di Notchly",
        "write_calendar": "Calendario che riceve i nuovi", "not_connected": "Non collegato",
        "connected": "Collegato · {n} calendari", "connect": "Collega", "disconnect": "Scollega",
        "cancel": "Annulla", "waiting": "Completa l'accesso nel browser…", "connecting": "Collegamento…",
        "failed": "Non collegato: {error}", "open_page": "Apri la pagina",
        "client_id": "ID client", "client_secret": "Client secret",
        "apple_id": "ID Apple (e-mail)", "app_password": "Password specifica per le app",
        "help_google": "In Google Cloud: attiva la “Google Calendar API”, crea un client OAuth di tipo “App desktop” "
                       "e incolla qui ID e secret. Nella schermata di consenso pubblica l'app (“In produzione”): in "
                       "modalità test l'accesso scade dopo 7 giorni. Google avvisa che l'app non è verificata; è la tua.",
        "help_outlook": "In Microsoft Entra: Registrazioni app > Nuova registrazione, con account aziendali e "
                        "personali. In Autenticazione aggiungi la piattaforma “Applicazioni per dispositivi mobili e "
                        "desktop” con http://localhost e incolla qui l'ID applicazione (client).",
        "help_icloud": "Su account.apple.com > Accesso e sicurezza > Password specifiche per le app, creane una per "
                       "Notchly. Non usare la password del tuo ID Apple.",
    },
}

# (campo, tipo do valor, chave do texto de exemplo)
MEDIA = ("play_pause", "next", "previous", "stop")
KINDS = {
    "open_app": ("name", "text", "ph_app"),
    "close_app": ("name", "text", "ph_app"),
    "open_url": ("url", "text", "ph_url"),
    "open_folder": ("path", "text", "ph_folder"),
    "volume": ("percent", "percent", None),
    "mute": None,
    "unmute": None,
    "media": ("action", "media", None),
    "wait": ("wait", "seconds", None),
    "command": ("command", "text", "ph_command"),
    "lock": None,
}
NEW_STEPS = {
    "open_app": {"tool": "open_app", "arguments": {"name": ""}},
    "close_app": {"tool": "close_app", "arguments": {"name": ""}},
    "open_url": {"tool": "open_url", "arguments": {"url": ""}},
    "open_folder": {"tool": "open_folder", "arguments": {"path": ""}},
    "volume": {"tool": "set_volume", "arguments": {"percent": 30}},
    "mute": {"tool": "set_volume", "arguments": {"mute": True}},
    "unmute": {"tool": "set_volume", "arguments": {"mute": False}},
    "media": {"tool": "media_control", "arguments": {"action": "play_pause"}},
    "wait": {"wait": 3},
    "command": {"tool": "run_command", "arguments": {"command": ""}},
    "lock": {"tool": "lock_screen", "arguments": {}},
}
TOOL_KINDS = {"open_app": "open_app", "close_app": "close_app", "open_url": "open_url",
              "open_folder": "open_folder", "media_control": "media", "run_command": "command",
              "lock_screen": "lock"}
HELP_PAGES = {
    "google": "https://console.cloud.google.com/apis/credentials",
    "outlook": "https://entra.microsoft.com/",
    "icloud": "https://account.apple.com/",
}
# (campo da conta, chave do texto, esconder o que se digita)
FIELDS = {
    "google": (("client_id", "client_id", False), ("client_secret", "client_secret", True)),
    "outlook": (("client_id", "client_id", False),),
    "icloud": (("username", "apple_id", False), ("password", "app_password", True)),
}


def texts(language):
    return TEXT.get(str(language).split("-")[0], TEXT["en"])


def routines_path():
    return config.CONFIG_DIR / "routines.json"


def accounts():
    return cloudcal.Accounts(config.DATA_DIR / "calendar_accounts.json")


def open_browser(url):
    if system.LINUX:      # sem as variáveis da AppImage, que atrapalham o navegador
        subprocess.Popen(["xdg-open", url], env=config.clean_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


# ---------- passos ----------

def kind_of(step):
    """O tipo de passo para a tela; "custom" é o que ela não sabe editar (mantido como está)."""
    if not isinstance(step, dict):
        return "custom"
    if "wait" in step:
        return "wait"
    tool, arguments = step.get("tool"), step.get("arguments") or {}
    if not isinstance(arguments, dict):
        return "custom"
    if tool == "set_volume":
        if "change" in arguments:
            return "custom"
        if "percent" in arguments:
            return "volume" if not arguments.get("mute") else "custom"
        return {True: "mute", False: "unmute"}.get(arguments.get("mute"), "custom")
    kind = TOOL_KINDS.get(tool)
    if kind is None:
        return "custom"
    field = KINDS[kind]
    allowed = {field[0]} if field else set()
    if kind == "command":
        allowed.add("reason")
    return kind if set(arguments) <= allowed else "custom"


def new_step(kind):
    return copy.deepcopy(NEW_STEPS[kind])


def value_of(step, kind):
    field = KINDS.get(kind)
    if field is None:
        return None
    source = step if kind == "wait" else step.get("arguments", {})
    return source.get(field[0], "")


def set_value(step, kind, value):
    field = KINDS[kind]
    target = step if kind == "wait" else step.setdefault("arguments", {})
    target[field[0]] = value


def describe(step):
    """Texto de um passo avançado, que a tela só mostra."""
    if not isinstance(step, dict):
        return str(step)[:80]
    arguments = step.get("arguments") or {}
    detail = ", ".join(f"{k}={v}" for k, v in arguments.items()) if isinstance(arguments, dict) else str(arguments)
    return f"{step.get('tool')}({detail})"[:120]


# ---------- rotinas ----------

class Routines:
    """As rotinas em edição. Nada vai para o disco antes de save()."""

    def __init__(self, path=None, language="en-US"):
        self.path = Path(path or routines_path())
        routines.ensure_file(self.path, language)
        self.items = []
        for name, value in load_json(self.path, {}).items():
            extra = dict(value) if isinstance(value, dict) else None
            steps = extra.pop("steps", []) if extra is not None else value
            if isinstance(steps, list):
                self.items.append({"name": str(name), "steps": steps, "extra": extra})
        self.saved = self._data()

    def _data(self):
        return copy.deepcopy({item["name"].strip(): item["steps"] if item["extra"] is None
                              else {**item["extra"], "steps": item["steps"]} for item in self.items})

    @property
    def dirty(self):
        return len(self.items) != len(self.saved) or self._data() != self.saved

    def add(self, label):
        taken = {item["name"] for item in self.items}
        number = len(self.items) + 1
        while f"{label} {number}" in taken:
            number += 1
        self.items.append({"name": f"{label} {number}", "steps": [], "extra": None})
        return len(self.items) - 1

    def problem(self):
        """(chave do texto, nome da rotina) do que impede salvar, ou None."""
        seen = set()
        for item in self.items:
            name = item["name"].strip()
            if not name:
                return "err_name", ""
            if name.casefold() in seen:
                return "err_duplicate", name
            seen.add(name.casefold())
            if not item["steps"]:
                return "err_empty", name
            for step in item["steps"]:
                kind = kind_of(step)
                if kind != "custom" and KINDS[kind] and str(value_of(step, kind)).strip() == "":
                    return "err_field", name
        return None

    def save(self, text):
        """(deu certo, mensagem para a tela)."""
        problem = self.problem()
        if problem:
            return False, text[problem[0]].format(name=problem[1])
        data = self._data()
        try:
            save_json(self.path, data)
        except OSError as error:
            return False, text["err_save"].format(error=error)
        self.saved = data
        return True, text["saved"]


# ---------- contas ----------

class Connector:
    """Faz o login numa thread; `done(erro ou None)` é chamado ao terminar (da thread)."""

    def __init__(self, store=None):
        self.store = store or accounts()
        self.stop = {}

    def busy(self, provider):
        return provider in self.stop

    def connect(self, provider, values, done):
        if self.busy(provider):
            return
        cancel = self.stop[provider] = threading.Event()

        def work():
            error = None
            try:
                if provider == "icloud":
                    account = cloudcal.connect_icloud(values.get("username"), values.get("password"))
                else:
                    account = cloudcal.connect_oauth(provider, values.get("client_id"), values.get("client_secret"),
                                                     open_browser, cancelled=cancel.is_set)
                if not cancel.is_set():
                    self.store.put(provider, account)
                    # A primeira conta conectada passa a receber os novos compromissos
                    if len(self.store.all()) == 1:
                        self.store.set_write_target(provider)
            except cloudcal.CalendarError as problem:
                error = None if problem.code == "cancelled" else str(problem)
            except Exception as problem:     # a janela não pode ficar presa em "conectando"
                error = f"{type(problem).__name__}: {problem}"
            self.stop.pop(provider, None)
            done(error)

        threading.Thread(target=work, daemon=True).start()

    def refresh(self, done):
        """Relê a lista de agendas de cada conta (e descobre login vencido); `done(provedor, erro ou None)`."""
        def work(provider, account):
            error = None
            try:
                cloudcal.refresh_calendars(provider, account, self.store)
                if self.store.get(provider):      # pode ter sido desconectada enquanto isso
                    self.store.put(provider, account)
            except Exception as problem:
                error = str(problem)
            done(provider, error)

        for provider, account in self.store.all().items():
            threading.Thread(target=work, args=(provider, account), daemon=True).start()

    def cancel(self, provider):
        if provider in self.stop:
            self.stop[provider].set()

    def disconnect(self, provider):
        self.store.remove(provider)

    def set_write_calendar(self, provider, calendar_id):
        account = self.store.get(provider)
        if account:
            account["write_calendar"] = calendar_id
            self.store.put(provider, account)
