import tempfile
import unittest
from pathlib import Path
from unittest import mock

from notchly import vdesk


class PrivateBusTest(unittest.TestCase):
    def test_notifications_are_blocked_before_standard_services(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(vdesk, "BUS_DIR", Path(tmp)):
            conf = vdesk.private_bus_config().read_text()
            service = (Path(tmp) / "services" / "org.freedesktop.Notifications.service").read_text()
        self.assertIn("Exec=/bin/false", service)
        # nossa pasta vem antes da configuração padrão (que traz as pastas do usuário)
        self.assertLess(conf.index("<servicedir>"), conf.index("<include>") if "<include>" in conf
                        else conf.index("<standard_session_servicedirs/>"))


if __name__ == "__main__":
    unittest.main()
