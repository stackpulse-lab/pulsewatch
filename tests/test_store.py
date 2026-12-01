import os
import unittest
from unittest import mock

from pulsewatch import db
from pulsewatch import license as lic

BASE = 1_700_000_000
SIGNING_MATERIAL = "-".join(["unit", "level", "signing", "material"])


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {lic.SECRET_ENV: SIGNING_MATERIAL})
        self.env.start()
        self.store = db.Store()
        self.user = self.store.create_user("owner@example.com", now=BASE)

    def tearDown(self):
        self.store.close()
        self.env.stop()

    def monitor(self, name="job", period=300, grace=60, **kwargs):
        return self.store.create_monitor(
            self.user["id"], name, period, grace, now=BASE, **kwargs
        )

    def test_user_validation_and_duplicates(self):
        for bad in ("", "not-an-email", "a@b", "@b.co"):
            with self.assertRaises(db.ValidationError, msg=bad):
                self.store.create_user(bad, now=BASE)
        with self.assertRaises(db.ValidationError):
            self.store.create_user("OWNER@example.com", now=BASE)
        spaced = self.store.create_user("  spaced@example.com  ", now=BASE)
        self.assertEqual(spaced["email"], "spaced@example.com")
        self.assertEqual(self.store.get_user_by_email("Owner@Example.com")["id"], self.user["id"])

    def test_free_plan_allows_three_monitors(self):
        self.assertEqual(self.store.count_monitors(self.user["id"]), 0)
        for index in range(3):
            self.monitor(f"job-{index}")
        self.assertEqual(self.store.count_monitors(self.user["id"]), 3)
        self.assertEqual(db.monitor_limit(self.user, BASE), 3)
        with self.assertRaises(db.QuotaExceeded):
            self.monitor("job-4")

    def test_pro_license_unlocks_fifty_slots(self):
        key = lic.issue_key("owner@example.com", days=30, now=BASE)
        user = self.store.activate_license(self.user["id"], key, now=BASE)
        self.assertEqual(user["plan"], "pro")
        self.assertEqual(db.effective_plan(user, BASE), "pro")
        self.assertEqual(db.monitor_limit(user, BASE), 50)
        for index in range(4):
            self.monitor(f"job-{index}")
        self.assertEqual(self.store.count_monitors(self.user["id"]), 4)
        self.assertNotIn(key, str(user))

    def test_expired_license_keeps_free_plan(self):
        key = lic.issue_key("owner@example.com", days=1, now=BASE)
        user = self.store.activate_license(self.user["id"], key, now=BASE)
        self.assertEqual(db.effective_plan(user, BASE + 2 * 86400), "free")
        self.assertEqual(db.monitor_limit(user, BASE + 2 * 86400), 3)

    def test_invalid_or_foreign_license_rejected(self):
        with self.assertRaises(db.LicenseError):
            self.store.activate_license(self.user["id"], "pw1_bad_bad", now=BASE)
        other = lic.issue_key("someone@else.com", days=30, now=BASE)
        with self.assertRaises(Exception):
            self.store.activate_license(self.user["id"], other, now=BASE)
        self.assertEqual(self.store.get_user(self.user["id"])["plan"], "free")

    def test_project_ownership_enforced(self):
        project = self.store.create_project(self.user["id"], "prod", now=BASE)
        other = self.store.create_user("other@example.com", now=BASE)
        with self.assertRaises(db.ValidationError):
            self.store.create_monitor(other["id"], "x", 300, 60,
                                     project_id=project["id"], now=BASE)
        monitor = self.monitor("job", project_id=project["id"])
        self.assertEqual(monitor["project_name"], "prod")

    def test_duplicate_project_name_rejected(self):
        self.store.create_project(self.user["id"], "prod", now=BASE)
        with self.assertRaises(db.ValidationError):
            self.store.create_project(self.user["id"], "prod", now=BASE)

    def test_token_is_url_safe_and_unique(self):
        tokens = [self.monitor(f"job-{i}")["token"] for i in range(2)]
        for token in tokens:
            self.assertTrue(token.replace("-", "").replace("_", "").isalnum())
        with self.assertRaises(db.ValidationError):
            self.store.create_monitor(self.user["id"], "dup", 300, 60,
                                      token=tokens[0], now=BASE)
        # the rejected insert must not consume the free slot
        self.store.create_monitor(self.user["id"], "third", 300, 60, now=BASE)

    def test_pause_and_ping_records(self):
        monitor = self.monitor()
        self.store.record_ping(monitor["id"], BASE + 10, "127.0.0.1", "curl/8")
        pings = self.store.list_pings(monitor["id"])
        self.assertEqual(len(pings), 1)
        self.assertEqual(pings[0]["source_ip"], "127.0.0.1")
        paused = self.store.pause_monitor(monitor["id"])
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(self.store.count_active_monitors(self.user["id"]), 0)
        resumed = self.store.pause_monitor(monitor["id"], paused=False)
        self.assertEqual(resumed["paused"], 0)

    def test_update_monitor_allowlist(self):
        monitor = self.monitor()
        self.store.update_monitor(monitor["id"], status="up", last_ping_ts=BASE + 1)
        self.assertEqual(self.store.get_monitor(monitor["id"])["status"], "up")
        with self.assertRaises(db.ValidationError):
            self.store.update_monitor(monitor["id"], token="hijack")

    def test_delete_cascades(self):
        monitor = self.monitor()
        self.store.record_ping(monitor["id"], BASE + 5)
        self.store.add_alert(monitor["id"], "down", "log", True, ts=BASE + 5)
        self.store.delete_monitor(monitor["id"])
        self.assertEqual(self.store.list_pings(monitor["id"]), [])
        self.assertEqual(self.store.list_alerts(monitor["id"]), [])

    def test_schema_version_recorded(self):
        row = self.store.conn.execute(
            "SELECT value FROM schema_meta WHERE key = 'version'"
        ).fetchone()
        self.assertEqual(row["value"], str(db.SCHEMA_VERSION))

    def test_persistent_file_roundtrip(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "pulsewatch.db")
            first = db.Store(path)
            user = first.create_user("file@example.com", now=BASE)
            first.create_monitor(user["id"], "job", 300, 60, now=BASE)
            first.close()
            second = db.Store(path)
            self.assertEqual(second.count_monitors(user["id"]), 1)
            second.close()


if __name__ == "__main__":
    unittest.main()
