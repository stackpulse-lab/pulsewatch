"""Regression tests for the bilingual console and the Pro activation handoff.

Paying users land on the console with a ``pw1.`` license key in hand.  Before
this change the key stayed in the input field, the success message was a bare
Chinese sentence, the expiry date returned by ``/api/license`` was thrown away,
and the dashboard gave no hint about the next two steps (alert channel, then a
heartbeat monitor).  Dynamic console strings were also Chinese-only even when
the rest of the page was in English.

These checks cover the server-side expiry field, the bilingual dynamic
rendering, and the activation state machine in a real JS runtime (via node).
"""

import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pulsewatch import license as pw_license  # noqa: E402
from pulsewatch.ui import render_index  # noqa: E402
from pulsewatch.web import create_server  # noqa: E402

BASE = "https://hook.kogasa.xyz"
BILINGUAL_KEYS = (
    "lic_ok_h",
    "lic_exp_lbl",
    "lic_next_h",
    "lic_next_s1",
    "lic_next_s2",
    "lic_docs",
    "preset_dst",
    "preset_never",
    "preset_quartz",
    "preset_sd",
    "offline_tools",
    "chan_feishu",
    "chan_wecom",
    "chan_dingtalk",
)


def inline_script(page: str) -> str:
    start = page.rindex("<script>") + len("<script>")
    end = page.rindex("</script>")
    return page[start:end]


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


NODE_HARNESS = r"""
const elements = new Map();
function el(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      id,
      style: { display: id === "licSuccess" ? "none" : "" },
      dataset: {},
      classList: { add() {}, remove() {}, contains() { return false; } },
      innerHTML: "",
      textContent: "",
      value: "",
      onclick: null,
      focus() {},
      click() { if (typeof this.onclick === "function") this.onclick(); },
      previousElementSibling: { textContent: "" },
    });
  }
  return elements.get(id);
}
globalThis.document = {
  documentElement: { lang: "zh-CN" },
  getElementById: (id) => el(id),
  querySelectorAll: () => [],
  querySelector: () => ({ click() {}, innerHTML: "", value: "" }),
};
globalThis.navigator = { language: "en-US" };
globalThis.location = { search: "" };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };

__INLINE_SCRIPT__

const EXPIRES_TS = 1800000000;
const EXPIRES_DATE = new Date(EXPIRES_TS * 1000).toISOString().slice(0, 10);
const dashFree = {
  ok: true, email: "ops@example.com", plan: "free", limit: 3, used: 3,
  expires_ts: null, monitors: [], channels: [], alerts: [],
};
const dashPro = {
  ok: true, email: "ops@example.com", plan: "pro", limit: 50, used: 3,
  expires_ts: EXPIRES_TS,
  monitors: [{
    id: 1, name: "nightly-backup", state: "up", period_seconds: 3600,
    grace_seconds: 300, paused: false, token: "tok-demo",
    badge_url: "/badge/tok-demo.svg",
    curl_cmd: "curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/tok-demo",
  }],
  channels: [], alerts: [],
};
let currentDash = dashFree;
let licenseOk = false;
globalThis.__fetchLog = [];
globalThis.fetch = async (url, opts) => {
  const method = (opts && opts.method) || "GET";
  globalThis.__fetchLog.push(method + " " + url);
  if (url === "/api/dashboard") {
    return { status: 200, json: async () => currentDash };
  }
  if (url === "/api/license") {
    const body = JSON.parse((opts && opts.body) || "{}");
    if (licenseOk && body.key === "pw1.good.key") {
      currentDash = dashPro;
      return { status: 200, json: async () => ({ ok: true, plan: "pro", expires_ts: EXPIRES_TS }) };
    }
    return { status: 400, json: async () => ({ ok: false, error: "invalid license key" }) };
  }
  return { status: 404, json: async () => ({ ok: false, error: "not found" }) };
};

function assert(cond, msg) { if (!cond) { throw new Error(msg); } }

(async () => {
  // English auto-detection is active at boot.
  assert(lang === "en", "expected English boot for en-US browser");
  assert(el("licSuccess").style.display === "none", "success panel must start hidden");

  await loadDashboard();
  assert(el("dashPlan").textContent === "FREE", "plan pill mismatch");
  assert(el("dashQuota").textContent.includes("Monitors: 3 / 3"),
    "English quota missing: " + el("dashQuota").textContent);
  assert(el("quotaUpgrade").style.display === "block", "free quota banner must show at 3/3");
  assert(el("monList").innerHTML.includes("No monitors yet"), "monitor empty state not English");
  assert(el("chanList").innerHTML.includes("No alert channels configured"), "channel empty state not English");
  assert(el("alertList").innerHTML.includes("No alerts yet"), "alert empty state not English");

  setLang("zh");
  assert(el("dashQuota").textContent.includes("监控位："), "Chinese quota not re-rendered on toggle");
  assert(el("monList").innerHTML.includes("暂无监控任务"), "Chinese empty state not re-rendered");

  setLang("en");
  assert(el("dashQuota").textContent.includes("Monitors: 3 / 3"), "English quota not restored");

  // Failed activation keeps the typed key and hides any success panel.
  licenseOk = false;
  el("licKey").value = "pw1.bad.key";
  await el("licBtn").onclick();
  assert(el("licKey").value === "pw1.bad.key", "key must stay so the user can fix a typo");
  assert(el("licSuccess").style.display === "none", "success panel must stay hidden on error");
  assert(el("licMsg").innerHTML.includes("err-box"), "error message missing");
  assert(el("licMsg").innerHTML.includes("invalid license key"), "server error missing");

  // Successful activation clears the key, shows expiry + next steps, reloads dashboard.
  licenseOk = true;
  globalThis.__fetchLog = [];
  el("licKey").value = "pw1.good.key";
  await el("licBtn").onclick();
  assert(el("licKey").value === "", "license key must be cleared from the input after success");
  assert(el("licSuccess").style.display === "block", "success panel must show after activation");
  assert(el("licExp").textContent === EXPIRES_DATE,
    "expiry mismatch: " + el("licExp").textContent + " vs " + EXPIRES_DATE);
  assert(el("licMsg").innerHTML === "", "stale error message must be cleared");
  assert(el("dashPlan").textContent === "PRO", "plan pill must update to PRO");
  assert(el("dashQuota").textContent.includes("Monitors: 3 / 50"),
    "quota must update to Pro limit: " + el("dashQuota").textContent);
  assert(el("dashQuota").textContent.includes("valid until (UTC) " + EXPIRES_DATE),
    "Pro expiry missing from dashboard: " + el("dashQuota").textContent);
  assert(el("quotaUpgrade").style.display === "none", "upgrade banner must hide after activation");
  assert(el("monList").innerHTML.includes("nightly-backup"), "dashboard did not reload monitors");
  assert(el("monList").innerHTML.includes("Pause"), "monitor action not English");
  assert(el("monList").innerHTML.includes("Delete"), "delete action not English");
  assert(el("monList").innerHTML.includes("Copy"), "copy action not English");
  assert(globalThis.__fetchLog.join(",").endsWith("GET /api/dashboard"),
    "dashboard must be reloaded after activation: " + globalThis.__fetchLog.join(","));

  setLang("zh");
  assert(el("dashQuota").textContent.includes("有效期至（UTC） " + EXPIRES_DATE),
    "Chinese expiry missing: " + el("dashQuota").textContent);
  assert(el("monList").innerHTML.includes("暂停"), "pause action not Chinese");
  assert(el("monList").innerHTML.includes("删除"), "delete action not Chinese");
  assert(el("monList").innerHTML.includes("复制"), "copy action not Chinese");

  console.log("PASS");
})().catch((err) => { console.error(err.message); process.exit(1); });
"""


class ProOnboardingMarkupTests(unittest.TestCase):
    def test_success_panel_is_hidden_and_after_license_form(self):
        page = render_index(BASE, "0.2.2")
        self.assertIn('id="licSuccess"', page)
        self.assertIn('id="licSuccess" class="ok-box" style="display:none;margin-top:10px;"', page)
        for marker in (
            'id="licKey"',
            'id="licBtn"',
            'id="licMsg"',
            'id="licSuccess"',
            'id="licExp"',
            'data-i18n="alerts_h"',
        ):
            self.assertIn(marker, page, marker)
        self.assertLess(page.index('id="licMsg"'), page.index('id="licSuccess"'))
        self.assertLess(page.index('id="licSuccess"'), page.index('id="alertList"'))

    def test_new_keys_are_documented_in_english_without_cjk(self):
        page = render_index(BASE, "0.2.2")
        en_start = page.index("const I18N={en:{")
        en_block = page[en_start:page.index("}};", en_start)]
        for key in BILINGUAL_KEYS:
            self.assertIn(f'data-i18n="{key}"', page, key)
            marker = f"{key}:"
            self.assertIn(marker, en_block, key)
            idx = en_block.index(marker) + len(marker)
            self.assertEqual(en_block[idx], '"', f"{key} English value must be a string")
            end = en_block.index('"', idx + 1)
            value = en_block[idx + 1:end]
            self.assertTrue(value.strip(), key)
            self.assertFalse(has_cjk(value), f"{key} English copy contains CJK: {value}")

    def test_activation_handler_orders_success_side_effects_after_ok(self):
        script = inline_script(render_index(BASE, "0.2.2"))
        start = script.index('document.getElementById("licBtn").onclick=')
        # The activation handler is the last statement of the inline script.
        handler = script[start:]
        hide_at = handler.index("panel.style.display=\"none\"")
        request_at = handler.index("await api(\"/api/license\"")
        error_return = handler.index("return;")
        clear_at = handler.index("keyEl.value=\"\"")
        render_at = handler.index("renderLicSuccess()")
        show_at = handler.index("panel.style.display=\"block\"")
        reload_at = handler.index("await loadDashboard()")
        self.assertLess(hide_at, request_at, "stale success panel must be cleared before request")
        self.assertLess(error_return, clear_at, "key must only be cleared after data.ok")
        self.assertLess(clear_at, render_at)
        self.assertLess(render_at, show_at)
        self.assertLess(show_at, reload_at)

    def test_set_lang_rerenders_dynamic_dashboard_and_success(self):
        script = inline_script(render_index(BASE, "0.2.2"))
        set_lang = script[script.index("function setLang(l)"):script.index('document.getElementById("langBtn").onclick')]
        self.assertIn("if(lastDash)renderDashboard(lastDash);", set_lang)
        self.assertIn("if(lastNewKey)renderNewKeyBanner(lastNewKey);", set_lang)
        self.assertIn("if(lastLicExpires!==null)renderLicSuccess();", set_lang)
        dash = script[script.index("function renderDashboard(data)"):script.index("async function loadDashboard()")]
        for pair in (
            'tr("监控位：","Monitors: ")',
            'tr("暂无监控任务","No monitors yet")',
            'tr("未配置 Webhook","No alert channels configured")',
            'tr("暂无告警记录","No alerts yet")',
            'tr("暂停","Pause")',
            'tr("删除","Delete")',
            'tr("复制","Copy")',
        ):
            self.assertIn(pair, dash, pair)

    @unittest.skipUnless(shutil.which("node"), "node is required to run the page script")
    def test_console_and_activation_flow_in_node(self):
        script = inline_script(render_index(BASE, "0.2.2"))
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


class DashboardExpiryApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.old_secret = os.environ.get("PULSEWATCH_LICENSE_SECRET")
        os.environ["PULSEWATCH_LICENSE_SECRET"] = "test-secret-key-at-least-32-chars!!"
        self.server, self.app = create_server(
            host="127.0.0.1", port=0, db_path=":memory:", base_url="http://127.0.0.1"
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.app.close()
        if self.old_secret is None:
            os.environ.pop("PULSEWATCH_LICENSE_SECRET", None)
        else:
            os.environ["PULSEWATCH_LICENSE_SECRET"] = self.old_secret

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
        conn.close()
        return resp.status, data

    def test_dashboard_exposes_license_expiry_before_and_after_activation(self):
        code, raw = self.req("POST", "/api/workspaces", {"email": "ops@example.com"})
        self.assertEqual(code, 201)
        key = json.loads(raw)["workspace_key"]
        auth = {"Authorization": f"Bearer {key}"}

        code, raw = self.req("GET", "/api/dashboard", headers=auth)
        self.assertEqual(code, 200)
        dash = json.loads(raw)
        self.assertEqual(dash["plan"], "free")
        self.assertIsNone(dash["expires_ts"])

        pro_key = pw_license.issue_key("ops@example.com", days=365)
        code, raw = self.req("POST", "/api/license", {"key": pro_key}, headers=auth)
        self.assertEqual(code, 200)
        activated = json.loads(raw)
        self.assertEqual(activated["plan"], "pro")
        self.assertIsInstance(activated["expires_ts"], int)

        code, raw = self.req("GET", "/api/dashboard", headers=auth)
        self.assertEqual(code, 200)
        dash = json.loads(raw)
        self.assertEqual(dash["plan"], "pro")
        self.assertEqual(dash["limit"], 50)
        self.assertEqual(dash["expires_ts"], activated["expires_ts"])


if __name__ == "__main__":
    unittest.main()
