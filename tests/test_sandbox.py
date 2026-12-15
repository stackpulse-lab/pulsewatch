"""End-to-end tests for zero-signup 10-second live heartbeat sandbox."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from pulsewatch.ui import SEO_ROUTES, render_index, render_page
from pulsewatch.web import create_server


class SandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now_ts = 1_800_000_000
        self.server, self.app = create_server(host="127.0.0.1", port=0, db_path=":memory:", base_url="https://hook.kogasa.xyz")
        self.app.engine.clock = lambda: self.now_ts
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.app.close()

    def _req(self, method: str, path: str, body=None, ua: str = "curl/8.12.1"):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "User-Agent": ua},
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_sandbox_lifecycle_create_ping_poll_and_expire(self) -> None:
        st, d = self._req("POST", "/api/sandbox", {})
        self.assertEqual(st, 201)
        self.assertTrue(d["ok"])
        tok = d["token"]
        self.assertTrue(tok.startswith("try_"))
        self.assertEqual(d["status"], "waiting")
        self.assertIn(f"/ping/{tok}", d["curl_cmd"])

        # Poll before ping -> waiting
        st, d2 = self._req("GET", f"/api/sandbox/{tok}")
        self.assertEqual(st, 200)
        self.assertEqual(d2["status"], "waiting")
        self.assertEqual(d2["ping_count"], 0)

        # Ping sandbox -> 200 up
        st, pr = self._req("GET", f"/ping/{tok}", ua="curl/8.12.1")
        self.assertEqual(st, 200)
        self.assertTrue(pr["ok"])
        self.assertTrue(pr["sandbox"])
        self.assertEqual(pr["ping_count"], 1)

        # Poll after ping -> up
        st, d3 = self._req("GET", f"/api/sandbox/{tok}")
        self.assertEqual(st, 200)
        self.assertEqual(d3["status"], "up")
        self.assertEqual(d3["ping_count"], 1)
        self.assertEqual(d3["last_ua"], "curl/8.12.1")

        # Advance clock past 24h TTL -> 404 expired
        self.now_ts += 24 * 3600 + 10
        st, _ = self._req("GET", f"/api/sandbox/{tok}")
        self.assertEqual(st, 404)
        st, _ = self._req("GET", f"/ping/{tok}")
        self.assertEqual(st, 404)

    def test_unknown_sandbox_returns_404(self) -> None:
        st, _ = self._req("GET", "/api/sandbox/try_doesnotexist123")
        self.assertEqual(st, 404)
        st, _ = self._req("GET", "/ping/try_doesnotexist123")
        self.assertEqual(st, 404)

    def test_sandbox_inline_js_passes_node_check(self) -> None:
        for route in SEO_ROUTES:
            html_out = render_page("https://hook.kogasa.xyz", "0.2.2", route)
            self.assertIn('id="sandboxBox"', html_out)
            m = re.search(r"<script>([\s\S]*?)</script>", html_out)
            self.assertIsNotNone(m)
            with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
                tf.write(m.group(1))
                js_path = tf.name
            res = subprocess.run(["node", "--check", js_path], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{route}: {res.stderr}")


    def test_social_card_metadata_is_single_and_large_image(self) -> None:
        for route in SEO_ROUTES:
            html_out = render_page("https://hook.kogasa.xyz", "0.2.2", route)
            cards = re.findall(r'<meta name="twitter:card" content="([^"]+)">', html_out)
            self.assertEqual(cards, ["summary_large_image"], route)
            self.assertIn('<meta property="og:image" content="https://hook.kogasa.xyz/og.png">', html_out)
            self.assertIn('<meta property="og:image:width" content="1200">', html_out)
            self.assertIn('<meta property="og:image:height" content="630">', html_out)
            self.assertIn('<meta name="twitter:image" content="https://hook.kogasa.xyz/og.png">', html_out)
            self.assertIn('<meta name="twitter:image:alt"', html_out)

    def test_sandbox_rerenders_on_language_switch_and_stops_polling_when_up(self) -> None:
        page = render_index("https://hook.kogasa.xyz", "0.2.2")
        self.assertIn("if(sbState)renderSandbox();", page)
        self.assertIn('if(data.status==="up"){clearInterval(sbTimer);sbTimer=null;}', page)
        self.assertIn("else if(status===404){clearInterval(sbTimer);sbTimer=null;}", page)
        # var (not let) so the boot-time setLang() can reference sbState safely.
        self.assertIn("var sbState=null,sbTimer=null,sbPolls=0;", page)

    def test_brand_assets_and_security_txt(self) -> None:
        for path, ctype in (
            ("/favicon.svg", "image/svg+xml"),
            ("/favicon.ico", "image/svg+xml"),
            ("/og.png", "image/png"),
            ("/.well-known/security.txt", "text/plain"),
        ):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
                self.assertEqual(r.status, 200, path)
                self.assertIn(ctype, r.headers.get("Content-Type", ""), path)
                self.assertGreater(len(r.read()), 50, path)
        html_out = render_page("https://hook.kogasa.xyz", "0.2.2", "/")
        self.assertIn("/favicon.svg", html_out)
        self.assertIn("https://hook.kogasa.xyz/og.png", html_out)

if __name__ == "__main__":
    unittest.main()
