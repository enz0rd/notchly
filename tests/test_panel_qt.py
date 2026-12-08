"""Cliques e ciclo de vida do painel em Qt. Pula sem PySide6 (rode com o Python do sistema):
    /usr/bin/python3 -m unittest tests.test_panel_qt
"""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "notchly"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine
    from PySide6.QtTest import QTest
except ImportError:
    QGuiApplication = None

CONFIRM = {"id": "c", "title": "Posso?", "blocks": [{"type": "confirm", "approve": "Aprovar", "deny": "Recusar"}],
           "timeout": 0}
INFO = {"id": "i", "title": "Info", "blocks": [
    {"type": "buttons", "items": [{"label": "Copiar tudo", "action": "copy", "value": "texto"}]},
    {"type": "links", "items": [{"title": "Um site", "url": "https://example.org/"}]}]}


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def items(root):
    for child in root.childItems():
        yield child
        yield from items(child)


@unittest.skipIf(QGuiApplication is None, "PySide6 não instalado")
class PanelQtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import panel_qt
        cls.module = panel_qt
        cls.real = (panel_qt.emit, panel_qt.open_uri, panel_qt.copy_text)
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.engine = QQmlEngine()
        cls.panel = panel_qt.Panel(cls.app, cls.engine, cls.app.primaryScreen(), layer=False)

    @classmethod
    def tearDownClass(cls):
        cls.module.emit, cls.module.open_uri, cls.module.copy_text = cls.real
        cls.panel.window.hide()

    def setUp(self):
        self.events, self.opened, self.copied = [], [], []
        self.module.emit = lambda panel_id, action, **extra: self.events.append((panel_id, action))
        self.module.open_uri = self.opened.append
        self.module.copy_text = self.copied.append
        self.panel.handle(None)
        wait(700)

    def show(self, data, **extra):
        self.panel.handle(dict(data, **extra))
        wait(900)
        self.events.clear()

    def click(self, text):
        item = next(i for i in items(self.panel.view) if i.property("text") == text and i.isVisible())
        center = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(self.panel.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        wait(50)

    def test_approve_answers_once_and_closes(self):
        self.show(CONFIRM)
        self.click("Aprovar")
        wait(800)
        self.assertEqual(self.events, [("c", "approve")])
        self.assertFalse(self.panel.window.isVisible())

    def test_deny_close_button_and_escape_all_deny_a_confirmation(self):
        for press in (lambda: self.click("Recusar"), lambda: self.click("✕"), self.escape):
            self.show(CONFIRM)
            press()
            self.assertEqual(self.events, [("c", "deny")])
            wait(700)

    def escape(self):
        QTest.mouseClick(self.panel.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(200, 40))
        wait(200)
        QTest.keyClick(self.panel.window, Qt.Key.Key_Escape)
        wait(50)

    def test_replacing_a_pending_confirmation_reports_it_closed(self):
        self.show(CONFIRM)
        self.panel.handle(INFO)
        self.assertEqual(self.events, [("c", "closed")])

    def test_late_updates_and_foreign_close_are_ignored(self):
        self.panel.handle(dict(INFO, update=True))
        self.assertIsNone(self.panel.current)
        self.show(INFO)
        self.panel.handle({"close": "outro"})
        self.assertIsNotNone(self.panel.current)

    def test_timeout_pauses_under_the_mouse(self):
        self.show(INFO, timeout=1)
        self.panel.hover(True)
        wait(1400)
        self.assertEqual(self.events, [])
        self.panel.hover(False)
        wait(1400)
        self.assertEqual(self.events, [("i", "closed")])

    def test_copy_and_link_buttons(self):
        self.show(INFO)
        self.click("Copiar tudo")
        self.click("Um site")
        self.assertEqual((self.copied, self.opened), (["texto"], ["https://example.org/"]))
        self.assertEqual(self.events, [("i", "copied"), ("i", "open")])


if __name__ == "__main__":
    unittest.main()
