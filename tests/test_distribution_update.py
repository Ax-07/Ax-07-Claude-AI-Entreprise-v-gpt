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

    def test_simulation_restart_rollback_and_replay(self):
        from ai_studio.distribution_update_simulation import run_simulation, BASE
        target = local_target()
        raw = WINDOWS if target.startswith("windows") else LINUX
        old = OLD_WINDOWS if target.startswith("windows") else OLD_LINUX
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "commandhq-update-simulation-cycle"
            first = run_simulation(root, "stage", target, "absent", raw, PAYLOAD)
            self.assertEqual(first["state"], "staged")
            self.assertEqual(first["current_sha256"], hashlib.sha256(BASE).hexdigest())
            self.assertEqual(run_simulation(root, "inspect", target), first)
            with self.assertRaises(ValueError):
                run_simulation(root, "resume", target, "0" * 64)
            committed = run_simulation(root, "resume", target, first["record_sha256"])
            self.assertEqual(committed["current_sha256"], hashlib.sha256(PAYLOAD).hexdigest())
            self.assertFalse(committed["applied"])
            rolled = run_simulation(root, "rollback", target, committed["record_sha256"])
            self.assertEqual(rolled["current_sha256"], first["current_sha256"])
            self.assertEqual(rolled["high_water"], 2)
            for candidate in (raw, old):
                with self.assertRaises(ValueError):
                    run_simulation(root, "stage", target, rolled["record_sha256"], candidate, PAYLOAD)
            self.assertEqual(run_simulation(root, "inspect", target), rolled)

    def test_simulation_interrupted_write_recovery(self):
        from ai_studio.distribution_update_simulation import run_simulation, JOURNAL, NEXT
        target = local_target()
        raw = WINDOWS if target.startswith("windows") else LINUX
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "commandhq-update-simulation-interrupt"
            first = run_simulation(root, "stage", target, "absent", raw, PAYLOAD)
            before = (root / JOURNAL).read_bytes()
            with patch("ai_studio.distribution_update_simulation.os.replace", side_effect=OSError("interruption")):
                with self.assertRaises(OSError):
                    run_simulation(root, "resume", target, first["record_sha256"])
            self.assertEqual((root / JOURNAL).read_bytes(), before)
            self.assertTrue((root / NEXT).exists())
            self.assertTrue(run_simulation(root, "inspect", target)["pending_recovery"])
            with self.assertRaises(ValueError):
                run_simulation(root, "resume", target, first["record_sha256"])
            result = run_simulation(root, "recover", target, first["record_sha256"])
            self.assertEqual(result["state"], "simulated_committed")
            self.assertFalse((root / NEXT).exists())
            self.assertFalse(result["installation_allowed"])

    def test_simulation_unknown_preimage_and_sandbox_preserved(self):
        from ai_studio.distribution_update_simulation import run_simulation, JOURNAL, NEXT
        target = local_target()
        raw = WINDOWS if target.startswith("windows") else LINUX
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "commandhq-update-simulation-unknown"
            root.mkdir(mode=0o700)
            witness = root / "studio.db"
            witness.write_bytes(b"unknown")
            with self.assertRaises((ValueError, OSError)):
                run_simulation(root, "stage", target, "absent", raw, PAYLOAD)
            self.assertEqual(witness.read_bytes(), b"unknown")
            self.assertEqual(list(root.iterdir()), [witness])
            root = root.with_name("commandhq-update-simulation-tamper")
            first = run_simulation(root, "stage", target, "absent", raw, PAYLOAD)
            old = (root / JOURNAL).read_bytes()
            record = json.loads(old)
            record["current"] = PAYLOAD.hex()
            changed = canonical(record)
            (root / JOURNAL).write_bytes(changed)
            with self.assertRaises(ValueError):
                run_simulation(root, "resume", target, first["record_sha256"])
            self.assertEqual((root / JOURNAL).read_bytes(), changed)
            (root / JOURNAL).write_bytes(old)
            (root / NEXT).write_bytes(b"partial")
            with self.assertRaises(ValueError):
                run_simulation(root, "recover", target, first["record_sha256"])
            self.assertEqual((root / NEXT).read_bytes(), b"partial")
            self.assertEqual((root / JOURNAL).read_bytes(), old)

    def test_target_after_environment_isolation(self):
        from ai_studio.distribution_runtime import isolated_environment
        expected = local_target()
        with patch.dict(os.environ, isolated_environment(os.environ), clear=True):
            self.assertEqual(local_target(), expected)

    def test_simulation_refuses_custom_profile_ancestors_before_creation(self):
        from ai_studio.distribution_runtime import MARKER, MARKER_DATA
        from ai_studio.distribution_update_simulation import run_simulation
        target = local_target()
        raw = WINDOWS if target.startswith("windows") else LINUX
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            for name, file, content in (("marked", MARKER, MARKER_DATA),
                                        ("legacy", "data/studio.db", b"inert legacy witness")):
                profile = base / name
                witness = profile / file
                witness.parent.mkdir(parents=True)
                witness.write_bytes(content)
                parent = profile / "subdirectory"
                parent.mkdir()
                sandbox = parent / "commandhq-update-simulation-nested"
                with self.assertRaises(ValueError):
                    run_simulation(sandbox, "stage", target, "absent", raw, PAYLOAD)
                self.assertFalse(sandbox.exists())
                self.assertEqual(list(parent.iterdir()), [])
                self.assertEqual(witness.read_bytes(), content)
