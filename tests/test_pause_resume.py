"""Regression tests: pausing and resuming must restart the timeout clock."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from pulsewatch import db
from pulsewatch.engine import HeartbeatEngine
from pulsewatch.web import PulseWatchApp, _make_handler

BASE = 1_700_000_000


class PauseResumeEngineTests(unittest.TestCase):
    def setUp(self):
        self.store = db.Store()
        self.user = self.store.create_user("pause@example.com", now=BASE)
        self.engine = HeartbeatEngine(self.store, base_url="https://pulse.example.com")
        self.monitor = self.engine.create_monitor(
            self.user["id"], "backup", period_seconds=300, grace_seconds=60, now=BASE
        )

    def tearDown(self):
        self.store.close()

    def ping(self, now):
        return self.engine.ping(self.monitor["token"], now=now)

    def test_resume_after_long_pause_restarts_clock_without_false_alert(self):
        self.ping(BASE + 10)
        self.engine.pause(self.monitor["id"], now=BASE + 100)
        # A week of maintenance while paused: no evaluation, pings rejected.
        self.assertEqual(self.engine.check(now=BASE + 7 * 86400), [])
        with self.assertRaises(db.MonitorPaused):
            self.ping(BASE + 7 * 86400 + 1)
        resume_at = BASE + 7 * 86400 + 100
        resumed = self.engine.pause(self.monitor["id"], paused=False, now=resume_at)
        self.assertEqual(resumed["paused"], 0)
        self.assertEqual(resumed["status"], "new")
        self.assertEqual(resumed["resumed_ts"], resume_at)
        self.assertEqual(resumed["last_ping_ts"], BASE + 10)  # history preserved
        # Old ping is still far in the past, yet no immediate down alert.
        self.assertEqual(self.engine.check(now=resume_at + 1), [])
        self.assertEqual(self.engine.check(now=resume_at + 300), [])
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["status"], "new")
        self.assertEqual(self.engine.check(now=resume_at + 360), [])
        self.assertEqual(self.store.get_monitor(self.monitor["id"])["status"], "late")
        # Down only after a full fresh period + grace from resume time.
        events = self.engine.check(now=resume_at + 361)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, "down")
        self.assertEqual(events[0].reference_ts, resume_at)
        self.assertEqual(events[0].last_ping_ts, BASE + 10)
        text = events[0].render_text()
        self.assertIn("已持续：6 分钟", text)
        self.assertIn("最后上报：2023-11-14 22:13:30 UTC", text)
        self.assertEqual(self.engine.check(now=resume_at + 1000), [])

    def test_dashboard_after_resume_new_then_late_then_down(self):
        self.ping(BASE + 10)
        resume_at = BASE + 50_000
        self.engine.pause(self.monitor["id"], now=BASE + 20_000)
        self.engine.pause(self.monitor["id"], paused=False, now=resume_at)
        states = {}
        for offset in (0, 10, 300, 301, 360, 361):
            dash = self.engine.dashboard(self.user["id"], now=resume_at + offset)
            item = dash["monitors"][0]
            states[offset] = item["state"]
            self.assertEqual(item["next_deadline_ts"], resume_at + 360)
        self.assertEqual(states, {0: "new", 10: "new", 300: "new", 301: "late", 360: "late", 361: "down"})

    def test_ping_after_resume_goes_up_and_clears_resumed_ts(self):
        self.ping(BASE + 10)
        resume_at = BASE + 20_000
        self.engine.pause(self.monitor["id"], now=BASE + 100)
        self.engine.pause(self.monitor["id"], paused=False, now=resume_at)
        result = self.ping(resume_at + 30)
        self.assertFalse(result["recovered"])
        self.assertIsNone(result["event"])
        self.assertEqual(result["monitor"]["status"], "up")
        self.assertIsNone(result["monitor"]["resumed_ts"])
        self.assertEqual(result["monitor"]["last_ping_ts"], resume_at + 30)
        dash = self.engine.dashboard(self.user["id"], now=resume_at + 50)
        self.assertEqual(dash["monitors"][0]["state"], "up")
        self.assertEqual(self.engine.check(now=resume_at + 30 + 360), [])

    def test_resuming_clears_stale_alert_state_without_recovery_spam(self):
        self.ping(BASE + 10)
        self.assertEqual(len(self.engine.check(now=BASE + 371)), 1)
        self.assertEqual(self.engine.check(now=BASE + 372), [])
        self.engine.pause(self.monitor["id"], now=BASE + 400)
        resume_at = BASE + 5_000
        resumed = self.engine.pause(self.monitor["id"], paused=False, now=resume_at)
        self.assertEqual(resumed["alert_state"], "ok")
        self.assertIsNone(resumed["down_since_ts"])
        self.assertEqual(self.engine.dashboard(self.user["id"], now=resume_at + 1)["monitors"][0]["state"], "new")
        result = self.ping(resume_at + 20)
        self.assertFalse(result["recovered"])
        self.assertIsNone(result["event"])
        # Still gets a fresh alert if the job stays silent after resume.
        events = self.engine.check(now=resume_at + 20 + 361)
        self.assertEqual([e.kind for e in events], ["down"])

    def test_idempotent_pause_and_resume_do_not_reset_timer(self):
        self.ping(BASE + 10)
        # Calling resume on an already-active monitor must not move the clock.
        same = self.engine.pause(self.monitor["id"], paused=False, now=BASE + 200)
        self.assertIsNone(same["resumed_ts"])
        # Calling pause on an already-paused monitor must not set resumed_ts.
        self.engine.pause(self.monitor["id"], now=BASE + 100)
        paused = self.engine.pause(self.monitor["id"], now=BASE + 150)
        self.assertEqual(paused["status"], "paused")
        self.assertIsNone(paused["resumed_ts"])
        self.assertEqual(self.engine.check(now=BASE + 371), [])
        # Resuming later gives a fresh window anchored at the resume time.
        self.engine.pause(self.monitor["id"], paused=False, now=BASE + 500)
        self.assertEqual(self.engine.check(now=BASE + 501), [])
        events = self.engine.check(now=BASE + 861)
        self.assertEqual([e.kind for e in events], ["down"])
        self.assertEqual(events[0].reference_ts, BASE + 500)

    def test_idempotent_calls_keep_active_timer(self):
        self.ping(BASE + 10)
        self.engine.pause(self.monitor["id"], paused=False, now=BASE + 200)
        events = self.engine.check(now=BASE + 371)
        self.assertEqual([e.kind for e in events], ["down"])
        self.assertEqual(events[0].reference_ts, BASE + 10)

    def test_pause_unknown_monitor_raises(self):
        with self.assertRaises(db.NotFoundError):
            self.engine.pause(99999, True, now=BASE)


class LegacySchemaMigrationTests(unittest.TestCase):
    def test_v1_database_gains_resumed_ts_without_data_loss(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "legacy.db")
        legacy_schema = db.SCHEMA.replace("    created_ts     INTEGER NOT NULL,\n    resumed_ts     INTEGER\n", "    created_ts     INTEGER NOT NULL\n")
        self.assertNotIn("resumed_ts", legacy_schema)
        conn = sqlite3.connect(path)
        conn.executescript(legacy_schema)
        conn.execute("INSERT INTO schema_meta(key, value) VALUES('version', '1')")
        conn.execute("INSERT INTO users(email, created_ts) VALUES('legacy@example.com', ?)", (BASE,))
        conn.execute(
            "INSERT INTO monitors(user_id, name, token, period_seconds, grace_seconds, status, alert_state, last_ping_ts, created_ts) "
            "VALUES(1, 'old-job', 'legacy_token_123', 300, 60, 'up', 'ok', ?, ?)",
            (BASE + 10, BASE),
        )
        conn.execute("INSERT INTO pings(monitor_id, ts) VALUES(1, ?)", (BASE + 10,))
        conn.commit()
        conn.close()

        store = db.Store(path)
        try:
            cols = {row["name"] for row in store.conn.execute("PRAGMA table_info(monitors)")}
            self.assertIn("resumed_ts", cols)
            self.assertEqual(store.conn.execute("SELECT value FROM schema_meta WHERE key='version'").fetchone()["value"], "2")
            self.assertEqual(store.get_user(1)["email"], "legacy@example.com")
            mon = store.get_monitor(1)
            self.assertEqual(mon["name"], "old-job")
            self.assertEqual(mon["last_ping_ts"], BASE + 10)
            self.assertIsNone(mon["resumed_ts"])
            self.assertEqual(len(store.list_pings(1)), 1)
            # Existing monitor behaves exactly as before until it is resumed.
            engine = HeartbeatEngine(store)
            self.assertEqual([e.kind for e in engine.check(now=BASE + 371)], ["down"])
        finally:
            store.close()


class PauseResumeHttpTests(unittest.TestCase):
    def setUp(self):
        self.now = [float(BASE)]
        self.app = PulseWatchApp(db_path=":memory:", clock=lambda: self.now[0])
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.app))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.cookie = ""

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.app.close()

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.headers.get("Set-Cookie"):
                self.cookie = resp.headers["Set-Cookie"].split(";")[0]
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_http_pause_then_resume_does_not_false_alert(self):
        status, reg = self.request("POST", "/api/workspaces", {"email": "http@example.com"})
        self.assertEqual(status, 201)
        status, created = self.request(
            "POST", "/api/monitors", {"name": "nightly", "period_seconds": 300, "grace_seconds": 60}
        )
        self.assertEqual(status, 201)
        mid = created["monitor"]["id"]
        token = created["monitor"]["token"]
        self.request("POST", f"/ping/{token}")
        # Advance 2 hours, pause, advance a week, resume.
        self.now[0] = BASE + 2 * 3600
        status, paused = self.request("POST", f"/api/monitors/{mid}/pause", {"paused": True})
        self.assertEqual(paused["monitor"]["status"], "paused")
        self.now[0] = BASE + 7 * 86400
        self.assertEqual(self.app.run_watchdog_once(), 0)
        status, resumed = self.request("POST", f"/api/monitors/{mid}/pause", {"paused": False})
        self.assertEqual(resumed["monitor"]["status"], "new")
        self.assertEqual(resumed["monitor"]["resumed_ts"], int(self.now[0]))
        # Watchdog right after resume: no false down alert.
        self.assertEqual(self.app.run_watchdog_once(), 0)
        _, dash = self.request("GET", "/api/dashboard")
        self.assertEqual(dash["monitors"][0]["state"], "new")
        self.assertEqual(dash["monitors"][0]["resumed_ts"], int(self.now[0]))
        # After a fresh period + grace without a ping, exactly one down alert.
        self.now[0] += 361
        self.assertEqual(self.app.run_watchdog_once(), 1)
        self.assertEqual(self.app.run_watchdog_once(), 0)
        _, dash = self.request("GET", "/api/dashboard")
        self.assertEqual(dash["monitors"][0]["state"], "down")


if __name__ == "__main__":
    unittest.main()
