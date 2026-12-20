import os
import re
import shutil
import subprocess
import unittest
from pulsewatch.ui import SEO_ROUTES, render_index, render_page

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://hook.kogasa.xyz"
Afdian = "https://afdian.com/a/stackpulse-lab"


class EarlyBirdTests(unittest.TestCase):
    def test_early_bird_banner_and_i18n_present_on_all_routes(self):
        for route in SEO_ROUTES:
            html = render_page(BASE, "0.2.2", route)
            self.assertIn("earlyBirdBar", html, route)
            self.assertIn("¥9.9", html, route)
            self.assertIn(Afdian, html, route)
            self.assertIn("eb_tag:", html, route)
            self.assertIn("eb_how_steps:", html, route)
            if shutil.which("node"):
                scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
                self.assertTrue(scripts, route)
                proc = subprocess.run(["node", "--check"], input=scripts[-1], text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_banner_has_honest_scarcity_and_claim_steps(self):
        home = render_index(BASE, "0.2.2")
        # No hardcoded, never-decrementing real-time counter.
        self.assertNotIn("剩余 20/20", home)
        self.assertNotIn("20/20 left", home)
        self.assertIn("限前 20 名 · 额满恢复原价", home)
        self.assertIn("¥9.90 月付档", home)
        self.assertIn("365 天", home)
        self.assertIn("自动发码", home)
        # Explicit 3-step checkout instructions inside the pricing tab.
        self.assertIn('id="ebHow"', home)
        how = home.split('id="ebHow"', 1)[1].split("</div>", 1)[0]
        self.assertEqual(how.count("<li>"), 3)
        self.assertIn("填写常用邮箱", how)
        self.assertIn("粘贴激活", how)
        self.assertIn("eb_how_h:", home)
        self.assertIn("How to claim the Early Bird", home)
        # Node interaction: switching to English updates banner + claim steps.
        if shutil.which("node"):
            self.assertIn("setLang", home)
            self.assertIn("Early Bird (First 20 Seats", home)
            self.assertIn("earlyBirdBar", home)

    def test_all_conversion_ctas_use_early_bird_offer(self):
        home = render_index(BASE, "0.2.2")
        tester = render_page(BASE, "0.2.2", "/webhook-tester")
        for page in (home, tester):
            self.assertIn("早鸟 ¥9.9 首年", page)
            self.assertIn("原价 ¥9.9/月 / ¥49/年", page)
            self.assertIn("自动发码", page)
        # Pricing card and every upgrade surface agree on the limited offer.
        self.assertIn("选 ¥9.90 月付档自动升级 365 天", home)
        self.assertIn("早鸟 ¥9.9 首年（限前 20 名）", home)
        self.assertIn("whProLink", tester)
        self.assertNotIn("Pro 50 个监控位 · 9.9 CNY/月", home)
        self.assertNotIn("（免费 3 位 / Pro 50 位 ¥9.9/月）", tester)
        # All purchase links still point to the live Afdian store.
        self.assertGreaterEqual(home.count(Afdian), 4)
        self.assertGreaterEqual(tester.count(Afdian), 3)

    def test_readme_advertises_actual_test_count(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        m = re.search(r"当前\s*(\d+)\s*个测试", readme)
        self.assertIsNotNone(m, "README must advertise the current test count")
        tests_dir = os.path.join(ROOT, "tests")
        total = 0
        for name in sorted(os.listdir(tests_dir)):
            if name.startswith("test_") and name.endswith(".py"):
                with open(os.path.join(tests_dir, name), encoding="utf-8") as fh:
                    src = fh.read()
                total += len(re.findall(r"^\s+def test_", src, re.M))
        self.assertEqual(int(m.group(1)), total)


if __name__ == "__main__":
    unittest.main()
