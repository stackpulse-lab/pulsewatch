"""Regression tests for the bilingual SEO landing pages.

The page script calls ``setLang()`` during boot, before ``render_page()``
injects the per-route English copy.  Without re-applying the language after
that injection, English visitors (auto-detected browsers or ``?lang=en``)
saw the Chinese SEO card on otherwise English landing pages, and the
``<html lang>`` attribute stayed ``zh-CN`` the whole time.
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


def extract_inline_script(page: str) -> str:
    start = page.rindex("<script>") + len("<script>")
    end = page.rindex("</script>")
    return page[start:end]



class SeoLanguageTests(unittest.TestCase):
    def test_every_route_ships_english_copy(self):
        for route, meta in SEO_ROUTES.items():
            self.assertTrue(meta["seo_heading_en"], route)
            self.assertTrue(meta["seo_body_en"], route)

    def test_init_block_reapplies_language_after_english_copy(self):
        for route, meta in SEO_ROUTES.items():
            page = render_page(BASE, "0.2.2", route)
            i18n_at = page.index("I18N.en.seo_h=")
            orig_at = page.index("ORIG.seo_h=")
            reapply_at = page.rindex("setLang(lang);")
            self.assertLess(i18n_at, orig_at, route)
            self.assertLess(orig_at, reapply_at, route)
            # The re-apply must run inside the injected init block, not earlier.
            self.assertLess(page.index("document.getElementById(\"chkExpr\")"), reapply_at)
            self.assertIn(meta["seo_heading_en"], page)

    def test_set_lang_syncs_html_lang_attribute(self):
        page = render_index(BASE, "0.2.2")
        self.assertIn('document.documentElement.lang=lang==="en"?"en":"zh-CN";', page)
        # Default document language stays Chinese until the script decides.
        self.assertIn('<html lang="zh-CN">', page)

    def test_english_toggle_does_not_rely_on_missing_orig(self):
        page = render_index(BASE, "0.2.2")
        self.assertIn('e.innerHTML=lang==="en"&&I18N.en[k]?I18N.en[k]:ORIG[k];', page)

    @unittest.skipUnless(shutil.which("node"), "node is required to parse-check page JS")
    def test_inline_script_parses_in_every_route(self):
        for route in SEO_ROUTES:
            script = extract_inline_script(render_page(BASE, "0.2.2", route))
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
                fh.write(script)
                path = fh.name
            try:
                proc = subprocess.run(
                    [shutil.which("node"), "--check", path],
                    capture_output=True,
                    text=True,
                )
            finally:
                os.unlink(path)
            self.assertEqual(
                proc.returncode, 0, f"{route}: inline JS syntax error: {proc.stderr.strip()}"
            )


if __name__ == "__main__":
    unittest.main()
