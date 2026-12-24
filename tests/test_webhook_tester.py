"""Tests for the stateless /api/webhook-test debugger and /webhook-tester page."""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pulsewatch import notifiers as n  # noqa: E402
from pulsewatch.ui import render_index, render_page  # noqa: E402
from pulsewatch.web import create_server  # noqa: E402

BASE = "https://hook.kogasa.xyz"

NODE_HARNESS = r"""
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
  querySelector: (sel) => ({ click() { globalThis.__tabClicked = sel; } }),
};
globalThis.navigator = { language: "en-US" };
globalThis.location = { search: "?lang=en" };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };

__INLINE_SCRIPT__

let mode = "dry";
const GUIDES = {
  feishu: [{ code: "19021", hint: "sign mismatch" }],
  dingtalk: [{ code: "310000", hint: "sign/keyword mismatch" }],
  wecom: [{ code: "40008", hint: "invalid message body" }],
};
function breakdown(kind) {
  if (kind === "wecom") {
    return { algorithm: "none", key: "URL query ?key=...", message: "", timestamp_unit: "none", signed: false };
  }
  if (kind === "dingtalk") {
    return { algorithm: "HMAC-SHA256", key: "signing_key", message: "timestamp(毫秒) + \\n + signing_key", timestamp_unit: "milliseconds", signed: true };
  }
  return { algorithm: "HMAC-SHA256", key: "timestamp(秒) + \\n + signing_key", message: '"" (empty string)', timestamp_unit: "seconds", signed: true };
}
globalThis.__fetchBodies = [];
globalThis.fetch = async (url, opts) => {
  const body = JSON.parse((opts && opts.body) || "{}");
  if (url !== "/api/webhook-test") {
    return { status: 404, json: async () => ({ ok: false, error: "not found" }) };
  }
  globalThis.__fetchBodies.push(body);
  if (mode === "dry" || mode === "send_ok") {
    const rehearsal = body.mode === "dry_run" && !body.url;
    return {
      status: 200,
      json: async () => ({
        ok: true,
        success: true,
        mode: body.mode,
        rehearsal: rehearsal,
        channel: body.kind,
        masked_url: "https://open.feishu.cn/***",
        http_status: body.mode === "send" ? 200 : null,
        platform_code_key: body.mode === "send" ? "errcode" : null,
        platform_code: body.mode === "send" ? 0 : null,
        platform_message: "",
        request: {
          method: "POST",
          url_masked: "https://open.feishu.cn/***",
          headers: { "Content-Type": "application/json; charset=utf-8" },
          body_json: JSON.stringify({ msg_type: "text", content: { text: body.text } }),
          signed_query: "timestamp=1700000000&sign=abc%2Bdef",
        },
        sign_breakdown: breakdown(body.kind),
        error_guide: GUIDES[body.kind] || [],
        troubleshooting: ["dry-run tip"],
      }),
    };
  }
  return {
    status: 200,
    json: async () => ({
      ok: true,
      success: false,
      mode: "send",
      channel: body.kind,
      masked_url: "https://open.feishu.cn/***",
      http_status: 200,
      platform_code_key: "errcode",
      platform_code: 19021,
      platform_message: "sign match fail",
      error: "errcode_19021: sign match fail",
      request: { method: "POST", url_masked: "https://open.feishu.cn/***", body_json: "{}", signed_query: "" },
      troubleshooting: ["check signing secret"],
    }),
  };
};

function assert(cond, msg) { if (!cond) { throw new Error(msg); } }

(async () => {
  assert(lang === "en", "expected English boot");
  for (const [kind, code, host] of [
    ["feishu", "19021", "open.feishu.cn"],
    ["dingtalk", "310000", "oapi.dingtalk.com"],
    ["wecom", "40008", "qyapi.weixin.qq.com"],
  ]) {
    await whPreset(kind);
    const sent = globalThis.__fetchBodies[globalThis.__fetchBodies.length - 1];
    assert(sent.kind === kind, "preset kind mismatch: " + kind);
    assert(sent.mode === "dry_run", "preset must run dry_run");
    assert(sent.url.includes(host), "preset url host mismatch: " + sent.url);
    assert(el("whResult").textContent.includes("DRY RUN OK"), "preset dry-run result missing");
    assert(el("whResult").textContent.includes("Signature breakdown"), "signature breakdown missing");
    assert(el("whResult").textContent.includes("Error code reference"), "error guide heading missing");
    assert(el("whResult").textContent.includes(code), "error guide code missing: " + code);
    assert(el("whCta").style.display === "block", "CTA must show after preset dry-run");
  }
  // Zero-config rehearsal: empty URL + empty secret still hits the API and
  // renders a local dry-run with CTA (no 400 dead-end).
  el("whKind").value = "feishu";
  el("whUrl").value = "";
  el("whSecret").value = "";
  el("whText").value = "";
  const beforeRehearsal = globalThis.__fetchBodies.length;
  await whRehearse();
  assert(globalThis.__fetchBodies.length === beforeRehearsal + 1, "rehearsal must call /api/webhook-test");
  const rehearseBody = globalThis.__fetchBodies[globalThis.__fetchBodies.length - 1];
  assert(rehearseBody.mode === "dry_run" && rehearseBody.url === "", "rehearsal must send dry_run with empty url");
  assert(el("whResult").textContent.includes("DRY RUN OK"), "rehearsal must render DRY RUN OK");
  assert(el("whResult").textContent.includes("rehearsal"), "rehearsal note missing: " + el("whResult").textContent);
  assert(el("whCta").style.display === "block", "CTA must show after rehearsal");

  // Live send without a URL is blocked in the browser with a friendly guide
  // instead of a raw HTTP 400.
  const beforeBlocked = globalThis.__fetchBodies.length;
  await runWhTest("send");
  assert(globalThis.__fetchBodies.length === beforeBlocked, "empty send must not hit the API");
  assert(el("whResult").textContent.includes("Cannot submit"), "friendly empty-send message missing: " + el("whResult").textContent);
  assert(el("whResult").textContent.includes("Zero-config Dry-Run"), "empty-send guide missing");
  assert(el("whCta").style.display === "none", "CTA must stay hidden on blocked send");

  // Non-official host is blocked in the browser too (SSRF guard remains).
  el("whUrl").value = "https://evil.example.com/hook";
  const beforeEvil = globalThis.__fetchBodies.length;
  await runWhTest("dry_run");
  assert(globalThis.__fetchBodies.length === beforeEvil, "non-official host must not hit the API");
  assert(el("whResult").textContent.includes("allowlist"), "host allowlist hint missing");
  assert(el("whCta").style.display === "none", "CTA must stay hidden after blocked host");

  el("whKind").value = "feishu";
  el("whUrl").value = "https://open.feishu.cn/open-apis/bot/v2/hook/TOKEN123";
  el("whSecret").value = "SECdemo";
  el("whText").value = "hello from test";

  await runWhTest("dry_run");
  assert(el("whCta").style.display === "block", "CTA must show after dry-run success");
  assert(el("whResult").textContent.includes("DRY RUN OK"), "dry-run preview missing");
  assert(el("whResult").textContent.includes("Signed query: timestamp="), "signed query missing");

  mode = "send_fail";
  await runWhTest("send");
  assert(el("whCta").style.display === "none", "CTA must hide after failed send");
  assert(el("whResult").textContent.includes("SEND FAILED"), "failed send not rendered");
  assert(el("whResult").textContent.includes("19021"), "platform code missing");

  mode = "send_ok";
  await runWhTest("send");
  assert(el("whCta").style.display === "block", "CTA must show after successful send");
  assert(el("whResult").textContent.includes("SEND OK"), "successful send not rendered");
  const curl = whCurl();
  assert(curl.includes("https://open.feishu.cn/open-apis/bot/v2/hook/TOKEN123?timestamp="),
    "curl copy must use user URL + signed query: " + curl);

  el("whConnectBtn").onclick();
  assert(globalThis.__tabClicked === '.tab[data-tab="console"]', "CTA must open console tab");
  assert(el("chanKind").value === "feishu", "channel kind not prefilled");
  assert(el("chanUrl").value === "https://open.feishu.cn/open-apis/bot/v2/hook/TOKEN123", "channel URL not prefilled");
  assert(el("chanSecret").value === "SECdemo", "channel secret not prefilled");

  // Logged-out visitor: prefilled values survive and the console explains the next step.
  el("dashWrap").style.display = "none";
  el("authMsg").innerHTML = "";
  el("chanKind").value = "";
  el("chanUrl").value = "";
  el("chanSecret").value = "";
  globalThis.__focused = null;
  el("whConnectBtn").onclick();
  assert(globalThis.__tabClicked === '.tab[data-tab="console"]', "logged-out CTA must open console tab");
  assert(el("chanUrl").value === "https://open.feishu.cn/open-apis/bot/v2/hook/TOKEN123", "logged-out channel URL not prefilled");
  assert(el("chanSecret").value === "SECdemo", "logged-out channel secret not prefilled");
  assert(el("authMsg").innerHTML.includes("prefilled"), "logged-out hint missing: " + el("authMsg").innerHTML);
  assert(globalThis.__focused === "regEmail", "signup email should be focused, got " + globalThis.__focused);

  console.log("PASS");
})().catch((err) => { console.error(err.message); process.exit(1); });
"""


class WebhookSignatureTests(unittest.TestCase):
    def test_feishu_hmac_sha256_algorithm(self):
        timestamp = "1700000000"
        signing_key = "SECfeishu-demo"
        expected = base64.b64encode(
            hmac.new(f"{timestamp}\n{signing_key}".encode("utf-8"), b"", hashlib.sha256).digest()
        ).decode()
        self.assertEqual(n.feishu_sign(timestamp, signing_key), expected)
        # The key/message roles differ from DingTalk.
        self.assertNotEqual(n.feishu_sign(timestamp, signing_key), n.dingtalk_sign(timestamp, signing_key))

        opener_calls = []

        def opener(url, data, timeout):
            opener_calls.append((url, data, timeout))
            return 200, '{"errcode":0}'

        notifier = n.FeishuNotifier(
            "https://open.feishu.cn/open-apis/bot/v2/hook/tok",
            secret=signing_key,
            opener=opener,
            clock=lambda: 1700000000.9,
        )
        self.assertTrue(notifier.send("hi").ok)
        endpoint = opener_calls[0][0]
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(endpoint).query)
        self.assertEqual(query["timestamp"][0], "1700000000")
        self.assertEqual(query["sign"][0], expected)
        self.assertEqual(opener_calls[0][2], 5.0)

    def test_dingtalk_hmac_sha256_algorithm(self):
        timestamp = "1700000000500"
        demo_key = "SECdingtalk-demo"
        expected = base64.b64encode(
            hmac.new(demo_key.encode("utf-8"), f"{timestamp}\n{demo_key}".encode("utf-8"), hashlib.sha256).digest()
        ).decode()
        self.assertEqual(n.dingtalk_sign(timestamp, demo_key), expected)
        opener_calls = []

        def opener(url, data, timeout):
            opener_calls.append((url, data, timeout))
            return 200, '{"errcode":0}'

        notifier = n.DingTalkNotifier(
            "https://oapi.dingtalk.com/robot/send?access_token=tok",
            secret=demo_key,
            opener=opener,
            clock=lambda: 1700000000.5,
        )
        self.assertTrue(notifier.send("hi").ok)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(opener_calls[0][0]).query)
        self.assertEqual(query["timestamp"][0], timestamp)
        self.assertEqual(query["sign"][0], expected)


class WebhookTesterApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "pw-test.db")
        self.server, self.app = create_server(
            host="127.0.0.1", port=0, db_path=self.db_path, base_url="http://127.0.0.1"
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.app.close()
        self.tmpdir.cleanup()

    def req(self, method: str, path: str, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        hdrs = dict(headers or {})
        raw = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=raw, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, data

    def _table_counts(self):
        names = [
            row[0]
            for row in self.app.store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        return {name: self.app.store.conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in names}

    def test_dry_run_feishu_preview_is_masked_and_never_persisted(self):
        calls = []

        def opener(url, data, timeout):
            calls.append((url, data, timeout))
            raise AssertionError("dry-run must not make network requests")

        self.app.webhook_test_opener = opener
        before = self._table_counts()
        files_before = sorted(os.listdir(self.tmpdir.name))
        logs = []

        class Capture(logging.Handler):
            def emit(self, record):
                logs.append(record.getMessage())

        handler = Capture()
        logging.getLogger("pulsewatch.web").addHandler(handler)
        try:
            code, _, raw = self.req(
                "POST",
                "/api/webhook-test",
                {
                    "kind": "feishu",
                    "mode": "dry_run",
                    "url": "https://open.feishu.cn/open-apis/bot/v2/hook/SUPERTOKEN",
                    "secret": "SECfeishu-demo",
                    "text": "hello webhook",
                },
            )
        finally:
            logging.getLogger("pulsewatch.web").removeHandler(handler)

        self.assertEqual(code, 200)
        self.assertEqual(calls, [])
        text = raw.decode("utf-8")
        data = json.loads(text)
        self.assertTrue(data["ok"])
        self.assertTrue(data["success"])
        self.assertEqual(data["mode"], "dry_run")
        self.assertEqual(data["channel"], "feishu")
        self.assertEqual(data["masked_url"], "https://open.feishu.cn/***")
        self.assertNotIn("SUPERTOKEN", text)
        self.assertNotIn("SECfeishu-demo", text)
        req = data["request"]
        self.assertEqual(req["method"], "POST")
        self.assertEqual(req["url_masked"], "https://open.feishu.cn/***")
        self.assertEqual(req["body"], {"msg_type": "text", "content": {"text": "hello webhook"}})
        query = urllib.parse.parse_qs(req["signed_query"])
        timestamp = query["timestamp"][0]
        expected_sign = base64.b64encode(
            hmac.new(f"{timestamp}\nSECfeishu-demo".encode("utf-8"), b"", hashlib.sha256).digest()
        ).decode()
        self.assertEqual(query["sign"][0], expected_sign)
        self.assertEqual(req["sign"], expected_sign)
        self.assertTrue(data["troubleshooting"])
        self.assertTrue(any("dry_run" in item for item in data["troubleshooting"]))
        self.assertEqual(data["sign_breakdown"]["algorithm"], "HMAC-SHA256")
        self.assertIn("timestamp(秒)", data["sign_breakdown"]["key"])
        self.assertEqual(data["sign_breakdown"]["timestamp_unit"], "seconds")
        self.assertTrue(data["sign_breakdown"]["signed"])
        self.assertEqual(data["error_guide"][0]["code"], "19021")
        self.assertTrue(any(item["code"] == "19024" for item in data["error_guide"]))
        self.assertNotIn("SECfeishu-demo", json.dumps(data["sign_breakdown"], ensure_ascii=False))

        # Nothing written to SQLite or the DB file; logs contain no user inputs.
        self.assertEqual(before, self._table_counts())
        with open(self.db_path, "rb") as fh:
            db_bytes = fh.read()
        self.assertNotIn(b"SUPERTOKEN", db_bytes)
        self.assertNotIn(b"SECfeishu-demo", db_bytes)
        self.assertNotIn(b"hello webhook", db_bytes)
        log_text = "\n".join(logs)
        self.assertNotIn("SUPERTOKEN", log_text)
        self.assertNotIn("SECfeishu-demo", log_text)
        self.assertNotIn("hello webhook", log_text)
        self.assertEqual(sorted(os.listdir(self.tmpdir.name)), files_before)

    def test_dry_run_dingtalk_and_wecom_previews(self):
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "dingtalk",
                "mode": "dry_run",
                "url": "https://oapi.dingtalk.com/robot/send?access_token=DINGTOKEN",
                "secret": "SECding-demo",
            },
            headers={"CF-Connecting-IP": "203.0.113.11"},
        )
        self.assertEqual(code, 200)
        text = raw.decode("utf-8")
        self.assertNotIn("DINGTOKEN", text)
        self.assertNotIn("SECding-demo", text)
        data = json.loads(text)
        req = data["request"]
        self.assertEqual(req["body"], {"msgtype": "text", "text": {"content": "PulseWatch webhook test message"}})
        query = urllib.parse.parse_qs(req["signed_query"])
        timestamp = query["timestamp"][0]
        expected = base64.b64encode(
            hmac.new(b"SECding-demo", f"{timestamp}\nSECding-demo".encode("utf-8"), hashlib.sha256).digest()
        ).decode()
        self.assertEqual(query["sign"][0], expected)
        self.assertGreater(int(timestamp), 1_000_000_000_000)
        self.assertEqual(data["sign_breakdown"]["algorithm"], "HMAC-SHA256")
        self.assertEqual(data["sign_breakdown"]["key"], "signing_key")
        self.assertEqual(data["sign_breakdown"]["timestamp_unit"], "milliseconds")
        self.assertEqual(data["error_guide"][0]["code"], "310000")

        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "wecom",
                "mode": "dry_run",
                "url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=WECOMKEY",
            },
            headers={"CF-Connecting-IP": "203.0.113.12"},
        )
        self.assertEqual(code, 200)
        text = raw.decode("utf-8")
        self.assertNotIn("WECOMKEY", text)
        data = json.loads(text)
        self.assertEqual(data["request"]["signed_query"], "")
        self.assertEqual(data["request"]["body"], {"msgtype": "text", "text": {"content": "PulseWatch webhook test message"}})
        self.assertEqual(data["sign_breakdown"]["algorithm"], "none")
        self.assertFalse(data["sign_breakdown"]["signed"])
        self.assertTrue(any(item["code"] == "40008" for item in data["error_guide"]))

    def test_dry_run_zero_config_rehearsal_without_url(self):
        calls = []

        def opener(url, data, timeout):
            calls.append((url, data, timeout))
            raise AssertionError("rehearsal dry-run must not make network requests")

        self.app.webhook_test_opener = opener
        before = self._table_counts()
        files_before = sorted(os.listdir(self.tmpdir.name))
        for idx, kind in enumerate(("feishu", "dingtalk", "wecom")):
            code, _, raw = self.req(
                "POST",
                "/api/webhook-test",
                {"kind": kind, "mode": "dry_run"},
                headers={"CF-Connecting-IP": f"203.0.113.{90 + idx}"},
            )
            self.assertEqual(code, 200, kind)
            text = raw.decode("utf-8")
            data = json.loads(text)
            self.assertTrue(data["ok"], kind)
            self.assertTrue(data["success"], kind)
            self.assertEqual(data["mode"], "dry_run", kind)
            self.assertTrue(data["rehearsal"], kind)
            self.assertEqual(data["channel"], kind)
            self.assertIn("rehearsal_note", data)
            # Never echoes the demo signing key or an unmasked URL token.
            self.assertNotIn("demo-signing-key", text)
            self.assertNotIn("demo-dry-run", text)
            self.assertTrue(data["masked_url"].endswith("/***"), data["masked_url"])
            req = data["request"]
            self.assertEqual(req["method"], "POST")
            self.assertEqual(req["body"]["msgtype"] if kind != "feishu" else req["body"]["msg_type"], "text")
            self.assertEqual(data["sign_breakdown"]["secret_source"], "demo" if kind != "wecom" else "none")
            if kind in ("feishu", "dingtalk"):
                self.assertEqual(data["sign_breakdown"]["algorithm"], "HMAC-SHA256")
                self.assertTrue(data["sign_breakdown"]["signed"])
                query = urllib.parse.parse_qs(req["signed_query"])
                self.assertIn("timestamp", query)
                self.assertIn("sign", query)
                self.assertEqual(query["sign"][0], req["sign"])
                if kind == "feishu":
                    self.assertEqual(data["sign_breakdown"]["timestamp_unit"], "seconds")
                    expected = base64.b64encode(
                        hmac.new(f"{query['timestamp'][0]}\ndemo-signing-key".encode("utf-8"), b"", hashlib.sha256).digest()
                    ).decode()
                else:
                    self.assertEqual(data["sign_breakdown"]["timestamp_unit"], "milliseconds")
                    expected = base64.b64encode(
                        hmac.new(b"demo-signing-key", f"{query['timestamp'][0]}\ndemo-signing-key".encode("utf-8"), hashlib.sha256).digest()
                    ).decode()
                self.assertEqual(query["sign"][0], expected)
            else:
                self.assertEqual(data["sign_breakdown"]["algorithm"], "none")
                self.assertEqual(data["sign_breakdown"]["key"], "URL query ?key=...")
            self.assertTrue(data["error_guide"])
            self.assertTrue(any("零配置" in item for item in data["troubleshooting"]))
        self.assertEqual(calls, [])
        self.assertEqual(before, self._table_counts())
        self.assertEqual(sorted(os.listdir(self.tmpdir.name)), files_before)

        # Live send still requires a real allowlisted official URL, with a
        # friendly Chinese error instead of a bare validation failure.
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {"kind": "feishu", "mode": "send"},
            headers={"CF-Connecting-IP": "203.0.113.95"},
        )
        self.assertEqual(code, 400)
        data = json.loads(raw)
        self.assertFalse(data["ok"])
        self.assertIn("真实发送需要填写官方 HTTPS Webhook URL", data["error"])
        self.assertIn("零配置 Dry-Run", data["error"])

    def test_ssrf_whitelist_rejects_non_official_and_plain_http(self):
        bad_cases = [
            ("feishu", "https://evil.example.com/hook"),
            ("feishu", "https://open.feishu.cn.evil.com/hook"),
            ("feishu", "http://open.feishu.cn/open-apis/bot/v2/hook/x"),
            ("feishu", "https://open.feishu.cn:8443/open-apis/bot/v2/hook/x"),
            ("wecom", "https://169.254.169.254/latest/meta-data"),
            ("wecom", "https://open.feishu.cn/open-apis/bot/v2/hook/x"),
            ("dingtalk", "https://oapi.dingtalk.com/"),
        ]
        for idx, (kind, url) in enumerate(bad_cases):
            code, _, raw = self.req(
                "POST",
                "/api/webhook-test",
                {"kind": kind, "mode": "dry_run", "url": url},
                headers={"CF-Connecting-IP": f"203.0.113.{20 + idx}"},
            )
            self.assertEqual(code, 400, (kind, url))
            self.assertFalse(json.loads(raw)["ok"], (kind, url))
        # Lark is explicitly allowed as an official Feishu host.
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "feishu",
                "mode": "dry_run",
                "url": "https://open.larksuite.com/open-apis/bot/v2/hook/larktoken",
                "secret": "SEClark",
            },
            headers={"CF-Connecting-IP": "203.0.113.31"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["masked_url"], "https://open.larksuite.com/***")

    def test_per_ip_rate_limit_six_per_minute(self):
        ip = "203.0.113.50"
        payload = {
            "kind": "wecom",
            "mode": "dry_run",
            "url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=demo",
        }
        headers = {"CF-Connecting-IP": ip}
        for i in range(6):
            code, _, _ = self.req("POST", "/api/webhook-test", payload, headers=headers)
            self.assertEqual(code, 200, i)
        code, _, raw = self.req("POST", "/api/webhook-test", payload, headers=headers)
        self.assertEqual(code, 429)
        self.assertFalse(json.loads(raw)["ok"])
        # Another IP still has its own quota.
        code, _, _ = self.req(
            "POST", "/api/webhook-test", payload, headers={"CF-Connecting-IP": "203.0.113.51"}
        )
        self.assertEqual(code, 200)

    def test_send_mode_returns_raw_platform_code_and_advice(self):
        captured = []

        def ok_opener(url, data, timeout):
            captured.append((url, data, timeout))
            return 200, '{"errcode":0,"errmsg":"ok"}'

        self.app.webhook_test_opener = ok_opener
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "feishu",
                "mode": "send",
                "url": "https://open.feishu.cn/open-apis/bot/v2/hook/SENDTOKEN",
                "secret": "SECsend-demo",
                "text": "live test",
            },
        )
        self.assertEqual(code, 200)
        text = raw.decode("utf-8")
        self.assertNotIn("SENDTOKEN", text)
        self.assertNotIn("SECsend-demo", text)
        data = json.loads(text)
        self.assertTrue(data["ok"])
        self.assertTrue(data["success"])
        self.assertEqual(data["platform_code_key"], "errcode")
        self.assertEqual(data["platform_code"], 0)
        self.assertEqual(data["platform_raw"]["errcode"], 0)
        self.assertEqual(data["http_status"], 200)
        self.assertEqual(captured[0][2], 5.0)
        self.assertIn("timestamp=", captured[0][0])
        self.assertIn("sign=", captured[0][0])
        self.assertEqual(json.loads(captured[0][1]), {"msg_type": "text", "content": {"text": "live test"}})
        self.assertTrue(data["troubleshooting"])

        def bad_opener(url, data, timeout):
            return 200, '{"errcode":19021,"errmsg":"sign match fail https://open.feishu.cn/hook/leak"}'

        self.app.webhook_test_opener = bad_opener
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "feishu",
                "mode": "send",
                "url": "https://open.feishu.cn/open-apis/bot/v2/hook/SENDTOKEN2",
                "secret": "SECsend-demo",
            },
            headers={"CF-Connecting-IP": "203.0.113.61"},
        )
        self.assertEqual(code, 200)
        text = raw.decode("utf-8")
        self.assertNotIn("SENDTOKEN2", text)
        self.assertNotIn("https://open.feishu.cn/hook/leak", text)
        data = json.loads(text)
        self.assertFalse(data["success"])
        self.assertEqual(data["platform_code"], 19021)
        self.assertIn("errcode_19021", data["error"])
        self.assertTrue(any("19021" in tip for tip in data["troubleshooting"]))

        def boom(url, data, timeout):
            raise RuntimeError("https://open.feishu.cn/open-apis/bot/v2/hook/NETTOKEN failed")

        self.app.webhook_test_opener = boom
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "feishu",
                "mode": "send",
                "url": "https://open.feishu.cn/open-apis/bot/v2/hook/NETTOKEN",
            },
            headers={"CF-Connecting-IP": "203.0.113.62"},
        )
        self.assertEqual(code, 200)
        text = raw.decode("utf-8")
        self.assertNotIn("NETTOKEN", text)
        data = json.loads(text)
        self.assertFalse(data["success"])
        self.assertEqual(data["error"], "RuntimeError")
        self.assertTrue(any("RuntimeError" in tip for tip in data["troubleshooting"]))

        def wecom_opener(url, data, timeout):
            return 200, '{"errcode":40008,"errmsg":"invalid message type"}'

        self.app.webhook_test_opener = wecom_opener
        code, _, raw = self.req(
            "POST",
            "/api/webhook-test",
            {
                "kind": "wecom",
                "mode": "send",
                "url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=SENDWECOM",
            },
            headers={"CF-Connecting-IP": "203.0.113.63"},
        )
        self.assertEqual(code, 200)
        self.assertNotIn("SENDWECOM", raw.decode("utf-8"))
        data = json.loads(raw)
        self.assertFalse(data["success"])
        self.assertEqual(data["platform_code"], 40008)
        self.assertTrue(any("40008" in tip for tip in data["troubleshooting"]))
        self.assertTrue(any(item["code"] == "40008" for item in data["error_guide"]))

    def test_build_notifiers_propagates_feishu_signing_secret(self):
        user = self.app.store.create_user("feishu-sign@example.com")
        self.app.store.add_channel(
            user["id"],
            "feishu",
            "https://open.feishu.cn/open-apis/bot/v2/hook/heartbeat",
            secret="SECheartbeat-demo",
        )
        notifiers = self.app.build_notifiers(user["id"])
        self.assertEqual(len(notifiers), 1)
        self.assertEqual(getattr(notifiers[0], "secret", None), "SECheartbeat-demo")
        endpoint = notifiers[0].endpoint()
        self.assertIn("timestamp=", endpoint)
        self.assertIn("sign=", endpoint)

    def test_validation_rejects_bad_mode_and_overlong_text(self):
        base = {
            "kind": "wecom",
            "mode": "nope",
            "url": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=demo",
        }
        code, _, raw = self.req(
            "POST", "/api/webhook-test", base, headers={"CF-Connecting-IP": "203.0.113.70"}
        )
        self.assertEqual(code, 400)
        self.assertFalse(json.loads(raw)["ok"])
        long_payload = dict(base, mode="dry_run", text="x" * 501)
        code, _, raw = self.req(
            "POST", "/api/webhook-test", long_payload, headers={"CF-Connecting-IP": "203.0.113.71"}
        )
        self.assertEqual(code, 400)
        self.assertIn("text too long", json.loads(raw)["error"])


class WebhookTesterPageTests(unittest.TestCase):
    def test_route_ships_form_cta_and_chinese_seo(self):
        page = render_page(BASE, "0.2.2", "/webhook-tester")
        self.assertIn('<link rel="canonical" href="https://hook.kogasa.xyz/webhook-tester">', page)
        # Chinese high-intent title + bilingual meta description.
        title_match = __import__("re").search(r"<title>(.*?)</title>", page, __import__("re").S)
        self.assertIsNotNone(title_match)
        title = title_match.group(1)
        for kw in ("飞书/钉钉/企业微信 Webhook", "在线调试", "HMAC", "加签验签", "PulseWatch"):
            self.assertIn(kw, title, f"title missing {kw}: {title}")
        self.assertIn("Feishu DingTalk WeCom Webhook Tester", title)
        desc_match = __import__("re").search(
            r'<meta name="description" content="([^"]+)"', page
        )
        self.assertIsNotNone(desc_match)
        desc = desc_match.group(1)
        for kw in ("飞书", "钉钉", "企业微信", "HMAC-SHA256", "errcode", "Feishu/DingTalk/WeCom webhook tester"):
            self.assertIn(kw, desc, f"meta description missing {kw}")
        self.assertIn("Debug Feishu, DingTalk & WeCom Webhooks", page)
        for marker in (
            'id="whKind"',
            'id="whUrl"',
            'id="whSecret"',
            'id="whText"',
            'id="whDryBtn"',
            'id="whRehearseBtn"',
            'id="whSendBtn"',
            'id="whCopyBtn"',
            'id="whResult"',
            'id="whCta"',
            'id="whConnectBtn"',
            'id="whPresets"',
            'id="sbSimBtn"',
            'id="sbUpBox"',
            'id="sbSaveBtn"',
            'id="sbProLink"',
            '⚡ 零配置 Dry-Run 签名演练（无需填 URL）',
            '⚡ 浏览器一键模拟发送首条心跳（无需终端）',
            'data-i18n="wh_url_hint"',
            'data-i18n="sb_up_h"',
            'id="whPresetFeishu"',
            'id="whPresetDingtalk"',
            'id="whPresetWecom"',
            'data-wh-preset="feishu"',
            'data-wh-preset="dingtalk"',
            'data-wh-preset="wecom"',
            'onclick="whPreset(\'feishu\')"',
            'onclick="whPreset(\'dingtalk\')"',
            'onclick="whPreset(\'wecom\')"',
        ):
            self.assertIn(marker, page, marker)
        # 3-second demo presets + error-code reference markers.
        self.assertIn("一键填入示例（飞书 19021 / 钉钉 310000 / 企微 40008）", page)
        for code in ("19021", "310000", "40008"):
            self.assertIn(code, page)
        self.assertIn("签名拆解", page)
        self.assertIn("报错排查对照", page)
        self.assertIn(
            "通道已打通 → 一键将此告警通道接入 PulseWatch 定时任务心跳监控（免费 3 位 / Pro 50 位早鸟 ¥9.9 首年）",
            page,
        )
        # Conversion links: free sandbox + Afdian Pro (monthly/yearly, auto-issued).
        self.assertIn('id="whSandboxLink" href="/#sandboxBox"', page)
        self.assertIn('id="whProLink" href="https://afdian.com/a/stackpulse-lab"', page)
        self.assertIn("¥9.9/月 / ¥49/年", page)
        self.assertIn("自动发码", page)
        # Homepage top navigation prominently exposes the Webhook debugger entry.
        home = render_index(BASE, "0.2.2")
        self.assertIn('id="navWebhookTester" href="/webhook-tester"', home)
        self.assertIn("Webhook 调试（飞书/钉钉/企微）", home)
        self.assertIn('href="/webhook-tester"', home)

    def test_webhook_faq_and_route_jsonld(self):
        import html as _html
        import re as _re
        from pulsewatch.ui import WEBHOOK_FAQ

        page = render_page(BASE, "0.2.2", "/webhook-tester")
        blocks = _re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', page, _re.S
        )
        self.assertEqual(len(blocks), 1)
        ld = json.loads(blocks[0])
        graph = ld["@graph"]
        app = next(item for item in graph if item["@type"] == "SoftwareApplication")
        self.assertEqual(app["url"], BASE + "/webhook-tester")
        faq = next(item for item in graph if item["@type"] == "FAQPage")
        self.assertEqual(len(faq["mainEntity"]), len(WEBHOOK_FAQ))
        self.assertGreaterEqual(len(WEBHOOK_FAQ), 5)
        names = [q["name"] for q in faq["mainEntity"]]
        for idx, (q_zh, a_zh, q_en, a_en) in enumerate(WEBHOOK_FAQ, 1):
            self.assertIn(q_zh, names)
            self.assertEqual(faq["mainEntity"][idx - 1]["acceptedAnswer"]["text"], a_zh)
            self.assertIn(_html.escape(q_zh), page)
            self.assertIn(_html.escape(a_zh), page)
            self.assertIn(f'data-i18n="wh_faq_q{idx}"', page)
            self.assertIn(f'data-i18n="wh_faq_a{idx}"', page)
            self.assertIn(f'I18N.en.wh_faq_q{idx}=', page)
            self.assertIn(f'I18N.en.wh_faq_a{idx}=', page)
            self.assertIn(json.dumps(q_en, ensure_ascii=False), page)
            self.assertIn(json.dumps(a_en, ensure_ascii=False), page)
        self.assertIn('id="whFaq"', page)
        self.assertIn("常见问题（FAQ）", page)
        # Register English FAQ copy before the final setLang(lang) call.
        self.assertLess(page.index("I18N.en.wh_faq_q1="), page.rindex("setLang(lang);"))
        self.assertIn("19021", faq["mainEntity"][0]["name"])
        self.assertIn("310000", faq["mainEntity"][1]["name"])
        self.assertIn("40008", faq["mainEntity"][2]["name"])
        # Every route gets a canonical SoftwareApplication URL; only the
        # webhook tester carries the FAQPage graph.
        for route in ("/", "/cron-dst-checker", "/systemd-oncalendar-checker", "/dead-mans-switch"):
            other = render_page(BASE, "0.2.2", route)
            other_block = _re.search(
                r'<script type="application/ld\+json">(.*?)</script>', other, _re.S
            ).group(1)
            other_ld = json.loads(other_block)
            self.assertEqual(other_ld["@type"], "SoftwareApplication")
            self.assertEqual(other_ld["url"], BASE + ("/" if route == "/" else route))
            self.assertNotIn("FAQPage", other_block)

    def test_sitemap_and_route_http_200(self):
        server, app = create_server(host="127.0.0.1", port=0, db_path=":memory:", base_url="http://127.0.0.1")
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/webhook-tester")
            resp = conn.getresponse()
            body = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIn(b'id="whDryBtn"', body)
            self.assertIn("通道已打通 → 一键将此告警通道接入 PulseWatch".encode("utf-8"), body)
            conn.request("GET", "/sitemap.xml")
            resp = conn.getresponse()
            sitemap = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIn(b"<loc>http://127.0.0.1/webhook-tester</loc>", sitemap)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            app.close()

    @unittest.skipUnless(shutil.which("node"), "node is required to run the page script")
    def test_page_behavior_in_node(self):
        page = render_page(BASE, "0.2.2", "/webhook-tester")
        start = page.rindex("<script>") + len("<script>")
        end = page.rindex("</script>")
        script = page[start:end]
        harness = NODE_HARNESS.replace("__INLINE_SCRIPT__", script)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
            fh.write(harness)
            path = fh.name
        try:
            proc = subprocess.run(
                [shutil.which("node"), path], capture_output=True, text=True, timeout=60
            )
        finally:
            os.unlink(path)
        self.assertEqual(proc.returncode, 0, f"node harness failed:\n{proc.stderr}\n{proc.stdout}")
        self.assertIn("PASS", proc.stdout)


if __name__ == "__main__":
    unittest.main()
