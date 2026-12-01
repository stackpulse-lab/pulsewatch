import base64
import hashlib
import hmac
import json
import unittest
import urllib.parse

from pulsewatch import db
from pulsewatch import notifiers as n
from pulsewatch.engine import HeartbeatEngine

BASE = 1_700_000_000


class FakeOpener:
    def __init__(self, status=200, body='{"errcode":0}'):
        self.status = status
        self.body = body
        self.calls = []

    def __call__(self, url, data, timeout):
        self.calls.append((url, data, timeout))
        return self.status, self.body


class WebhookTest(unittest.TestCase):
    def test_feishu_payload(self):
        opener = FakeOpener(body='{"code":0}')
        notifier = n.FeishuNotifier("https://open.feishu.cn/open-apis/bot/v2/hook/secret-token", opener=opener)
        delivery = notifier.send("hello")
        self.assertTrue(delivery.ok)
        self.assertEqual(delivery.channel, "feishu")
        url, body, timeout = opener.calls[0]
        payload = json.loads(body)
        self.assertEqual(payload, {"msg_type": "text", "content": {"text": "hello"}})
        self.assertEqual(timeout, 5.0)

    def test_wecom_payload(self):
        opener = FakeOpener(body='{"errcode":0,"errmsg":"ok"}')
        delivery = n.WeComNotifier("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc", opener=opener).send("hi")
        self.assertTrue(delivery.ok)
        self.assertEqual(json.loads(opener.calls[0][1]),
                         {"msgtype": "text", "text": {"content": "hi"}})

    def test_dingtalk_payload_and_signature(self):
        opener = FakeOpener(body='{"errcode":0}')
        notifier = n.DingTalkNotifier(
            "https://oapi.dingtalk.com/robot/send?access_token=tok",
            secret="SECxyz", opener=opener, clock=lambda: 1700000000.5,
        )
        self.assertTrue(notifier.send("hi").ok)
        url = opener.calls[0][0]
        self.assertIn("timestamp=1700000000500", url)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        expected = base64.b64encode(
            hmac.new(b"SECxyz", b"1700000000500\nSECxyz", hashlib.sha256).digest()
        ).decode()
        self.assertEqual(query["sign"][0], expected)
        self.assertEqual(json.loads(opener.calls[0][1]),
                         {"msgtype": "text", "text": {"content": "hi"}})

    def test_dingtalk_without_secret_has_no_sign(self):
        opener = FakeOpener()
        n.DingTalkNotifier("https://oapi.dingtalk.com/robot/send?access_token=tok", opener=opener).send("hi")
        self.assertNotIn("sign=", opener.calls[0][0])

    def test_target_and_error_never_leak_token(self):
        opener = FakeOpener(status=500, body="")
        notifier = n.WeComNotifier("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=SUPERSECRET", opener=opener)
        delivery = notifier.send("x")
        self.assertFalse(delivery.ok)
        self.assertNotIn("SUPERSECRET", delivery.target_masked)
        self.assertNotIn("SUPERSECRET", str(delivery.error))
        self.assertEqual(delivery.target_masked, "https://qyapi.weixin.qq.com/***")

    def test_network_exception_is_masked(self):
        def boom(url, data, timeout):
            raise RuntimeError("token=SUPERSECRET went wrong")

        delivery = n.FeishuNotifier("https://open.feishu.cn/hook/SUPERSECRET", opener=boom).send("x")
        self.assertFalse(delivery.ok)
        self.assertEqual(delivery.error, "RuntimeError")
        self.assertNotIn("SUPERSECRET", str(delivery))

    def test_business_error_detected(self):
        opener = FakeOpener(body='{"errcode":310000,"errmsg":"sign not match"}')
        delivery = n.FeishuNotifier("https://open.feishu.cn/hook/x", opener=opener).send("x")
        self.assertFalse(delivery.ok)
        self.assertIn("errcode_310000", delivery.error)
        self.assertIn("sign not match", delivery.error)

    def test_non_json_2xx_is_success(self):
        opener = FakeOpener(status=204, body="")
        self.assertTrue(n.FeishuNotifier("https://x.test/hook", opener=opener).send("x").ok)

    def test_invalid_webhook_url_rejected(self):
        with self.assertRaises(ValueError):
            n.WeComNotifier("ftp://nope")


class EmailAndLogTest(unittest.TestCase):
    def test_email_adapter_and_masking(self):
        captured = {}

        def send_text(subject, body):
            captured["subject"] = subject
            captured["body"] = body

        delivery = n.EmailNotifier("owner@example.com", send_text).send("[PulseWatch] down\nbody")
        self.assertTrue(delivery.ok)
        self.assertEqual(captured["subject"], "[PulseWatch] down")
        self.assertEqual(delivery.target_masked, "o***@example.com")

    def test_email_failure_is_captured(self):
        def send_text(subject, body):
            raise RuntimeError("smtp down")

        delivery = n.EmailNotifier("owner@example.com", send_text).send("x")
        self.assertFalse(delivery.ok)
        self.assertEqual(delivery.error, "RuntimeError")

    def test_log_notifier(self):
        lines = []
        self.assertTrue(n.LogNotifier(lines.append).send("hello").ok)
        self.assertEqual(lines, ["hello"])

    def test_registry_default_and_custom(self):
        registry = n.NotifierRegistry()
        self.assertEqual([item.channel for item in registry.get(1)], ["log"])
        custom = EmailNotifier = n.EmailNotifier("a@b.co", lambda s, b: None)
        registry.set(1, [custom])
        self.assertEqual(registry.get(1)[0].channel, "email")


class DispatchTest(unittest.TestCase):
    def setUp(self):
        self.store = db.Store()
        self.user = self.store.create_user("owner@example.com", now=BASE)
        self.engine = HeartbeatEngine(self.store)
        self.monitor = self.engine.create_monitor(
            self.user["id"], "backup", period_seconds=60, grace_seconds=0, now=BASE
        )

    def tearDown(self):
        self.store.close()

    def test_dispatch_persists_one_row_per_channel(self):
        events = self.engine.check(now=BASE + 61)
        self.assertEqual(len(events), 1)
        opener = FakeOpener(body='{"errcode":0}')
        mails = []
        channels = [
            n.WeComNotifier("https://qyapi.weixin.qq.com/hook?key=SECRET", opener=opener),
            n.EmailNotifier("owner@example.com", lambda s, b: mails.append((s, b))),
        ]
        deliveries = n.dispatch(self.store, events[0], channels, now=BASE + 61)
        self.assertEqual([d.channel for d in deliveries], ["wecom", "email"])
        self.assertTrue(all(d.ok for d in deliveries))
        rows = self.store.list_alerts(self.monitor["id"])
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["channel"] for row in rows}, {"wecom", "email"})
        self.assertTrue(all(row["ok"] == 1 for row in rows))
        self.assertNotIn("SECRET", str(rows))
        self.assertIn("[PulseWatch] 心跳丢失", mails[0][0])

    def test_failed_delivery_recorded(self):
        events = self.engine.check(now=BASE + 61)
        bad = n.WeComNotifier("https://qyapi.weixin.qq.com/hook?key=SECRET",
                              opener=FakeOpener(status=502, body=""))
        deliveries = n.dispatch(self.store, events[0], [bad], now=BASE + 61)
        self.assertFalse(deliveries[0].ok)
        row = self.store.list_alerts(self.monitor["id"])[0]
        self.assertEqual(row["ok"], 0)
        self.assertEqual(row["kind"], "down")


if __name__ == "__main__":
    unittest.main()
