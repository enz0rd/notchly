"""Agendas online (respostas falsas no lugar da rede) e a tela de rotinas e agendas."""

import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from unittest import mock

from notchly import actions, agenda, cloudcal, manage_core, organizer

DAY = date(2026, 12, 11)


def local_clock(utc_text):
    moment = datetime.fromisoformat(utc_text).replace(tzinfo=timezone.utc).astimezone()
    return f"{moment:%H:%M}"


def answer(data, status=200, headers=None):
    return status, headers or {}, data if isinstance(data, bytes) else json.dumps(data).encode()


class FakeNetwork:
    """Substitui cloudcal._request: `routes` é [(método, pedaço do endereço, resposta)]."""

    def __init__(self, *routes):
        self.routes, self.calls = list(routes), []

    def __call__(self, method, url, headers=None, body=None):
        self.calls.append((method, url, headers or {}, body))
        for wanted, piece, result in self.routes:
            if method == wanted and piece in url:
                return result
        raise AssertionError(f"pedido inesperado: {method} {url}")


def account(**extra):
    return {"client_id": "id", "access_token": "t", "expires": 4e12, "refresh_token": "r",
            "write_calendar": "cal", "calendars": [{"id": "cal", "name": "Pessoal", "writable": True,
                                                    "primary": True, "shown": True}], **extra}


class TempStore(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = cloudcal.Accounts(self.folder / "accounts.json")


class ParserTest(unittest.TestCase):
    def events(self, body, first=date(2026, 12, 1), days=31):
        return [(e["date"].day, e["title"]) for e in agenda.parse(agenda.HEADER + body + agenda.FOOTER, first, days)]

    def test_moved_and_cancelled_occurrences_replace_the_original(self):
        body = ("BEGIN:VEVENT\r\nUID:a\r\nDTSTART:20261204T100000\r\nRRULE:FREQ=WEEKLY;COUNT=4\r\n"
                "SUMMARY:Sync\r\nEND:VEVENT\r\n"
                "BEGIN:VEVENT\r\nUID:a\r\nRECURRENCE-ID:20261211T100000\r\nDTSTART:20261212T100000\r\n"
                "SUMMARY:Sync movida\r\nEND:VEVENT\r\n"
                "BEGIN:VEVENT\r\nUID:a\r\nRECURRENCE-ID:20261218T100000\r\nDTSTART:20261218T100000\r\n"
                "STATUS:CANCELLED\r\nSUMMARY:Sync\r\nEND:VEVENT\r\n")
        self.assertEqual(self.events(body), [(4, "Sync"), (12, "Sync movida"), (25, "Sync")])

    def test_monthly_rules_by_weekday_and_day(self):
        body = ("BEGIN:VEVENT\r\nUID:b\r\nDTSTART:20261110T090000\r\nRRULE:FREQ=MONTHLY;BYDAY=2TU\r\n"
                "SUMMARY:Segunda terça\r\nEND:VEVENT\r\n"
                "BEGIN:VEVENT\r\nUID:c\r\nDTSTART:20261127T090000\r\nRRULE:FREQ=MONTHLY;BYDAY=-1FR\r\n"
                "SUMMARY:Última sexta\r\nEND:VEVENT\r\n"
                "BEGIN:VEVENT\r\nUID:d\r\nDTSTART:20261115T090000\r\nRRULE:FREQ=MONTHLY;BYMONTHDAY=15\r\n"
                "SUMMARY:Dia 15\r\nEND:VEVENT\r\n")
        self.assertEqual(self.events(body), [(8, "Segunda terça"), (15, "Dia 15"), (25, "Última sexta")])


class GoogleTest(TempStore):
    def test_reads_timed_and_all_day_events(self):
        self.store.put("google", account())
        network = FakeNetwork(("GET", "/events?", answer({"items": [
            {"id": "1", "summary": "Reunião", "start": {"dateTime": "2026-12-11T18:00:00Z"}},
            {"id": "2", "summary": "Viagem", "start": {"date": "2026-12-10"}, "end": {"date": "2026-12-13"}},
            {"id": "3", "status": "cancelled", "start": {"date": "2026-12-11"}}]})))
        with mock.patch.object(cloudcal, "_request", network):
            found, problems = cloudcal.events(self.store, DAY, 1)
        self.assertEqual(problems, [])
        self.assertEqual([(e["title"], e["time"]) for e in found],
                         [("Reunião", local_clock("2026-12-11T18:00:00")), ("Viagem", "")])
        self.assertIn("singleEvents=true", network.calls[0][1])

    def test_expired_token_is_renewed_and_saved(self):
        self.store.put("google", account(expires=0, client_secret="s"))
        network = FakeNetwork(("POST", "oauth2.googleapis.com/token", answer({"access_token": "novo"})),
                              ("POST", "/events", answer({"id": "ev1"})))
        with mock.patch.object(cloudcal, "_request", network):
            self.assertEqual(cloudcal.add(self.store, "google", "Dentista", DAY, time(15, 0)), "ev1")
        self.assertEqual(network.calls[1][2]["Authorization"], "Bearer novo")
        self.assertEqual(self.store.get("google")["access_token"], "novo")
        self.assertEqual(json.loads(network.calls[1][3])["summary"], "Dentista")

    def test_one_broken_account_does_not_hide_the_others(self):
        self.store.put("google", account())
        self.store.put("outlook", account())
        network = FakeNetwork(
            ("GET", "googleapis.com", answer({"error": {"message": "revogado"}}, 401)),
            ("GET", "graph.microsoft.com", answer({"value": [
                {"id": "o1", "subject": "Almoço", "start": {"dateTime": "2026-12-11T15:00:00.0000000"},
                 "end": {"dateTime": "2026-12-11T16:00:00.0000000"}},
                {"id": "o2", "subject": "Folga", "isAllDay": True,
                 "start": {"dateTime": "2026-12-11T03:00:00.0000000"},
                 "end": {"dateTime": "2026-12-12T03:00:00.0000000"}}]})))
        with mock.patch.object(cloudcal, "_request", network):
            found, problems = cloudcal.events(self.store, DAY, 1)
        self.assertEqual({e["title"] for e in found}, {"Almoço", "Folga"})
        self.assertEqual(len(problems), 1)
        self.assertIn("revogado", problems[0])


    def test_deleted_calendar_does_not_hide_the_others_and_leaves_the_list(self):
        calendars = [{"id": name, "name": name, "writable": True, "primary": name == "cal", "shown": True}
                     for name in ("cal", "antiga")]
        self.store.put("google", account(calendars=calendars))
        network = FakeNetwork(
            ("GET", "/calendars/antiga/events", answer({"error": {"message": "Not Found"}}, 404)),
            ("GET", "/calendars/cal/events", answer({"items": [
                {"id": "1", "summary": "Fica", "start": {"date": "2026-12-11"}, "end": {"date": "2026-12-12"}}]})),
            ("GET", "calendarList", answer({"items": [{"id": "cal", "summary": "cal", "accessRole": "owner",
                                                       "primary": True}]})))
        with mock.patch.object(cloudcal, "_request", network):
            found, problems = cloudcal.events(self.store, DAY, 1)
        self.assertEqual(([e["title"] for e in found], problems), (["Fica"], []))
        self.assertEqual([c["id"] for c in self.store.get("google")["calendars"]], ["cal"])

    def test_slow_calendar_is_given_up(self):
        self.store.put("google", account())
        release = threading.Event()
        self.addCleanup(release.set)
        with mock.patch.object(cloudcal, "_request", lambda *a: release.wait(5) and answer({})):
            found, problems = cloudcal.events(self.store, DAY, 1, deadline=0.1)
        self.assertEqual(found, [])
        self.assertIn("took too long", problems[0])


class ICloudTest(TempStore):
    def test_connect_read_add_and_remove(self):
        principal = ('<d:multistatus xmlns:d="DAV:"><d:response><d:propstat><d:prop><d:current-user-principal>'
                     '<d:href>/1/principal/</d:href></d:current-user-principal></d:prop></d:propstat>'
                     '</d:response></d:multistatus>').encode()
        home = ('<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response><d:propstat>'
                '<d:prop><c:calendar-home-set><d:href>https://p1-caldav.icloud.com/1/calendars/</d:href>'
                '</c:calendar-home-set></d:prop></d:propstat></d:response></d:multistatus>').encode()
        calendars = ('<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                     '<d:response><d:href>/1/calendars/home/</d:href><d:propstat><d:prop>'
                     '<d:displayname>Casa</d:displayname><d:resourcetype><d:collection/><c:calendar/>'
                     '</d:resourcetype><c:supported-calendar-component-set><c:comp name="VEVENT"/>'
                     '</c:supported-calendar-component-set></d:prop></d:propstat></d:response>'
                     '<d:response><d:href>/1/calendars/tasks/</d:href><d:propstat><d:prop>'
                     '<d:resourcetype><c:calendar/></d:resourcetype><c:supported-calendar-component-set>'
                     '<c:comp name="VTODO"/></c:supported-calendar-component-set></d:prop></d:propstat>'
                     '</d:response></d:multistatus>').encode()
        data = (agenda.HEADER + agenda.block("Yoga", DAY, time(7, 0), 60, "y") + agenda.FOOTER)
        report = ('<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response>'
                  '<d:href>/1/calendars/home/y.ics</d:href><d:propstat><d:prop><c:calendar-data>'
                  f'{data}</c:calendar-data></d:prop></d:propstat></d:response></d:multistatus>').encode()
        network = FakeNetwork(
            ("PROPFIND", "https://caldav.icloud.com/1/principal/", answer(home, 207)),
            ("PROPFIND", "https://caldav.icloud.com/", answer(principal, 207)),
            ("PROPFIND", "p1-caldav.icloud.com/1/calendars/", answer(calendars, 207)),
            ("REPORT", "/home/", answer(report, 207)),
            ("PUT", "/home/", answer(b"", 201)),
            ("DELETE", "/home/y.ics", answer(b"", 204)))
        with mock.patch.object(cloudcal, "_request", network):
            self.store.put("icloud", cloudcal.connect_icloud("a@b.c", "abcd"))
            self.assertEqual([c["name"] for c in self.store.get("icloud")["calendars"]], ["Casa"])
            found, problems = cloudcal.events(self.store, DAY, 1)
            self.assertEqual((problems, found[0]["title"], found[0]["time"]), ([], "Yoga", "07:00"))
            url = cloudcal.add(self.store, "icloud", "Cinema", DAY, None)
            cloudcal.remove(self.store, found[0])
        self.assertTrue(url.startswith("https://p1-caldav.icloud.com/1/calendars/home/"))
        self.assertEqual(network.calls[-1][:2], ("DELETE", found[0]["uid"]))

    def test_password_never_leaves_icloud(self):
        network = FakeNetwork(("PROPFIND", "icloud.com",
                               answer(b"", 302, {"Location": "https://example.com/"})))
        with mock.patch.object(cloudcal, "_request", network), self.assertRaises(cloudcal.CalendarError):
            cloudcal.connect_icloud("a@b.c", "abcd")
        self.assertEqual(len(network.calls), 1)

    def test_accounts_file_is_private(self):
        self.store.put("icloud", {"password": "x"})
        if os.name == "posix":
            self.assertEqual((self.folder / "accounts.json").stat().st_mode & 0o777, 0o600)


class SignInTest(unittest.TestCase):
    def browser(self, tamper=False):
        """Finge o navegador: volta para o endereço local com o código."""
        def open_browser(url):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            self.query = query
            redirect = query["redirect_uri"].replace("localhost", "127.0.0.1")

            def hit():
                if tamper:     # outra página tentando entregar um código sem o state certo
                    try:
                        urllib.request.urlopen(redirect + "/?code=falso&state=x", timeout=5)
                    except OSError:
                        pass
                urllib.request.urlopen(f"{redirect}/?code=bom&state={query['state']}", timeout=5).read()

            threading.Thread(target=hit, daemon=True).start()
        return open_browser

    def test_code_is_exchanged_with_pkce(self):
        network = FakeNetwork(("POST", "token", answer({"access_token": "a", "refresh_token": "r"})),
                              ("GET", "calendarList", answer({"items": [
                                  {"id": "me", "summary": "Eu", "accessRole": "owner", "primary": True}]})))
        with mock.patch.object(cloudcal, "_request", network):
            result = cloudcal.connect_oauth("google", "cid", "sec", self.browser(tamper=True), timeout=10)
        sent = dict(urllib.parse.parse_qsl(network.calls[0][3].decode()))
        self.assertEqual((sent["code"], sent["client_secret"]), ("bom", "sec"))
        self.assertEqual(self.query["code_challenge_method"], "S256")
        self.assertTrue(sent["code_verifier"])
        self.assertEqual((result["write_calendar"], result["refresh_token"]), ("me", "r"))

    def test_silent_connection_does_not_block_the_redirect(self):
        idle = []

        def open_browser(url):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            port = urllib.parse.urlsplit(query["redirect_uri"]).port
            idle.append(socket.create_connection(("127.0.0.1", port)))    # conexão que nunca fala
            threading.Thread(target=lambda: urllib.request.urlopen(
                f"http://127.0.0.1:{port}/?code=bom&state={query['state']}", timeout=20).read(), daemon=True).start()

        network = FakeNetwork(("POST", "token", answer({"access_token": "a"})),
                              ("GET", "calendarList", answer({"items": []})))
        with mock.patch.object(cloudcal, "_request", network):
            self.assertEqual(cloudcal.connect_oauth("google", "cid", "", open_browser, timeout=15)["access_token"], "a")
        idle[0].close()

    def test_can_be_cancelled(self):
        with self.assertRaises(cloudcal.CalendarError) as raised:
            cloudcal.connect_oauth("outlook", "cid", "", lambda url: None, cancelled=lambda: True)
        self.assertEqual(raised.exception.code, "cancelled")


class ToolTest(TempStore):
    def setUp(self):
        super().setUp()
        organizer.setup({"language": "pt-BR"}, data_dir=self.folder, config_dir=self.folder, state_dir=self.folder)
        self.store = organizer.calendar_accounts
        self.store.put("google", account())
        self.store.set_write_target("google")
        for name, value in (("_show", lambda *a, **k: None), ("_confirm", lambda *a, **k: True)):
            patch = mock.patch.object(actions, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        strings = mock.patch.dict(actions.strings, {"confirm_delete": "{what}?"})
        strings.start()
        self.addCleanup(strings.stop)

    def test_new_events_go_to_the_chosen_account(self):
        network = FakeNetwork(("POST", "/events", answer({"id": "ev1"})),
                              ("GET", "/events?", answer({"items": []})))
        with mock.patch.object(cloudcal, "_request", network):
            result = organizer.calendar("add", title="Dentista", date="2026-12-11", time="15:00")
        self.assertIn("in Google", result)
        self.assertFalse(organizer.calendar_file.exists())

    def test_offline_event_is_kept_locally_and_said(self):
        def offline(*args, **kwargs):
            raise cloudcal.CalendarError("sem rede", "network")
        with mock.patch.object(cloudcal, "_request", offline):
            result = organizer.calendar("add", title="Dentista", date="2026-12-11")
            listed = organizer.calendar("list", date="2026-12-11")
        self.assertIn("local calendar only", result)
        self.assertIn("Dentista", listed)
        self.assertIn("Could not read: Google", listed)

    def test_listing_marks_untrusted_and_remove_deletes_remotely(self):
        actions.untrusted_seen = False
        network = FakeNetwork(
            ("GET", "/events?", answer({"items": [{"id": "z", "summary": "Convite", "start": {"date": "2026-12-11"},
                                                   "end": {"date": "2026-12-12"}}]})),
            ("DELETE", "/events/z", answer(b"", 204)))
        with mock.patch.object(cloudcal, "_request", network):
            self.assertIn("Convite", organizer.calendar("list", date="2026-12-11"))
            self.assertTrue(actions.untrusted_seen)
            self.assertEqual(organizer.calendar("remove", title="convite", date="2026-12-11"), "Removed.")
        self.assertIn("DELETE", [call[0] for call in network.calls])

    def tearDown(self):
        actions.untrusted_seen = False


class RoutineScreenTest(TempStore):
    def model(self, data=None):
        path = self.folder / "routines.json"
        if data is not None:
            path.write_text(json.dumps(data), encoding="utf-8")
        return manage_core.Routines(path, "pt-BR")

    def test_unknown_steps_and_extra_keys_survive_saving(self):
        data = {"a": {"note": "minha", "steps": [{"tool": "notes", "arguments": {"action": "list"}},
                                                 {"tool": "set_volume", "arguments": {"change": 10}},
                                                 {"tool": "set_volume", "arguments": {"mute": False, "percent": 30}}]}}
        model = self.model(data)
        steps = model.items[0]["steps"]
        self.assertEqual([manage_core.kind_of(s) for s in steps], ["custom", "custom", "volume"])
        manage_core.set_value(steps[2], "volume", 50)
        self.assertTrue(model.save(manage_core.texts("pt"))[0])
        saved = json.loads((self.folder / "routines.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["a"]["note"], "minha")
        self.assertEqual(saved["a"]["steps"][2]["arguments"], {"mute": False, "percent": 50})

    def test_invalid_routines_are_not_saved(self):
        model = self.model({"a": [{"wait": 1}]})
        self.assertFalse(model.dirty)
        index = model.add("Rotina")
        self.assertTrue(model.dirty)
        self.assertEqual(model.problem()[0], "err_empty")
        model.items[index]["steps"].append(manage_core.new_step("open_app"))
        self.assertEqual(model.problem()[0], "err_field")
        model.items[index]["name"] = "A"
        self.assertEqual(model.problem()[0], "err_duplicate")
        self.assertFalse(model.save(manage_core.texts("pt"))[0])

    def test_every_step_kind_is_a_real_tool_and_every_language_is_complete(self):
        for kind in manage_core.KINDS:
            step = manage_core.new_step(kind)
            self.assertEqual(manage_core.kind_of(step), kind)
            if kind != "wait":
                self.assertIn(step["tool"], actions.FUNCTIONS)
        keys = set(manage_core.TEXT["en"])
        for language, text in manage_core.TEXT.items():
            self.assertEqual(set(text), keys, language)

    def test_qt_window(self):
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("sem PySide6")
        import sys
        sys.path.insert(0, str(Path(manage_core.__file__).parent))
        app = QApplication.instance() or QApplication([])
        import manage_qt
        window = manage_qt.Window("pt-BR", self.model({"a": [{"wait": 1}]}), manage_core.Connector(self.store))
        item = window.model.items[0]
        window.add_step(item, "mute")
        window.move(item, 1, -1)
        window.add_routine()
        self.assertEqual(len(window.model.items), 2)
        self.assertFalse(window.close())      # há mudanças: o primeiro fechar só avisa
        self.assertTrue(window.close())
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
