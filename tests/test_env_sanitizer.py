"""Tests for the zero-upload browser-local /env-sanitizer SEO landing page."""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest

from pulsewatch.ui import SEO_ROUTES, render_index, render_page
from pulsewatch.web import create_server

BASE = "https://hook.kogasa.xyz"

RAW_DEMO_SECRETS = (
    "LTAIEXAMPLEONLY123456",
    "ExampleOnlySecretValue1234567890",
    "AKIDEXAMPLEONLY1234567890",
    "ExampleOnlyTencentSecret123456",
    "sk-exampleonly1234567890abcdef1234",
    "sk-proj-exampleonly1234567890abcdef",
    "ghp_EXAMPLEONLY1234567890abcdef123456",
    "example-only-0000",
    "exampleonly123456",
    "exampleonlypass",
)

NODE_HARNESS = r"""
const elements = new Map();
const made = [];
function el(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      id,
      style: { display: "" },
      dataset: {},
      className: "",
      classList: { add() {}, remove() {}, contains() { return false; } },
      innerHTML: "",
      textContent: "",
      value: "",
      disabled: false,
      onclick: null,
      onchange: null,
      focus() {},
      click() { if (typeof this.onclick === "function") this.onclick(); },
      previousElementSibling: { textContent: "" },
    });
    made.push(id);
  }
  return elements.get(id);
}
globalThis.document = {
  documentElement: { lang: "zh-CN" },
  getElementById: (id) => el(id),
  querySelectorAll: () => [],
  querySelector: (sel) => ({ click() {} }),
};
globalThis.navigator = { language: "zh-CN" };
globalThis.location = { search: "?lang=zh" };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
globalThis.fetch = () => { throw new Error("env-sanitizer must never call fetch"); };
globalThis.XMLHttpRequest = function () { throw new Error("env-sanitizer must never create XHR"); };
globalThis.navigator.sendBeacon = () => { throw new Error("env-sanitizer must never call sendBeacon"); };

__INLINE_SCRIPT__

function assert(cond, msg) { if (!cond) { throw new Error(msg); } }

// 1) Built-in preset covers 8+ secret classes and echoes no raw secret.
const res = envPreset();
assert(res && Array.isArray(res.findings), "envPreset should return findings");
assert(res.findings.length >= 11, "expected >=11 findings, got " + res.findings.length);
const output = el("envOutput").value;
const example = el("envExample").value;
const findingsHtml = el("envFindings").innerHTML;
const rawSecrets = __RAW_SECRETS__;
for (const raw of rawSecrets) {
  assert(!output.includes(raw), "redacted output leaked " + raw);
  assert(!example.includes(raw), ".env.example leaked " + raw);
  assert(!findingsHtml.includes(raw), "findings HTML leaked " + raw);
}
for (const label of ["阿里云 AccessKey ID", "阿里云 AccessKey Secret", "腾讯云 SecretId", "腾讯云 SecretKey", "DeepSeek API Key", "OpenAI API Key", "GitHub Token", "飞书 / Lark Webhook", "钉钉 Webhook", "企业微信 Webhook", "数据库 / URL 内嵌密码"]) {
  assert(res.findings.some(f => f.label === label), "missing finding label: " + label);
}
for (const marker of ["<your_aliyun_access_key_id>", "<your_deepseek_api_key>", "<your_openai_api_key>", "<your_github_token>", "<your-feishu-token>", "access_token=<your-access-token>", "key=<your-wecom-key>", "<your_password>"]) {
  assert(example.includes(marker), ".env.example missing placeholder " + marker);
}
assert(output.includes("NODE_ENV=production"), "non-secret config should be preserved");
assert(output.includes("# Production .env"), "comments should be preserved");
assert(el("envResult").style.display === "block", "result box should be visible");
assert(el("envCta").style.display === "block", "conversion CTA should be visible");
assert(el("envStats").textContent.includes("未向任何服务器发送数据"), "stats should mention zero upload");

// 2) Arbitrary quoted/generic secrets, bearer header and placeholders.
const custom = sanitizeEnvText([
  'DB_PASSWORD="supersecret123"',
  "API_KEY=your_api_key_here",
  "CLIENT_SECRET=abcdef123456",
  "AUTH_HEADER=Bearer abcdefghijklmnop1234",
  "MYSQL_URL=mysql://root:" + "hunter2pass" + "@db.local:3306/app",
  "DEBUG=true",
].join("\n"));
const customOut = custom.output;
for (const leaked of ["supersecret123", "abcdef123456", "abcdefghijklmnop1234", "hunter2pass"]) {
  assert(!customOut.includes(leaked), "custom output leaked " + leaked);
  assert(!custom.example.includes(leaked), "custom example leaked " + leaked);
}
assert(!custom.findings.some(f => f.key === "API_KEY"), "placeholder API_KEY should not be flagged");
assert(customOut.includes("API_KEY=your_api_key_here"), "placeholder should be preserved");
assert(customOut.includes("DEBUG=true"), "non-secret line preserved");
const ids = custom.findings.map(f => f.id);
assert(ids.includes("generic-secret") && ids.includes("bearer-token") && ids.includes("db-url-password"), "missing custom rule ids: " + ids);

// 3) Empty input is handled without throwing and hides the result box.
el("envInput").value = "   ";
assert(envRun() === null, "empty input returns null");
assert(el("envResult").style.display === "none", "empty input hides result");
assert(el("envMsg").innerHTML.includes("err-box"), "empty input shows error hint");
console.log("PASS");
"""


class EnvSanitizerPageTests(unittest.TestCase):
    def test_seo_route_metadata_and_structured_data(self):
        self.assertIn("/env-sanitizer", SEO_ROUTES)
        page = render_page(BASE, "0.2.2", "/env-sanitizer")
        self.assertIn('<link rel="canonical" href="https://hook.kogasa.xyz/env-sanitizer">', page)
        title = re.search(r"<title>(.*?)</title>", page, re.S).group(1)
        for kw in (".env", "密钥脱敏", ".env.example", "零上传", "PulseWatch"):
            self.assertIn(kw, title, f"title missing {kw}: {title}")
        self.assertIn(".env Sanitizer", title)
        desc = re.search(r'<meta name="description" content="([^"]+)"', page).group(1)
        for kw in ("纯前端本地计算", "零上传", "阿里云", "腾讯云", "DeepSeek", "OpenAI", "GitHub", "飞书", "钉钉", "企业微信", "leakpulse"):
            self.assertIn(kw, desc, f"meta description missing {kw}")
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
        self.assertEqual(len(blocks), 1)
        ld = json.loads(blocks[0])
        self.assertEqual(ld["@type"], "SoftwareApplication")
        self.assertEqual(ld["url"], BASE + "/env-sanitizer")
        self.assertNotIn("FAQPage", blocks[0])
        self.assertIn("Redact .env secrets locally", page)
        self.assertIn("All matching and redaction run in your browser memory", page)

    def test_page_markers_zero_upload_copy_and_conversion(self):
        page = render_page(BASE, "0.2.2", "/env-sanitizer")
        for marker in (
            'id="tab-envsanitizer"',
            'id="envInput"',
            'id="envRunBtn"',
            'id="envPresetBtn"',
            'id="envClearBtn"',
            'id="envOutput"',
            'id="envExample"',
            'id="envFindings"',
            'id="envStats"',
            'id="envCta"',
            'id="envCopyBtn"',
            'id="envCopyExampleBtn"',
            'id="envCopyPipBtn"',
            'id="envMonBtn"',
            "纯前端本地计算、断网可用、零数据上传",
            "100% 浏览器本地计算",
            "零上传 · 不写日志 · 不落库",
            "覆盖阿里云 / 腾讯云 / DeepSeek / OpenAI / GitHub / 飞书 / 钉钉 / 企微 Webhook",
            "一键填入示例（8 类密钥）",
            "pip install leakpulse",
            "https://pypi.org/project/leakpulse/",
            "https://github.com/stackpulse-lab/leakpulse",
            "早鸟 ¥9.9 首年",
            "限前 20 名",
            "爱发电自动发码",
            'href="https://afdian.com/a/stackpulse-lab"',
        ):
            self.assertIn(marker, page, f"missing marker: {marker}")
        home = render_index(BASE, "0.2.2")
        self.assertIn('id="navEnvSanitizer" href="/env-sanitizer"', home)
        self.assertIn('data-tab="envsanitizer"', home)
        self.assertIn('href="/env-sanitizer"', home)

    def test_sanitizer_block_has_no_network_or_backend_calls(self):
        page = render_page(BASE, "0.2.2", "/env-sanitizer")
        block = page[page.index("// ---- ENV_SANITIZER_START ----"):page.index("// ---- ENV_SANITIZER_END ----")]
        for banned in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "/api/", "POST ", "navigator.send"):
            self.assertNotIn(banned, block, f"sanitizer block must stay offline, found: {banned}")
        # The textarea values are never referenced by any fetch()/api() call.
        script = page[page.rindex("<script>") + len("<script>"):page.rindex("</script>")]
        for line in script.splitlines():
            if "fetch(" in line or "api(" in line:
                for field in ("envInput", "envOutput", "envExample"):
                    self.assertNotIn(field, line, f"sanitizer field {field} must not be sent: {line}")
        self.assertIn("function sanitizeEnvText(text)", block)

    def test_http_route_and_sitemap(self):
        server, app = create_server(host="127.0.0.1", port=0, db_path=":memory:", base_url="http://127.0.0.1")
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/env-sanitizer")
            resp = conn.getresponse()
            body = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIn(b'id="envPresetBtn"', body)
            self.assertIn("零数据上传".encode("utf-8"), body)
            conn.request("GET", "/sitemap.xml")
            resp = conn.getresponse()
            sitemap = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIn(b"<loc>http://127.0.0.1/env-sanitizer</loc>", sitemap)
            self.assertEqual(sitemap.count(b"<loc>"), len(SEO_ROUTES))
            self.assertGreaterEqual(sitemap.count(b"<loc>"), 6)
            conn.request("GET", "/")
            resp = conn.getresponse()
            home = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIn(b'id="navEnvSanitizer" href="/env-sanitizer"', home)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            app.close()

    @unittest.skipUnless(shutil.which("node"), "node is required to check inline script syntax")
    def test_inline_script_passes_node_syntax_check(self):
        page = render_page(BASE, "0.2.2", "/env-sanitizer")
        script = page[page.rindex("<script>") + len("<script>"):page.rindex("</script>")]
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
            fh.write(script)
            path = fh.name
        try:
            proc = subprocess.run([shutil.which("node"), "--check", path], capture_output=True, text=True, timeout=60)
        finally:
            os.unlink(path)
        self.assertEqual(proc.returncode, 0, f"node --check failed:\n{proc.stderr}")

    @unittest.skipUnless(shutil.which("node"), "node is required to run the page script")
    def test_sanitizer_behavior_in_node(self):
        page = render_page(BASE, "0.2.2", "/env-sanitizer")
        script = page[page.rindex("<script>") + len("<script>"):page.rindex("</script>")]
        harness = NODE_HARNESS.replace("__INLINE_SCRIPT__", script).replace(
            "__RAW_SECRETS__", json.dumps(list(RAW_DEMO_SECRETS))
        )
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
            fh.write(harness)
            path = fh.name
        try:
            proc = subprocess.run([shutil.which("node"), path], capture_output=True, text=True, timeout=60)
        finally:
            os.unlink(path)
        self.assertEqual(proc.returncode, 0, f"node harness failed:\n{proc.stderr}\n{proc.stdout}")
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
