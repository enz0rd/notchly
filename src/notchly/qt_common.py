"""Peças comuns do notch e do painel em Qt: cores, relógio de quadros e janelas."""

import os

import sys
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtQml import QQmlComponent, QQmlContext
from PySide6.QtQuick import QQuickWindow

if sys.platform == "win32":
    # Sem uma identidade própria, a barra de tarefas mostra as janelas como "pythonw"
    import ctypes
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.enz0rd.notchly")
    except (OSError, AttributeError):
        pass

if sys.platform == "darwin":
    # Sem isto o Qt transforma o processo em app comum (com ícone no Dock) ao iniciar.
    # Vale porque este módulo é importado antes de o QApplication ser criado.
    os.environ["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"

# Desenho na própria thread principal. Na thread separada do Qt, um paint() em Python
# pode travar tudo: ela espera o GIL e a principal, que o segura, espera por ela.
# Precisa ser definido antes de a primeira janela existir.
os.environ["QSG_RENDER_LOOP"] = "basic"


def ui_fonts(*linux):
    """As fontes do texto na tela. No Linux, as do sistema (`linux`); no Windows e no macOS elas
    não existem, e vale a Onest que vem com o Notchly, a mesma da configuração."""
    if sys.platform.startswith("linux"):
        return list(linux)
    for path in sorted((Path(__file__).resolve().parent / "fonts").glob("Onest*.ttf")):
        QFontDatabase.addApplicationFont(str(path))    # carregar de novo não faz mal
    return ["Onest", *linux]


def set_weight_axis(font, weight):
    """Peso das fontes variáveis (sem isto o negrito não aparece). O PySide6 6.8, do Debian 13,
    não cria o QFont.Tag a partir de um texto: lá vale só o setWeight."""
    try:
        font.setVariableAxis(QFont.Tag("wght"), float(weight))
    except (AttributeError, TypeError):
        pass


def rgba(r, g, b, a=1.0):
    clamp = lambda v: min(max(v, 0.0), 1.0)  # noqa: E731
    return QColor.fromRgbF(clamp(r), clamp(g), clamp(b), clamp(a))


class Ticker:
    """Chama step(dt) a ~60 quadros/s só enquanto há o que animar."""

    def __init__(self, step):
        self.step = step
        self.clock = QElapsedTimer()
        self.timer = QTimer()
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)

    def start(self):
        if not self.timer.isActive():
            self.clock.start()
            self.timer.start()

    def stop(self):
        self.timer.stop()

    def tick(self):
        if not self.step(self.clock.restart() / 1000):
            self.timer.stop()


LAYER_QML = """
import QtQuick
import org.kde.layershell 1.0 as LayerShell

Window {
    visible: false
    color: "transparent"
    flags: %(flags)s
    LayerShell.Window.scope: "%(scope)s"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: %(anchors)s
    LayerShell.Window.margins.top: %(top)d
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivity%(keyboard)s
    %(screen)s
}
"""


def layer_window(engine, scope, edges, screen=None, top=0, interactive=False):
    """Janela presa ao layer-shell (só dá para configurá-la pelo QML).

    `screen`: monitor escolhido; sem ele, o compositor usa o ativo. Só a propriedade
    do layer-shell vale: o setScreen() da janela é ignorado.
    `interactive`: recebe cliques e, depois de clicada, o teclado."""
    flags = "Qt.FramelessWindowHint"
    if not interactive:
        flags += " | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus"
    component = QQmlComponent(engine)
    component.setData((LAYER_QML % {
        "flags": flags, "scope": scope, "top": top,
        "anchors": " | ".join(f"LayerShell.Window.Anchor{edge}" for edge in edges),
        "keyboard": "OnDemand" if interactive else "None",
        "screen": ("LayerShell.Window.screen: targetScreen" if screen is not None
                   else "LayerShell.Window.wantsToBeOnActiveScreen: true")}).encode(), QUrl())
    context = QQmlContext(engine.rootContext())
    if screen is not None:
        context.setContextProperty("targetScreen", screen)
    window = component.create(context)
    if window is None:
        raise RuntimeError(component.errorString().strip())
    # sem essas referências o Qt apaga a janela junto com o componente
    window.component, window.context = component, context
    return window


def _objc():
    """send(alvo, seletor, ...) do Objective-C, e a classe NSApplication já pronta."""
    import ctypes
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    for function in (objc.sel_registerName, objc.objc_getClass):
        function.restype, function.argtypes = ctypes.c_void_p, [ctypes.c_char_p]

    def send(target, selector, *values, result=None, types=()):
        call = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p, *types)(("objc_msgSend", objc))
        return call(target, objc.sel_registerName(selector), *values)

    application = send(objc.objc_getClass(b"NSApplication"), b"sharedApplication", result=ctypes.c_void_p)
    return send, application


def mac_hide_from_dock(app):
    """macOS: sem ícone no Dock nem no Cmd+Tab (só a barra de menu). Cada processo Qt do
    Notchly chama isto: o Info.plist do app não vale para o python que ele abre."""
    if app.platformName() != "cocoa":
        return False
    import ctypes
    send, application = _objc()
    send(application, b"setActivationPolicy:", 1, types=(ctypes.c_long,))    # Accessory
    return True


def mac_activate(app):
    """macOS: traz as janelas para a frente (um app sem ícone no Dock não vem sozinho)."""
    if app.platformName() != "cocoa":
        return False
    import ctypes
    send, application = _objc()
    send(application, b"activateIgnoringOtherApps:", True, types=(ctypes.c_bool,))
    return True


def mac_over_menu_bar(app, window):
    """macOS: janela acima da barra de menu e em todos os espaços. No nível normal, o sistema
    a empurra para baixo da barra. Chame depois do show(), que redefine o nível."""
    if app.platformName() != "cocoa":
        return False
    import ctypes
    send, _application = _objc()

    native = send(int(window.winId()), b"window", result=ctypes.c_void_p)     # winId é o NSView
    if not native:
        return False
    send(native, b"setLevel:", 25, types=(ctypes.c_long,))      # NSStatusWindowLevel (a barra é 24)
    # todos os espaços, parada na troca deles, fora do Cmd+Tab, visível sobre tela cheia
    send(native, b"setCollectionBehavior:", 1 | 16 | 64 | 256, types=(ctypes.c_ulong,))
    send(native, b"setHasShadow:", False, types=(ctypes.c_bool,))
    return True


def plain_window(app, interactive=False):
    """Sem layer-shell: janela sem borda e sempre no topo."""
    window = QQuickWindow()
    flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
             | Qt.WindowType.Tool)
    if not interactive:
        flags |= Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
        if app.platformName() == "xcb":
            flags |= Qt.WindowType.X11BypassWindowManagerHint
    window.setFlags(flags)
    if sys.platform == "darwin":
        # Senão o macOS esconde janelas "Tool" quando o app não está na frente
        window.setProperty("_q_macAlwaysShowToolWindow", True)
    window.setColor(QColor(0, 0, 0, 0))
    return window
