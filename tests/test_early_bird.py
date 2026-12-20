import re
import shutil
import subprocess
import unittest
from pulsewatch.ui import SEO_ROUTES, render_page


class EarlyBirdBannerTests(unittest.TestCase):
    def test_early_bird_banner_and_i18n_present_on_all_routes(self):
        for route in SEO_ROUTES:
            html = render_page("https://hook.kogasa.xyz", "0.2.2", route)
            self.assertIn("earlyBirdBar", html, route)
            self.assertIn("¥9.9", html, route)
            self.assertIn("https://afdian.com/a/stackpulse-lab", html, route)
            self.assertIn("eb_tag:", html, route)
            if shutil.which("node"):
                scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
                self.assertTrue(scripts, route)
                proc = subprocess.run(["node", "--check"], input=scripts[-1], text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
