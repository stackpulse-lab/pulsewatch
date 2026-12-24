"""End-to-end tests for zero-signup 10-second live heartbeat sandbox."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from pulsewatch.ui import SEO_ROUTES, render_index, render_page
from pulsewatch.web import create_server

SANDBOX_NODE_HARNESS = r"""
const elements = new Map();
function el(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      id,
      style: { display: "" },
      dataset: {},
      classList: { add() {}, remove() {}, contains() { return false; } },
      innerHTML: "",
      textContent: "",
      value: "",
      disabled: false,
      onclick: null,
      onchange: null,
      focus() { globalThis.__focused = id; },
      click() { if (typeof this.onclick === "function") this.onclick(); },
      previousElementSibling: { textContent: "" },
    });
  }
  return elements.get(id);
}
globalThis.__tabClicked = null;
globalThis.document = {
  documentElement: { lang: "zh-CN" },
  getElementById: (id) => el(id),
  querySelectorAll: () => [],
  querySelector: (sel) => ({ click() { globalThis.__tabClicked = sel; }, innerHTML: "" }),
};
Object.defineProperty(globalThis, "navigator", { value: { language: "zh-CN" }, configurable: true });
globalThis.location = { search: "" };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
globalThis.setInterval = () => 1;
globalThis.clearInterval = () => {};

__INLINE_SCRIPT__

let pinged = false;
globalThis.__posts = 0;
globalThis.fetch = async (url, opts) => {
  const method = ((opts && opts.method) || "GET").toUpperCase();
  if (url === "/api/sandbox" && method === "POST") {
    return { status: 201, ok: true, json: async () => ({
      ok: true, token: "try_demo12345678", status: "waiting",
      ping_url: "https://hook.kogasa.xyz/ping/try_demo12345678",
      curl_cmd: "curl -fsS -m 10 https://hook.kogasa.xyz/ping/try_demo12345678",
      ping_count: 0, last_ping_ts: null,
    }) };
  }
  if (url.startsWith("/ping/") && method === "POST") {
    globalThis.__posts += 1;
    pinged = true;
    return { status: 200, ok: true, json: async () => ({ ok: true, status: "up", sandbox: true, ping_count: 1, last_ping_ts: 1800000000 }) };
  }
  if (url.startsWith("/api/sandbox/")) {
    return { status: 200, ok: true, json: async () => ({
      ok: true, token: "try_demo12345678", status: pinged ? "up" : "waiting",
      ping_url: "https://hook.kogasa.xyz/ping/try_demo12345678",
      curl_cmd: "curl -fsS -m 10 https://hook.kogasa.xyz/ping/try_demo12345678",
      ping_count: pinged ? 1 : 0, last_ping_ts: pinged ? 1800000000 : null,
    }) };
  }
  return { status: 404, ok: false, json: async () => ({ ok: false, error: "not found" }) };
};
function assert(cond, msg) { if (!cond) { throw new Error(msg); } }

(async () => {
  await el("sbCreateBtn").onclick();
  assert(sbState && sbState.status === "waiting", "sandbox should be waiting after create");
  assert(el("sbActive").style.display === "block", "active box hidden");
  assert(el("sbSimBtn").textContent.includes("浏览器一键模拟发送首条心跳"), "simulate button label missing: " + el("sbSimBtn").textContent);
  await el("sbSimBtn").onclick();
  assert(globalThis.__posts === 1, "simulate must POST /ping once");
  assert(sbState.status === "up", "sandbox must turn up after one click");
  assert(el("sbBadge").textContent.includes("在线"), "badge should turn green/online: " + el("sbBadge").textContent);
  assert(el("sbStatusTxt").textContent.includes("第 1 次"), "receipt text missing: " + el("sbStatusTxt").textContent);
  assert(el("sbUpBox").style.display === "block", "up CTA box should be visible");
  assert(el("sbSimBtn").textContent.includes("已收到心跳"), "simulate button should reflect receipt");
  el("sbSaveBtn").onclick();
  assert(globalThis.__tabClicked === '.tab[data-tab="console"]', "save CTA must open console tab");
  assert(globalThis.__focused === "regEmail", "signup email should be focused, got " + globalThis.__focused);
  console.log("PASS");
})().catch((err) => { console.error(err.message); process.exit(1); });
"""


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


    def test_sandbox_one_click_simulate_cta_markup(self) -> None:
        page = render_page("https://hook.kogasa.xyz", "0.2.2", "/")
        self.assertIn('id="sbSimBtn" type="button" style="font-weight:700;', page)
        self.assertIn("⚡ 浏览器一键模拟发送首条心跳（无需终端）", page)
        self.assertIn('data-i18n="sb_sim"', page)
        self.assertIn('id="sbUpBox"', page)
        self.assertIn('id="sbSaveBtn"', page)
        self.assertIn("免费注册保存 3 个监控位", page)
        self.assertIn('id="sbProLink" href="https://afdian.com/a/stackpulse-lab"', page)
        self.assertIn("早鸟 ¥9.9 首年", page)
        self.assertIn("sb_up_h:", page)
        self.assertIn("Send first heartbeat in one click (no terminal)", page)

    @unittest.skipUnless(shutil.which("node"), "node is required to run the page script")
    def test_sandbox_one_click_simulate_flow_in_node(self) -> None:
        page = render_page("https://hook.kogasa.xyz", "0.2.2", "/")
        start = page.rindex("<script>") + len("<script>")
        end = page.rindex("</script>")
        script = page[start:end]
        harness = SANDBOX_NODE_HARNESS.replace("__INLINE_SCRIPT__", script)
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as fh:
            fh.write(harness)
            path = fh.name
        try:
            proc = subprocess.run([shutil.which("node"), path], capture_output=True, text=True, timeout=60)
        finally:
            os.unlink(path)
        self.assertEqual(proc.returncode, 0, f"node harness failed:\n{proc.stderr}\n{proc.stdout}")
        self.assertIn("PASS", proc.stdout)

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
