"""Regression tests for the checker -> heartbeat conversion CTA.

The highest-intent moment on the site is right after a visitor checks a real
cron/systemd expression: the schedule is valid, but nothing tells them that a
valid expression still says nothing about whether the job actually ran.  The
CTA must appear only after a successful check (never on a parse error), stay
bilingual, and hand the visitor to the heartbeat console with the expression
prefilled instead of making them type it again.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pulsewatch.ui import SEO_ROUTES, render_index, render_page  # noqa: E402

BASE = "https://hook.kogasa.xyz"
CTA_KEYS = ("cta_h", "cta_p", "cta_mon", "cta_pro")

NODE_HARNESS = r"""
// Minimal DOM stub: only what the inline page script touches at boot.
const elements = new Map();
function el(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      id,
      style: { display: id === "chkCta" || id === "chkResult" ? "none" : "" },
      dataset: {},
      classList: { add() {}, remove() {}, contains() { return false; } },
      innerHTML: "",
      textContent: "",
      value: id === "chkExpr" ? "0 2 * * *" : "",
      onclick: null,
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
  querySelector: (sel) => ({
    click() { globalThis.__tabClicked = sel; },
  }),
};
globalThis.navigator = { language: "en-US" };
globalThis.location = { search: "?lang=en" };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };

__INLINE_SCRIPT__

const responses = {
  ok: { status: 200, body: { ok: true, explanation: "At 02:00", timezone: "UTC",
    fires: true, runs: ["2026-12-13T02:00:00", "2026-12-14T02:00:00"], dst_warnings: [] } },
  never: { status: 200, body: { ok: true, explanation: "Feb 30", timezone: "UTC",
    fires: false, check_note: "never fires within 8 years", runs: [], dst_warnings: [] } },
  error: { status: 200, body: { ok: false, error_kind: "syntax", error: "invalid day field" } },
};
let mode = "ok";
globalThis.fetch = async () => ({ status: 200, json: async () => responses[mode].body });

function assert(cond, msg) { if (!cond) { throw new Error(msg); } }

(async () => {
  const cta = document.getElementById("chkCta");
  const box = document.getElementById("chkResult");
  assert(cta.style.display === "none", "CTA must start hidden");
  assert(!/cta_h/.test(document.getElementById("monName").value), "no prefill before click");

  mode = "ok";
  await runCronCheck();
  assert(box.textContent.startsWith("OK:"), "success output missing: " + box.textContent);
  assert(cta.style.display === "block", "CTA must appear after a successful check");

  mode = "never";
  await runCronCheck();
  assert(cta.style.display === "block", "CTA must appear for never-firing schedules too");
  assert(box.textContent.includes("NEVER FIRES"), "never-fires note missing");

  mode = "error";
  await runCronCheck();
  assert(box.textContent.startsWith("ERROR ("), "error output missing: " + box.textContent);
  assert(cta.style.display === "none", "CTA must be hidden when the expression is invalid");

  // Error -> success must bring the CTA back.
  mode = "ok";
  await runCronCheck();
  assert(cta.style.display === "block", "CTA must reappear after a later success");

  document.getElementById("chkExpr").value = "*/15 9-17 * * 1-5";
  document.getElementById("ctaMonBtn").onclick();
  assert(globalThis.__tabClicked === '.tab[data-tab="console"]', "CTA must open the console tab");
  assert(document.getElementById("monName").value === "heartbeat: */15 9-17 * * 1-5",
    "monitor name prefill mismatch: " + document.getElementById("monName").value);
  assert(globalThis.__focused === "monName", "monitor name field must be focused");

  // A user-provided name must never be overwritten.
  document.getElementById("monName").value = "nightly-backup";
  document.getElementById("ctaMonBtn").onclick();
  assert(document.getElementById("monName").value === "nightly-backup", "prefill overwrote user input");

  console.log("PASS");
})().catch((err) => { console.error(err.message); process.exit(1); });
"""


def inline_script(page: str) -> str:
    start = page.rindex("<script>") + len("<script>")
    end = page.rindex("</script>")
    return page[start:end]


class ConversionCtaMarkupTests(unittest.TestCase):
    def test_cta_is_hidden_by_default_and_sits_in_checker_panel(self):
        page = render_index(BASE, "0.2.2")
        self.assertIn('id="chkCta"', page)
        self.assertIn('class="ok-box" style="display:none;margin-top:12px;"', page)
        self.assertLess(page.index('id="chkResult"'), page.index('id="chkCta"'))
        self.assertLess(page.index('id="chkCta"'), page.index("离线 CLI"))
        self.assertLess(page.index('id="tab-checker"'), page.index('id="chkCta"'))
        self.assertLess(page.index('id="chkCta"'), page.index('id="tab-console"'))

    def test_cta_keys_are_bilingual(self):
        page = render_index(BASE, "0.2.2")
        for key in CTA_KEYS:
            self.assertIn(f'data-i18n="{key}"', page, key)
            self.assertIn(f'{key}:"', page, key)
        # The English copy must not silently fall back to Chinese.
        en_start = page.index("const I18N={en:{")
        en_block = page[en_start:page.index("}};", en_start)]
        for key in CTA_KEYS:
            marker = f'{key}:"'
            idx = en_block.index(marker) + len(marker)
            value = en_block[idx:en_block.index('"', idx)]
            self.assertTrue(value.strip(), key)
            self.assertFalse(any("\u4e00" <= ch <= "\u9fff" for ch in value), key)

    def test_cta_shown_only_after_successful_check(self):
        script = inline_script(render_index(BASE, "0.2.2"))
        body = script[script.index("async function runCronCheck()"):script.index("document.getElementById(\"chkRunBtn\")")]
        hide_at = body.index('cta.style.display="none"')
        request_at = body.index("await api(")
        error_at = body.index("return;")
        show_at = body.index('cta.style.display="block"')
        self.assertLess(hide_at, request_at, "stale CTA must be cleared before the request")
        self.assertLess(error_at, show_at, "error branch must return before showing the CTA")
        self.assertLess(request_at, show_at, "CTA must be shown only after the API answered")

    def test_cta_button_hands_over_to_console_with_prefill(self):
        script = inline_script(render_index(BASE, "0.2.2"))
        self.assertIn('document.getElementById("ctaMonBtn").onclick=', script)
        handler = script[script.index('document.getElementById("ctaMonBtn").onclick='):]
        handler = handler[:handler.index(";", handler.index("}};"))]
        self.assertIn('.tab[data-tab="console"]', handler)
        self.assertIn('if(!n.value)n.value="heartbeat: "+document.getElementById("chkExpr").value', handler)
        self.assertIn("n.focus()", handler)

    def test_every_route_ships_the_cta_and_parses(self):
        for route in SEO_ROUTES:
            page = render_page(BASE, "0.2.2", route)
            self.assertIn('id="chkCta"', page, route)
            self.assertIn('data-i18n="cta_p"', page, route)

    @unittest.skipUnless(shutil.which("node"), "node is required to run the page script")
    def test_cta_behaviour_in_node(self):
        script = inline_script(render_page(BASE, "0.2.2", "/cron-dst-checker"))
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
