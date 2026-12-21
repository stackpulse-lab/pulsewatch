import unittest

from pulsewatch import db
from pulsewatch.engine import AlertEvent, HeartbeatEngine

BASE = 1_700_000_000


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.store = db.Store()
        self.user = self.store.create_user("owner@example.com", now=BASE)
        self.engine = HeartbeatEngine(self.store, base_url="https://pulse.example.com")
        self.monitor = self.engine.create_monitor(
            self.user["id"], "backup", period_seconds=300, grace_seconds=60, now=BASE
        )

    def tearDown(self):
        self.store.close()

    def ping(self, now):
        return self.engine.ping(self.monitor["token"], now=now)

    def test_create_monitor_validation(self):
        with self.assertRaises(db.ValidationError):
            self.engine.create_monitor(self.user["id"], "", now=BASE)
        with self.assertRaises(db.ValidationError):
            self.engine.create_monitor(self.user["id"], "x" * 65, now=BASE)
        with self.assertRaises(db.ValidationError):
            self.engine.create_monitor(self.user["id"], "x", period_seconds=59, now=BASE)
        with self.assertRaises(db.ValidationError):
            self.engine.create_monitor(self.user["id"], "x", period_seconds=86401, now=BASE)
        with self.assertRaises(db.ValidationError):
            self.engine.create_monitor(self.user["id"], "x", grace_seconds=-1, now=BASE)

    def test_initial_state_is_new(self):
        dashboard = self.engine.dashboard(self.user["id"], now=BASE)
        self.assertEqual(dashboard["plan"], "free")
        self.assertEqual(dashboard["used"], 1)
        self.assertEqual(dashboard["monitors"][0]["state"], "new")
        self.assertIsNone(dashboard["monitors"][0]["seconds_since_ping"])

    def test_ping_sets_up_and_records(self):
        result = self.ping(BASE + 10)
        self.assertFalse(result["recovered"])
        self.assertIsNone(result["event"])
        self.assertEqual(result["monitor"]["status"], "up")
        self.assertEqual(result["monitor"]["last_ping_ts"], BASE + 10)
        self.assertEqual(len(self.store.list_pings(self.monitor["id"])), 1)

    def test_late_then_down_boundaries(self):
        self.ping(BASE + 10)
        # exactly at period -> still on time
        events = self.engine.check(now=BASE + 310)
        self.assertEqual(events, [])
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["status"], "up")
        # one second past period -> late, still no alert
        self.engine.check(now=BASE + 311)
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["status"], "late")
        # exactly at period + grace -> not down yet
        self.assertEqual(self.engine.check(now=BASE + 370), [])
        # one second past -> down
        events = self.engine.check(now=BASE + 371)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, "down")
        self.assertEqual(events[0].monitor_id, self.monitor["id"])
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["status"], "down")

    def test_down_alert_is_not_repeated(self):
        self.ping(BASE + 10)
        first = self.engine.check(now=BASE + 371)
        second = self.engine.check(now=BASE + 900)
        third = self.engine.check(now=BASE + 10000)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(third, [])
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["alert_state"], "alerted")

    def test_recovery_event_once_after_down(self):
        self.ping(BASE + 10)
        self.engine.check(now=BASE + 371)
        result = self.ping(BASE + 500)
        self.assertTrue(result["recovered"])
        self.assertIsInstance(result["event"], AlertEvent)
        self.assertEqual(result["event"].kind, "recovered")
        self.assertEqual(result["event"].down_since_ts, BASE + 371)
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["status"], "up")
        # a second ping must not emit another recovery
        self.assertIsNone(self.ping(BASE + 520)["event"])
        self.assertEqual(self.engine.check(now=BASE + 530), [])

    def test_normal_ping_has_no_recovery_event(self):
        self.ping(BASE + 10)
        result = self.ping(BASE + 20)
        self.assertFalse(result["recovered"])
        self.assertIsNone(result["event"])

    def test_never_pinged_monitor_goes_down_from_creation(self):
        # created at BASE, period 300 + grace 60
        self.assertEqual(self.engine.check(now=BASE + 360), [])
        events = self.engine.check(now=BASE + 361)
        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0].last_ping_ts)
        text = events[0].render_text()
        self.assertIn("从未上报", text)

    def test_paused_monitor_is_skipped_and_rejects_pings(self):
        self.engine.pause(self.monitor["id"], now=BASE + 9_000)
        self.assertEqual(self.engine.check(now=BASE + 10_000), [])
        with self.assertRaises(db.MonitorPaused):
            self.ping(BASE + 10_001)
        self.engine.pause(self.monitor["id"], paused=False, now=BASE + 10_002)
        # Resuming restarts the clock: no immediate alert at BASE + 10_003.
        self.assertEqual(self.engine.check(now=BASE + 10_003), [])
        self.assertEqual(len(self.engine.check(now=BASE + 10_002 + 361)), 1)

    def test_unknown_token_raises(self):
        with self.assertRaises(db.NotFoundError):
            self.engine.ping("does-not-exist", now=BASE)

    def test_down_message_contains_ping_url_and_threshold(self):
        self.engine.check(now=BASE + 361)
        event = self.engine.check(now=BASE + 400)  # already alerted, no new event
        self.assertEqual(event, [])
        self.store.add_alert(self.monitor["id"], "down", "log", True, ts=BASE + 361)
        monitor = self.store.get_monitor(self.monitor["id"])
        rebuilt = AlertEvent(
            kind="down", monitor_id=monitor["id"], user_id=monitor["user_id"],
            name=monitor["name"], token=monitor["token"], ts=BASE + 361,
            period_seconds=300, grace_seconds=60, last_ping_ts=None,
            base_url="https://pulse.example.com",
        )
        text = rebuilt.render_text()
        self.assertIn("🔴 心跳丢失", text)
        self.assertIn("300s 周期 + 60s 宽限", text)
        self.assertIn(f"/ping/{self.monitor['token']}", text)
        self.assertEqual(rebuilt.ping_url(), f"https://pulse.example.com/ping/{self.monitor['token']}")

    def test_recovery_message_mentions_downtime(self):
        self.ping(BASE + 10)
        self.engine.check(now=BASE + 371)
        event = self.ping(BASE + 500)["event"]
        text = event.render_text()
        self.assertIn("🟢 心跳恢复", text)
        self.assertIn("停机时长：约 2 分钟", text)

    def test_dashboard_states(self):
        self.ping(BASE + 10)
        self.assertEqual(self.engine.dashboard(self.user["id"], now=BASE + 50)["monitors"][0]["state"], "up")
        self.assertEqual(self.engine.dashboard(self.user["id"], now=BASE + 311)["monitors"][0]["state"], "late")
        self.assertEqual(self.engine.dashboard(self.user["id"], now=BASE + 371)["monitors"][0]["state"], "down")
        paused = self.engine.pause(self.monitor["id"])
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(self.engine.dashboard(self.user["id"], now=BASE + 400)["monitors"][0]["state"], "paused")

    def test_user_limit_reports_plan_and_usage(self):
        info = self.engine.user_limit(self.user["id"], now=BASE)
        self.assertEqual(info, {"plan": "free", "limit": 3, "used": 1})


if __name__ == "__main__":
    unittest.main()
