import json
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from notchly import actions, web

PRODUCT = """<html><head><title>RTX 4070 | Loja</title><script>var x = "não mostrar";</script></head>
<body><nav><a href="/menu">Menu do site</a></nav>
<main><h1>Placa de vídeo RTX 4070</h1>
<p>Placa com 12 GB de memória GDDR6X, ideal para jogos em 1440p e criação de conteúdo.</p>
<table><tr><th>Modelo</th><th>Preço</th></tr><tr><td>RTX 4070 Dual</td><td>R$ 4.399</td></tr>
<tr><td>RTX 4070 Super</td><td>R$ 4.899</td></tr></table>
<p>Frete grátis para todo o Brasil em compras acima de R$ 299, com entrega em até 5 dias úteis.</p>
<p>Garantia de 3 anos direto com o fabricante e suporte técnico especializado em português.</p>
<a href="/produto/rtx-4070-super">Ver RTX 4070 Super</a></main>
<footer>Rodapé com links</footer></body></html>"""


def fake_response(body, content_type="text/html; charset=utf-8", url="https://loja.example/rtx"):
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = body.encode() if isinstance(body, str) else body
    response.geturl.return_value = url
    response.headers = {"Content-Type": content_type}
    return response


def fake_opener(response):
    opener = Mock()
    opener.open.return_value = response
    return patch.object(web, "build_opener", return_value=opener)


class ExtractTest(unittest.TestCase):
    def test_keeps_main_content_tables_and_links(self):
        title, text, links = web.extract(PRODUCT, "https://loja.example/rtx")
        self.assertEqual(title, "RTX 4070 | Loja")
        self.assertIn("## Placa de vídeo RTX 4070", text)
        self.assertIn("RTX 4070 Dual | R$ 4.399", text)
        self.assertNotIn("não mostrar", text)
        self.assertNotIn("Menu do site", text)
        self.assertNotIn("Rodapé", text)
        self.assertIn(("Ver RTX 4070 Super", "https://loja.example/produto/rtx-4070-super"), links)

    def test_long_pages_focus_on_the_query(self):
        text = "\n".join(f"linha de enchimento {i}" for i in range(2000)) + "\nRTX 4070 por R$ 4.399\nfim"
        body, cut = web.focus(text, "rtx 4070 preço", limit=500)
        self.assertTrue(cut)
        self.assertIn("RTX 4070 por R$ 4.399", body)
        self.assertLessEqual(len(body), 500)


    def test_lines_with_more_query_words_come_first(self):
        filler = "\n".join(f"enchimento {i}" for i in range(300))
        text = f"{filler}\nPlaca RTX 5060\nR$ 2.000\n{filler}\nPlaca RTX 4070\nR$\n4.399\n{filler}"
        body, _ = web.focus(text, "rtx 4070", limit=60)
        self.assertIn("Placa RTX 4070\nR$\n4.399", body)
        self.assertNotIn("5060", body)

    def test_store_products_come_from_structured_data(self):
        page = """<script type="application/ld+json">[{"@type": "Product", "name": "RTX 4070 Dual",
            "url": "/produto/1", "offers": {"@type": "Offer", "price": "4399.90", "priceCurrency": "BRL"}},
            {"@type": "Product", "name": "RX 7800", "offers": [{"lowPrice": 3000, "highPrice": 3500,
            "priceCurrency": "BRL"}]}]</script><script type="application/ld+json">{bad json</script>"""
        items = web.products(page, "https://loja.example/busca", "rx 7800")
        self.assertEqual(items[0], ("RX 7800", "BRL 3000–3500", ""))
        self.assertIn(("RTX 4070 Dual", "BRL 4399.90", "https://loja.example/produto/1"), items)

    def test_accented_addresses_are_encoded(self):
        self.assertEqual(web.ascii_url("https://pt.wikipedia.org/wiki/São_Paulo?q=preço"),
                         "https://pt.wikipedia.org/wiki/S%C3%A3o_Paulo?q=pre%C3%A7o")
        self.assertEqual(web.ascii_url("https://açaí.example/"),
                         "https://" + "açaí".encode("idna").decode() + ".example/")


class FetchPageTest(unittest.TestCase):
    def test_reads_a_public_page(self):
        with patch.object(web, "public_host", return_value=True), fake_opener(fake_response(PRODUCT)):
            result = web.fetch_page("loja.example/rtx", "preço")
        self.assertIn("Page: RTX 4070 | Loja — https://loja.example/rtx", result)
        self.assertIn("R$ 4.899", result)
        self.assertIn("Links on the page:", result)

    def test_refuses_local_and_private_addresses(self):
        for url in ("http://127.0.0.1:11434/api/tags", "http://localhost/", "http://192.168.0.1/",
                    "file:///etc/passwd"):
            with self.assertRaises(web.PageError):
                web.fetch_page(url)

    def test_redirect_to_a_private_address_is_refused(self):
        handler = web._CheckedRedirect()
        with self.assertRaises(web.PageError):
            handler.redirect_request(Mock(), None, 302, "Found", {}, "http://127.0.0.1:11434/")

    def test_bot_check_and_javascript_pages_are_reported(self):
        challenge = "<html><title>Just a moment...</title><body>Checking your browser</body></html>"
        with patch.object(web, "public_host", return_value=True), fake_opener(fake_response(challenge)):
            with self.assertRaisesRegex(web.PageError, "human verification"):
                web.fetch_page("https://loja.example/")
        empty = "<html><body><div id=root></div><script src=app.js></script></body></html>"
        with patch.object(web, "public_host", return_value=True), fake_opener(fake_response(empty)):
            with self.assertRaisesRegex(web.PageError, "JavaScript"):
                web.fetch_page("https://loja.example/")

    def test_binary_files_are_not_read(self):
        with patch.object(web, "public_host", return_value=True), \
                fake_opener(fake_response(b"%PDF-1.7", "application/pdf")):
            with self.assertRaisesRegex(web.PageError, "application/pdf"):
                web.fetch_page("https://loja.example/manual.pdf")

    def test_javascript_store_pages_still_return_products(self):
        page = ('<html><body><div id=root></div><script type="application/ld+json">{"@type": "Product", '
                '"name": "RTX 4070", "offers": {"price": "4399", "priceCurrency": "BRL"}}</script></body></html>')
        with patch.object(web, "public_host", return_value=True), fake_opener(fake_response(page)):
            result = web.fetch_page("https://loja.example/busca")
        self.assertIn("- RTX 4070 — BRL 4399", result)

    def test_computer_read_uses_devtools_without_a_screenshot(self):
        actions.reset_task()
        desktop = Mock()
        with patch.object(actions, "desktop", desktop), patch.object(actions, "allow_computer", True), \
                patch.object(web, "read_browser_page", return_value="Page: Ofertas") as read:
            result = actions.computer("read", query="rtx 4070")
        self.assertEqual(result, "Page: Ofertas")
        self.assertEqual(read.call_args[0][2], "rtx 4070")
        desktop.screenshot.assert_not_called()

    def test_read_page_tool_points_to_the_desktop_browser_when_it_fails(self):
        actions.reset_task()
        with patch.object(web, "fetch_page", side_effect=web.PageError("the page shows almost no text")), \
                patch.object(actions, "desktop", object()), patch.object(actions, "allow_computer", True):
            result = actions.call("read_page", {"url": "https://loja.example/"})
        self.assertIn("Could not read the page", result)
        self.assertIn("computer action=read", result)


def json_response(data):
    return fake_response(json.dumps(data), "application/json")


class ContextTest(unittest.TestCase):
    def test_older_page_reads_are_shortened(self):
        from notchly import engine
        old = {"role": "tool", "content": web.UNTRUSTED + "x" * 5000}
        other = {"role": "tool", "content": "y" * 5000}
        engine.shorten_old_pages([old, other])
        self.assertLess(len(old["content"]), 1700)
        self.assertEqual(len(other["content"]), 5000)

    def test_page_text_is_marked_as_data(self):
        self.assertTrue(web.format_page("t", "https://a.example", "texto", []).startswith(web.UNTRUSTED))

    def test_repeat_guard_allows_reads_with_different_queries(self):
        actions.reset_task()
        with patch.object(actions, "desktop", Mock()), patch.object(actions, "allow_computer", True), \
                patch.object(web, "read_browser_page", side_effect=lambda d, u, q: f"Page {q}"):
            results = [actions.computer("read", query=q) for q in ("preço", "frete", "garantia")]
        self.assertEqual(results, ["Page preço", "Page frete", "Page garantia"])


class SearchBackendsTest(unittest.TestCase):
    def setUp(self):
        actions.reset_task()

    def tearDown(self):
        actions.search_config = {}

    def test_searxng_is_used_when_configured(self):
        actions.search_config = {"searxng_url": "http://localhost:8888", "language": "pt-BR"}
        data = {"results": [{"title": "RTX 4070", "url": "https://kabum.example/rtx", "content": "R$ 4.399"}]}
        with patch.object(actions, "urlopen", return_value=json_response(data)) as urlopen:
            result = actions.web_search("rtx 4070")
        self.assertIn("1. RTX 4070 — https://kabum.example/rtx", result)
        self.assertIn("read_page", result)
        url = urlopen.call_args[0][0].full_url
        self.assertTrue(url.startswith("http://localhost:8888/search?q=rtx+4070&format=json"))

    def test_brave_sends_the_key_in_a_header(self):
        actions.search_config = {"brave_api_key": "chave-de-teste", "language": "pt-BR"}
        data = {"web": {"results": [{"title": "<strong>RTX</strong> 4070", "url": "https://loja.example/",
                                     "description": "a partir de R$ 4.399"}]}}
        with patch.object(actions, "urlopen", return_value=json_response(data)) as urlopen:
            result = actions.web_search("rtx 4070")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_header("X-subscription-token"), "chave-de-teste")
        self.assertNotIn("chave-de-teste", request.full_url)
        self.assertIn("search_lang=pt-br", request.full_url)
        self.assertIn("1. RTX 4070 — https://loja.example/", result)

    def test_falls_back_to_duckduckgo_when_the_first_engine_fails(self):
        actions.search_config = {"searxng_url": "http://localhost:8888"}
        ddg = fake_response('<a class="result__a" href="https://loja.example/rtx">RTX 4070</a>')

        def fake_urlopen(request, timeout=None):
            if "localhost:8888" in request.full_url:
                raise OSError("connection refused")
            return ddg

        with patch.object(actions, "urlopen", side_effect=fake_urlopen):
            result = actions.web_search("rtx 4070")
        self.assertIn("https://loja.example/rtx", result)

    def test_all_engines_failing_is_reported(self):
        actions.search_config = {"searxng_url": "http://localhost:8888"}
        with patch.object(actions, "urlopen", side_effect=OSError("offline")):
            result = actions.web_search("rtx 4070")
        self.assertIn("Search failed", result)
        self.assertIn("SearXNG: offline", result)


class FakeDevTools:
    """Servidor WebSocket mínimo que responde ao Runtime.evaluate como o Chromium."""

    def __init__(self, value):
        self.value = value
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.received = None
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        conn, _ = self.server.accept()
        file = conn.makefile("rb")
        while file.readline() not in (b"\r\n", b""):
            pass
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        first, second = file.read(2)
        size = second & 0x7F
        if size == 126:
            size = struct.unpack("!H", file.read(2))[0]
        mask = file.read(4)
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(file.read(size)))
        self.received = json.loads(payload)
        # Um evento antes da resposta e uma resposta grande (tamanho de 64 bits)
        for message in ({"method": "Runtime.executionContextCreated"},
                        {"id": 1, "result": {"result": {"type": "object", "value": self.value}}}):
            data = json.dumps(message).encode()
            header = bytes([0x81]) + (bytes([len(data)]) if len(data) < 126 else
                                      bytes([127]) + struct.pack("!Q", len(data)))
            conn.sendall(header + data)
        file.close()
        conn.close()
        self.server.close()


class DevToolsTest(unittest.TestCase):
    def test_reads_the_tab_of_the_ai_desktop_browser(self):
        value = {"title": "Ofertas", "url": "https://loja.example/ofertas",
                 "text": "RTX 4070\nR$ 4.399\n" + "x" * 70000,
                 "links": [["Ver oferta", "https://loja.example/oferta/1"]]}
        devtools = FakeDevTools(value)
        tabs = [{"type": "page", "url": "https://loja.example/ofertas",
                 "webSocketDebuggerUrl": f"ws://127.0.0.1:{devtools.port}/devtools/page/ABC"}]
        with tempfile.TemporaryDirectory() as profiles:
            (Path(profiles) / "brave").mkdir()
            (Path(profiles) / "brave" / "DevToolsActivePort").write_text("45678\n/devtools/browser/x\n")
            with patch.object(web, "_tabs", return_value=tabs) as list_tabs:
                result = web.read_browser_page(profiles, query="rtx 4070")
        list_tabs.assert_called_once_with(45678)
        self.assertEqual(devtools.received["method"], "Runtime.evaluate")
        self.assertIn("Page: Ofertas — https://loja.example/ofertas (from the browser on your desktop)", result)
        self.assertIn("R$ 4.399", result)
        self.assertIn("- Ver oferta — https://loja.example/oferta/1", result)

    def test_no_browser_open_is_explained(self):
        with tempfile.TemporaryDirectory() as profiles:
            with self.assertRaisesRegex(web.PageError, "no browser page is open"):
                web.read_browser_page(profiles)

    def test_only_local_devtools_addresses_are_used(self):
        with self.assertRaises(web.PageError):
            web._WebSocket("ws://example.com:9222/devtools/page/x")

    def test_chromium_browsers_get_a_local_devtools_port(self):
        from notchly import vdesk
        with tempfile.TemporaryDirectory() as folder, patch.object(vdesk, "PROFILE_DIR", Path(folder)):
            brave = vdesk.isolated_args(["/usr/bin/brave-browser"], "brave")
            code = vdesk.isolated_args(["/usr/bin/code"], "code")
            firefox = vdesk.isolated_args(["firefox"], "firefox")
        self.assertIn("--remote-debugging-port=0", brave)
        self.assertIn("--remote-debugging-address=127.0.0.1", brave)
        self.assertNotIn("--remote-debugging-port=0", code)
        self.assertNotIn("--remote-debugging-port=0", firefox)


if __name__ == "__main__":
    unittest.main()
