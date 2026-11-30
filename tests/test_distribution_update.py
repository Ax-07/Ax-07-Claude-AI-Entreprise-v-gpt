import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_studio.distribution_runtime import _check_path, _regular
from ai_studio.distribution_update import verify_update, read_local, local_target, MAX_MANIFEST, MAX_PAYLOAD
from ai_studio.distribution_license import canonical
from distribution.packaging.update_fixture import LINUX, WINDOWS, OLD_LINUX, OLD_WINDOWS, PAYLOAD


class UpdateTests(unittest.TestCase):
    def test_signed_fixture_targets_and_no_authorization(self):
        for raw, target in ((LINUX, "linux-x86_64"), (WINDOWS, "windows-x86_64")):
            result = verify_update(raw, PAYLOAD, target, 1800000000)
            self.assertEqual(result["state"], "verified_fixture")
            self.assertEqual(result["sequence"], 2)
            self.assertEqual(result["payload_sha256"], hashlib.sha256(PAYLOAD).hexdigest())
            for key in ("installation_allowed", "applied", "network_used", "authorizations_granted"):
                self.assertIs(result[key], False)

    def test_old_signed_wrong_target_and_time_boundaries(self):
        for raw, target in ((OLD_LINUX, "linux-x86_64"), (OLD_WINDOWS, "windows-x86_64"),
                            (LINUX, "windows-x86_64"), (WINDOWS, "linux-x86_64")):
            with self.assertRaises(ValueError):
                verify_update(raw, PAYLOAD, target, 1800000000)
        for instant in (1577836799, 4070908800, True):
            with self.assertRaises(ValueError):
                verify_update(LINUX, PAYLOAD, "linux-x86_64", instant)
        for instant in (1577836800, 4070908799):
            self.assertEqual(verify_update(LINUX, PAYLOAD, "linux-x86_64", instant)["state"], "verified_fixture")

    def test_tampering_schema_size_and_cross_domain(self):
        bad = [b"{}", LINUX + b"\n", b"\xff", b" " * (MAX_MANIFEST + 1),
               LINUX.replace(b'"version":1', b'"version":1,"version":1')]
        for field, value in (("sequence", 3), ("channel", "production"), ("target", "windows-x86_64"),
                             ("payload_kind", "executable"), ("version", True),
                             ("payload_size", 74.0), ("url", "https://example.invalid")):
            env = json.loads(LINUX)
            env["payload"][field] = value
            bad.append(canonical(env))
        from distribution.packaging.license_fixture import ACTIVE
        bad.append(ACTIVE)
        for raw in bad:
            with self.assertRaises(ValueError):
                verify_update(raw, PAYLOAD, "linux-x86_64", 1800000000)
        for body in (b"", PAYLOAD + b"x", b"x" + PAYLOAD[1:], b"x" * (MAX_PAYLOAD + 1)):
            with self.assertRaises(ValueError):
                verify_update(LINUX, body, "linux-x86_64", 1800000000)

    def test_verifier_unavailable_and_linked_input(self):
        with patch.dict("sys.modules", {"cryptography.hazmat.primitives.asymmetric.ed25519": None}):
            with self.assertRaises(ValueError):
                verify_update(LINUX, PAYLOAD, "linux-x86_64", 1800000000)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "manifest.json"
            path.write_bytes(LINUX)
            self.assertEqual(read_local(path, MAX_MANIFEST, _check_path, _regular), LINUX)
            link = path.with_name("linked.json")
            os.link(path, link)
            with self.assertRaises(ValueError):
                read_local(link, MAX_MANIFEST, _check_path, _regular)
            self.assertEqual(path.read_bytes(), LINUX)

    def test_cli_offline_no_profile_or_mutation(self):
        with tempfile.TemporaryDirectory(prefix="update fixture é ") as tmp:
            root = Path(tmp).resolve()
            manifest, payload = root / "manifest.json", root / "payload.txt"
            raw = WINDOWS if local_target().startswith("windows") else LINUX
            manifest.write_bytes(raw)
            payload.write_bytes(PAYLOAD)
            cmd = [sys.executable, "-m", "ai_studio.distribution_runtime", "--update-check",
                   str(manifest), "--update-payload", str(payload)]
            def run(extra=()):
                return subprocess.run(cmd + list(extra), capture_output=True, timeout=30)
            result = run()
            self.assertEqual(result.returncode, 0)
            self.assertIs(json.loads(result.stdout)["installation_allowed"], False)
            self.assertNotEqual(run(["--data-dir", str(root / "forbidden")]).returncode, 0)
            self.assertNotEqual(run(["--license-action", "inspect"]).returncode, 0)
            self.assertEqual({p.name for p in root.iterdir()}, {"manifest.json", "payload.txt"})
            self.assertEqual(manifest.read_bytes(), raw)
            self.assertEqual(payload.read_bytes(), PAYLOAD)
