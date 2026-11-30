import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ai_studio.distribution_license import (
    LICENSE_FILE, MAX_LICENSE_BYTES, canonical, evaluate, read_status, crypto_versions,
)
from ai_studio.distribution_runtime import prepare_home, _regular
from distribution.packaging.license_fixture import ACTIVE, EXPIRED, FUTURE


class LicenseTests(unittest.TestCase):
    def assert_closed(self, result):
        self.assertEqual(result["effective_modules"], [])
        self.assertIs(result["commercial_activation"], False)
        self.assertIs(result["authorizations_granted"], False)
        self.assertIs(result["export_license_gate"], False)

    def test_real_signatures_and_exact_time_boundaries(self):
        self.assertTrue(crypto_versions()["license_crypto"])
        for raw in (ACTIVE, EXPIRED, FUTURE):
            p = json.loads(raw)["payload"]
            for instant, state in ((p["not_before"] - 1, "not_yet_valid"),
                                   (p["not_before"], "active_fixture"),
                                   (p["expires_at"] - 1, "active_fixture"),
                                   (p["expires_at"], "expired")):
                with self.subTest(edition=p["edition"], instant=instant):
                    result = evaluate(raw, instant)
                    self.assertEqual(result["state"], state)
                    self.assertEqual(result["edition"], p["edition"])
                    self.assertEqual(result["declared_modules"], p["modules"] if state == "active_fixture" else [])
                    self.assert_closed(result)

    def test_signature_tampering_and_schema_refusals(self):
        cases = []
        for field, value in (("license_id", "fixture-other"), ("edition", "demo-essential"),
                             ("modules", ["socle", "unreviewed"]), ("key_id", "other"),
                             ("kind", "production-license"), ("expires_at", 4070908801),
                             ("version", True), ("not_before", 1577836800.0),
                             ("authorizations_granted", True)):
            envelope = json.loads(ACTIVE)
            envelope["payload"][field] = value
            cases.append(canonical(envelope))
        envelope = json.loads(ACTIVE)
        envelope["signature"] = "0" + envelope["signature"][1:]
        cases.append(canonical(envelope))
        cases.extend([b"{}", b" ", ACTIVE + b" ", b"\xff", b"[" * 3000,
                      ACTIVE.replace(b'"version":1', b'"version":1,"version":1'),
                      b" " * (MAX_LICENSE_BYTES + 1)])
        for raw in cases:
            result = evaluate(raw, 1800000000)
            self.assertEqual(result["state"], "invalid")
            self.assert_closed(result)

    def test_unavailable_verifier_fails_closed(self):
        with patch.dict("sys.modules", {"cryptography.hazmat.primitives.asymmetric.ed25519": None}):
            result = evaluate(ACTIVE, 1800000000)
        self.assertEqual(result["state"], "unavailable")
        self.assert_closed(result)

    def test_file_missing_invalid_link_and_no_mutation(self):
        with tempfile.TemporaryDirectory(prefix="Licence fictive é ") as tmp:
            root = prepare_home(Path(tmp).resolve() / "data")
            path = root / LICENSE_FILE
            self.assertEqual(read_status(root, _regular)["state"], "missing")
            self.assertFalse(path.exists())
            path.write_bytes(b"invalid")
            before = path.read_bytes()
            self.assertEqual(read_status(root, _regular)["state"], "invalid")
            self.assertEqual(path.read_bytes(), before)
            other = root / "linked-fixture"
            os.link(path, other)
            self.assertEqual(read_status(root, _regular)["state"], "invalid")
            self.assertEqual(other.read_bytes(), before)

    def test_offline_fixture_cas_refusal_and_idempotence(self):
        from ai_studio.distribution_license import manage_fixture
        with tempfile.TemporaryDirectory(prefix="Cycle licence é ") as tmp:
            root = prepare_home(Path(tmp).resolve() / "data")
            path = root / LICENSE_FILE
            # This unit tests the function under the caller's lock contract.
            from ai_studio.distribution_runtime import instance_lock
            with instance_lock(root):
                initial = manage_fixture(root, _regular, "inspect")
                self.assertEqual(initial["record_sha256"], "absent")
                self.assertFalse(initial["changed"])
                result = manage_fixture(root, _regular, "install", "absent", EXPIRED)
                self.assertEqual(result["state"], "expired")
                self.assertTrue(result["changed"])
                self.assert_closed(result)
                digest = result["record_sha256"]
                stamp = path.stat().st_mtime_ns
                repeated = manage_fixture(root, _regular, "install", digest, EXPIRED)
                self.assertFalse(repeated["changed"])
                self.assertEqual(stamp, path.stat().st_mtime_ns)
                for expected, candidate in (("absent", ACTIVE), (digest, b"tampered")):
                    with self.assertRaises(ValueError):
                        manage_fixture(root, _regular, "install", expected, candidate)
                    self.assertEqual(path.read_bytes(), EXPIRED)
                renewed = manage_fixture(root, _regular, "install", digest, ACTIVE)
                self.assertEqual(renewed["state"], "active_fixture")
                self.assert_closed(renewed)
                with self.assertRaises(ValueError):
                    manage_fixture(root, _regular, "remove", digest)
                removed = manage_fixture(root, _regular, "remove", renewed["record_sha256"])
                self.assertEqual(removed["state"], "missing")
                self.assertFalse(path.exists())
                path.write_bytes(b"unknown")
                unknown = manage_fixture(root, _regular, "inspect")
                self.assertEqual(unknown["state"], "invalid")
                for action, candidate in (("install", ACTIVE), ("remove", None)):
                    with self.assertRaises(ValueError):
                        manage_fixture(root, _regular, action, unknown["record_sha256"], candidate)
                self.assertEqual(path.read_bytes(), b"unknown")
                self.assertEqual(list(root.glob(".license-fixture-*.tmp")), [])

    def test_signed_policy_rotation_revocation_and_rollback(self):
        from ai_studio.distribution_license import POLICY, verify_policy
        from distribution.packaging.license_fixture import OLD_POLICY, ROTATED, REVOKED
        from cryptography.exceptions import InvalidSignature
        self.assertEqual(verify_policy(OLD_POLICY, minimum=1)["preferred_key"], "fixture-v1")
        self.assertEqual(verify_policy(POLICY)["preferred_key"], "fixture-v2")
        with self.assertRaises(ValueError):
            verify_policy(OLD_POLICY)
        forged = json.loads(POLICY)
        forged["payload"]["revoked_ids"] = []
        with self.assertRaises(InvalidSignature):
            verify_policy(canonical(forged))
        for raw, state in ((ACTIVE, "active_fixture"), (ROTATED, "active_fixture"), (REVOKED, "revoked")):
            result = evaluate(raw, 1800000000)
            self.assertEqual(result["state"], state)
            self.assert_closed(result)
        with patch("ai_studio.distribution_license.POLICY", canonical(forged)):
            self.assertEqual(evaluate(ROTATED, 1800000000)["state"], "unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            root = prepare_home(Path(tmp).resolve() / "data")
            from ai_studio.distribution_license import manage_fixture
            with self.assertRaises(ValueError):
                manage_fixture(root, _regular, "install", "absent", REVOKED)
            self.assertFalse((root / LICENSE_FILE).exists())

    def test_clock_rollback_in_process_and_after_restart(self):
        from ai_studio.distribution_license import FixtureClock, CLOCK_FILE, manage_fixture
        with tempfile.TemporaryDirectory() as tmp:
            root = prepare_home(Path(tmp).resolve() / "data")
            wall, mono = [1800000000], [100.0]
            clock = FixtureClock(root, _regular, lambda: wall[0], lambda: mono[0])
            self.assertTrue(clock.checkpoint(force=True))
            (root / LICENSE_FILE).write_bytes(ACTIVE)
            self.assertEqual(read_status(root, _regular, clock)["state"], "active_fixture")
            wall[0] += 60
            mono[0] += 60
            self.assertTrue(clock.checkpoint())
            saved = (root / CLOCK_FILE).read_bytes()
            # Cumulative drift (small steps) must not reset the anchor.
            for _ in range(7):
                mono[0] += 1
                clock.check()
            self.assertFalse(clock.check())
            self.assertEqual(read_status(root, _regular, clock)["state"], "clock_untrusted")
            self.assert_closed(read_status(root, _regular, clock))
            wall[0] -= 60
            later = FixtureClock(root, _regular, lambda: wall[0], lambda: mono[0])
            self.assertFalse(later.checkpoint(force=True))
            self.assertEqual((root / CLOCK_FILE).read_bytes(), saved)
            before = (root / LICENSE_FILE).read_bytes()
            with self.assertRaises(ValueError):
                manage_fixture(root, _regular, "install", __import__("hashlib").sha256(before).hexdigest(),
                               EXPIRED, later)
            self.assertEqual((root / LICENSE_FILE).read_bytes(), before)

    def test_unknown_clock_record_retained_and_export_not_gated(self):
        from ai_studio.distribution_license import FixtureClock, CLOCK_FILE
        with tempfile.TemporaryDirectory() as tmp:
            root = prepare_home(Path(tmp).resolve() / "data")
            path = root / CLOCK_FILE
            path.write_bytes(b'{"version":99}')
            (root / LICENSE_FILE).write_bytes(ACTIVE)
            clock = FixtureClock(root, _regular)
            self.assertFalse(clock.checkpoint(force=True))
            result = read_status(root, _regular, clock)
            self.assertEqual(result["state"], "clock_untrusted")
            self.assert_closed(result)
            self.assertEqual(path.read_bytes(), b'{"version":99}')
