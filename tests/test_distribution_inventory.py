import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from distribution.packaging.verify_inventory import verify_tree, verify_entries, PREFIX


class DistributionInventoryTests(unittest.TestCase):
    def fixture(self):
        commit = "a" * 40
        data = b"fixture"
        sha = hashlib.sha256(data).hexdigest()
        files = {"path": "app.exe", "size": len(data), "sha256": sha}
        manifest = {"commit": commit, "kind": "development-not-for-production", "files": [files]}
        sbom = {"bomFormat": "CycloneDX", "metadata": {"component": {"version": commit}},
                "components": [{"bom-ref": "file:app.exe", "hashes": [{"alg": "SHA-256", "content": sha}]}]}
        entries = {PREFIX + "app.exe": data, "build-manifest.json": json.dumps(manifest).encode(),
                   "build-sbom.cdx.json": json.dumps(sbom).encode()}
        return commit, entries

    def test_inventory_and_tamper(self):
        commit, entries = self.fixture()
        self.assertEqual(verify_entries(list(entries), entries.__getitem__, commit), 1)
        entries[PREFIX + "app.exe"] = b"tampered"
        with self.assertRaises(ValueError):
            verify_entries(list(entries), entries.__getitem__, commit)

    def test_extra_missing_duplicate_paths(self):
        commit, entries = self.fixture()
        for paths in (list(entries) + ["extra"], list(entries)[1:],
                      list(entries) + [PREFIX + "APP.EXE"], list(entries) + ["../outside"]):
            with self.assertRaises(ValueError):
                verify_entries(paths, entries.__getitem__, commit)

    def test_wrong_commit_and_sbom(self):
        commit, entries = self.fixture()
        with self.assertRaises(ValueError):
            verify_entries(list(entries), entries.__getitem__, "b" * 40)
        doc = json.loads(entries["build-sbom.cdx.json"])
        doc["components"][0]["hashes"][0]["content"] = "0" * 64
        entries["build-sbom.cdx.json"] = json.dumps(doc).encode()
        with self.assertRaises(ValueError):
            verify_entries(list(entries), entries.__getitem__, commit)

    def test_tree(self):
        commit, entries = self.fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, data in entries.items():
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            self.assertEqual(verify_tree(root, commit), 1)
