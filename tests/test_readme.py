"""Regression tests for the public README.

The README is the first thing a user sees, and it silently drifted from the
shipped product before (it still described "step 1, no HTTP server" while the
v0.2 HTTP service was live).  These checks tie the document to the code:

* advertised version comes from ``pulsewatch.__version__``
* every shipped SEO landing route is documented
* core HTTP endpoints and quota numbers are documented
* self-hosting flags documented in the README exist in the real CLI
* no stale "step 1 / no listening port" claims
* relative Markdown links resolve; code fences are balanced

No network access and no third-party imports.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unittest

from pulsewatch import __version__
from pulsewatch.db import FREE_MONITOR_LIMIT, PRO_MONITOR_LIMIT
from pulsewatch.ui import SEO_ROUTES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")

CORE_ENDPOINTS = (
    "/healthz",
    "/ping/",
    "/badge/",
    "/api/cron-check",
    "/api/workspaces",
    "/api/dashboard",
    "/api/monitors",
    "/api/channels",
    "/api/license",
)

STALE_PHRASES = (
    "当前里程碑：**第 1 步",
    "本步骤不发网络请求",
    "不监听端口",
    "不监听任何端口",
)


def read_readme() -> str:
    with open(README, encoding="utf-8") as fh:
        return fh.read()


class ReadmeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = read_readme()

    def test_version_is_documented_and_matches_runtime(self):
        self.assertIn(f"v{__version__}", self.text)
        self.assertIn(f'"version":"{__version__}"', self.text)

    def test_every_seo_landing_route_is_documented(self):
        for route in SEO_ROUTES:
            self.assertIn(route, self.text, f"README does not mention SEO route {route}")

    def test_core_endpoints_are_documented(self):
        for endpoint in CORE_ENDPOINTS:
            self.assertIn(endpoint, self.text, f"README does not mention {endpoint}")

    def test_quota_numbers_come_from_constants(self):
        self.assertIn(f"**{FREE_MONITOR_LIMIT}**", self.text)
        self.assertIn(f"**{PRO_MONITOR_LIMIT}**", self.text)

    def test_no_stale_step_one_claims(self):
        for phrase in STALE_PHRASES:
            self.assertNotIn(phrase, self.text, f"stale README claim: {phrase}")

    def test_license_secret_is_documented_as_env_only(self):
        self.assertIn("PULSEWATCH_LICENSE_SECRET", self.text)
        self.assertIn("环境", self.text)
        # The README must not embed a literal value for the secret.
        self.assertNotRegex(self.text, r"PULSEWATCH_LICENSE_SECRET=['\"][A-Za-z0-9+/=]{16,}['\"]")

    def test_documented_cli_flags_exist(self):
        proc = subprocess.run(
            [sys.executable, "-m", "pulsewatch.web", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for flag in ("--host", "--port", "--db", "--base-url"):
            self.assertIn(flag, proc.stdout, f"{flag} missing from real CLI")
            self.assertIn(flag, self.text, f"{flag} not documented in README")
        self.assertIn("python3 -m pulsewatch.web", self.text)

    def test_relative_markdown_links_resolve(self):
        for target in re.findall(r"\]\(([^)]+)\)", self.text):
            target = target.split("#", 1)[0].strip()
            if not target or "://" in target or target.startswith("mailto:"):
                continue
            path = os.path.normpath(os.path.join(ROOT, target))
            self.assertTrue(os.path.exists(path), f"broken relative link: {target}")

    def test_code_fences_are_balanced(self):
        self.assertEqual(self.text.count("```") % 2, 0, "unbalanced Markdown code fences")


if __name__ == "__main__":
    unittest.main()
