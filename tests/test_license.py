import os
import unittest
from unittest import mock

from pulsewatch import license as lic

SIGNING_MATERIAL = "-".join(["unit", "level", "signing", "material"])
BASE = 1_700_000_000


class LicenseTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {lic.SECRET_ENV: SIGNING_MATERIAL})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_issue_and_validate_roundtrip(self):
        key = lic.issue_key("Owner@Example.com", days=30, now=BASE)
        self.assertTrue(key.startswith("pw1."))
        self.assertEqual(len(key.split(".")), 3)
        info = lic.validate_key(key, now=BASE + 100)
        self.assertTrue(info.valid, info.reason)
        self.assertEqual(info.plan, "pro")
        self.assertEqual(info.email, "owner@example.com")
        self.assertEqual(info.issued_ts, BASE)
        self.assertEqual(info.expires_ts, BASE + 30 * 86400)

    def test_default_days_is_one_year(self):
        key = lic.issue_key("a@b.co", now=BASE)
        info = lic.validate_key(key, now=BASE)
        self.assertEqual(info.expires_ts, BASE + 365 * 86400)

    def test_expired_key_rejected(self):
        key = lic.issue_key("a@b.co", days=1, now=BASE)
        info = lic.validate_key(key, now=BASE + 86400)
        self.assertFalse(info.valid)
        self.assertEqual(info.reason, "expired")
        self.assertEqual(info.email, "a@b.co")

    def test_tampered_signature_rejected(self):
        key = lic.issue_key("a@b.co", now=BASE)
        prefix, payload, signature = key.split(".")
        forged = f"{prefix}.{payload}.{'A' * len(signature)}"
        self.assertEqual(lic.validate_key(forged, now=BASE).reason, "bad_signature")

    def test_swapped_payload_rejected(self):
        first = lic.issue_key("a@b.co", now=BASE).split(".")
        second = lic.issue_key("c@d.co", now=BASE).split(".")
        forged = f"pw1.{second[1]}.{first[2]}"
        self.assertFalse(lic.validate_key(forged, now=BASE).valid)

    def test_secret_required_to_issue(self):
        with mock.patch.dict(os.environ, {lic.SECRET_ENV: ""}):
            with self.assertRaises(lic.LicenseConfigError):
                lic.issue_key("a@b.co")

    def test_missing_secret_fails_closed(self):
        key = lic.issue_key("a@b.co", now=BASE)
        with mock.patch.dict(os.environ, {lic.SECRET_ENV: ""}):
            info = lic.validate_key(key, now=BASE)
        self.assertFalse(info.valid)
        self.assertEqual(info.reason, "license_secret_unconfigured")

    def test_malformed_keys(self):
        for bad in ("", "nope", "pw1.onlytwo", "pw2.abc.def", "pw1..", "pw1.!!!.???"):
            self.assertFalse(lic.validate_key(bad, now=BASE).valid, bad)

    def test_secret_not_embedded_in_key(self):
        key = lic.issue_key("a@b.co", now=BASE)
        self.assertNotIn(SIGNING_MATERIAL, key)
        self.assertNotIn("test-secret", key)

    def test_fingerprint_is_stable_and_truncated(self):
        key = lic.issue_key("a@b.co", now=BASE)
        first = lic.fingerprint(key)
        self.assertEqual(first, lic.fingerprint(key))
        self.assertEqual(len(first), 32)
        self.assertNotEqual(first, lic.fingerprint(key + "x"))
        self.assertNotIn(key, first)

    def test_email_match_enforced(self):
        lic.ensure_email_match("A@B.co", "a@b.co")
        with self.assertRaises(ValueError):
            lic.ensure_email_match("a@b.co", "other@b.co")

    def test_cli_check_exit_codes(self):
        key = lic.issue_key("a@b.co", days=3650, now=BASE)
        with mock.patch("sys.stdout"):
            self.assertEqual(lic._main(["check", key]), 0)
            self.assertEqual(lic._main(["check", "bad"]), 1)


if __name__ == "__main__":
    unittest.main()
