"""End-to-end HTTP, security, rate-limit, badge, and cron-checker tests."""

from __future__ import annotations

import http.client
import json
import os
import threading
import unittest

from pulsewatch import license as pw_license
from pulsewatch.db import ValidationError
from pulsewatch.web import create_server, validate_webhook_url


class WebE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.old_secret = os.environ.get("PULSEWATCH_LICENSE_SECRET")
        os.environ["PULSEWATCH_LICENSE_SECRET"] = "test-secret-key-at-least-32-chars!!"
        self.server, self.app = create_server(host="127.0.0.1", port=0, db_path=":memory:", base_url="http://127.0.0.1")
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
            raw = json.dumps(body).encode("utf-8") if isinstance(body, dict) else body
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=raw, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, data

    def test_healthz_and_homepage_with_security_headers(self):
        code, hdrs, raw = self.req("GET", "/healthz")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(raw)["ok"])
        self.assertEqual(hdrs.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(hdrs.get("X-Frame-Options"), "DENY")
        code, _, raw = self.req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"PulseWatch", raw)
        self.assertIn(b"cronpulse-cli", raw)

    def test_cron_checker_cron_dst_quartz_and_systemd(self):
        code, _, raw = self.req("POST", "/api/cron-check", {"kind": "cron", "expr": "0 9 * * 1-5", "tz": "Asia/Shanghai"})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(raw)["fires"])

        code, _, raw = self.req("POST", "/api/cron-check", {"kind": "cron", "expr": "0 0 30 2 *", "tz": "Asia/Shanghai"})
        self.assertEqual(code, 200)
        self.assertFalse(json.loads(raw)["fires"])

        code, _, raw = self.req("POST", "/api/cron-check", {"kind": "cron", "expr": "0 0 15W * *", "tz": "Asia/Shanghai"})
        self.assertEqual(code, 400)
        self.assertEqual(json.loads(raw)["error_kind"], "quartz_unsupported")

        code, _, raw = self.req("POST", "/api/cron-check", {"kind": "systemd", "expr": "*-*-* 01,06,21:00:00", "tz": "Asia/Shanghai"})
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(raw)["fires"])

    def test_workspace_monitors_quota_ping_badge_channels_and_pro_license(self):
        code, _, raw = self.req("POST", "/api/workspaces", {"email": "ops@example.com"})
        self.assertEqual(code, 201)
        key = json.loads(raw)["workspace_key"]
        auth = {"Authorization": f"Bearer {key}"}

        tokens = []
        for i in range(3):
            code, _, raw = self.req("POST", "/api/monitors", {"name": f"job-{i}", "period_seconds": 300, "grace_seconds": 60}, headers=auth)
            self.assertEqual(code, 201)
            tokens.append(json.loads(raw)["monitor"]["token"])
        code, _, raw = self.req("POST", "/api/monitors", {"name": "job-4", "period_seconds": 300, "grace_seconds": 60}, headers=auth)
        self.assertEqual(code, 402)
        quota = json.loads(raw)
        self.assertEqual(quota["code"], "quota_exceeded")
        self.assertTrue(quota["upgrade_url"].startswith("https://afdian.com/a/stackpulse-lab"))

        code, _, raw = self.req("POST", f"/ping/{tokens[0]}")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["status"], "up")

        code, hdrs, raw = self.req("GET", f"/badge/{tokens[0]}.svg")
        self.assertEqual(code, 200)
        self.assertIn("image/svg+xml", hdrs.get("Content-Type", ""))
        self.assertIn(b"UP", raw)

        code, _, _ = self.req("POST", "/api/channels", {"kind": "feishu", "target_url": "http://127.0.0.1:8080/hook"}, headers=auth)
        self.assertEqual(code, 400)
        code, _, _ = self.req("POST", "/api/channels", {"kind": "feishu", "target_url": "https://evil.example.com/hook"}, headers=auth)
        self.assertEqual(code, 400)
        code, _, raw = self.req("POST", "/api/channels", {"kind": "feishu", "target_url": "https://open.feishu.cn/open-apis/bot/v2/hook/abc"}, headers=auth)
        self.assertEqual(code, 201)
        self.assertIn("***", json.loads(raw)["channel"]["target_masked"])

        pro_key = pw_license.issue_key("ops@example.com", days=365)
        code, _, raw = self.req("POST", "/api/license", {"key": pro_key}, headers=auth)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["plan"], "pro")
        code, _, _ = self.req("POST", "/api/monitors", {"name": "job-4", "period_seconds": 300, "grace_seconds": 60}, headers=auth)
        self.assertEqual(code, 201)

    def test_console_renders_quota_upgrade_cta(self):
        code, _, raw = self.req("GET", "/dead-mans-switch")
        self.assertEqual(code, 200)
        page = raw.decode("utf-8")
        self.assertIn('id="quotaUpgrade"', page)
        self.assertIn('data.code==="quota_exceeded"', page)
        self.assertIn("https://afdian.com/a/stackpulse-lab", page)

    def test_body_size_limit_and_webhook_validator(self):
        code, _, _ = self.req("POST", "/api/cron-check", body=b"x" * 20000)
        self.assertEqual(code, 413)
        with self.assertRaises(ValidationError):
            validate_webhook_url("wecom", "https://169.254.169.254/latest/meta-data")



    def test_seo_robots_sitemap_and_meta(self):
        code, hdrs, raw = self.req("GET", "/robots.txt")
        self.assertEqual(code, 200)
        self.assertIn(b"Sitemap:", raw)
        self.assertIn(b"Disallow: /ping/", raw)

        code, hdrs, raw = self.req("GET", "/sitemap.xml")
        self.assertEqual(code, 200)
        self.assertIn("application/xml", hdrs.get("Content-Type", ""))
        self.assertIn(b"<urlset", raw)

        code, _, raw = self.req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b'rel="canonical"', raw)
        self.assertIn(b'property="og:title"', raw)
        self.assertIn(b'application/ld+json', raw)



    def test_dedicated_seo_landing_routes_and_sitemap(self):
        code, _, raw = self.req("GET", "/sitemap.xml")
        self.assertEqual(code, 200)
        for route in ("/cron-dst-checker", "/systemd-oncalendar-checker", "/dead-mans-switch"):
            self.assertIn(route.encode("utf-8"), raw)
            rc, _, body = self.req("GET", route)
            self.assertEqual(rc, 200)
            self.assertIn(f'rel="canonical" href="http://127.0.0.1{route}"'.encode("utf-8"), body)
        _, _, dst_body = self.req("GET", "/cron-dst-checker")
        self.assertIn(b"Online Cron DST Trap Checker", dst_body)
        _, _, sd_body = self.req("GET", "/systemd-oncalendar-checker")
        self.assertIn(b"Online systemd OnCalendar Checker", sd_body)
        _, _, dms_body = self.req("GET", "/dead-mans-switch")
        self.assertIn(b"Dead Man", dms_body)


if __name__ == "__main__":
    unittest.main()
