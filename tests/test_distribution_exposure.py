import sqlite3
import tempfile
import unittest
from pathlib import Path
from ai_studio.distribution_db import initialize_fixture, verify_fixture, QueryDB, receipt_path
from ai_studio.distribution_network import enforce_local_socket


class DistributionExposureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "studio.db"

    def test_sealed_fixture_reopens_and_never_mutates(self):
        initialize_fixture(self.path)
        before = self.path.read_bytes()
        initialize_fixture(self.path)
        db = QueryDB(self.path)
        try:
            self.assertEqual(db.one("SELECT count(*) FROM tasks")[0], 0)
            for sql in ("CREATE TABLE extra(x)", "DELETE FROM tasks",
                        "ATTACH DATABASE ':memory:' AS other", "PRAGMA query_only=OFF",
                        "SELECT load_extension('fixture')",
                        "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM n WHERE x<3) SELECT * FROM n"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                    db.conn.execute(sql).fetchall()
        finally:
            db.conn.close()
        self.assertEqual(self.path.read_bytes(), before)

    def test_unsealed_and_modified_db_are_not_adopted(self):
        self.path.write_bytes(b"fixture not SQLite")
        with self.assertRaises(ValueError):
            initialize_fixture(self.path)
        self.assertEqual(self.path.read_bytes(), b"fixture not SQLite")
        self.path.unlink()
        initialize_fixture(self.path)
        receipt = receipt_path(self.path).read_bytes()
        with self.path.open("ab") as f:
            f.write(b"changed")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            QueryDB(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(receipt_path(self.path).read_bytes(), receipt)

    def test_sidecar_is_refused_without_parsing_or_deleting(self):
        initialize_fixture(self.path)
        wal = self.path.with_name("studio.db-wal")
        wal.write_bytes(b"synthetic untrusted WAL")
        with self.assertRaises(ValueError):
            verify_fixture(self.path)
        self.assertEqual(wal.read_bytes(), b"synthetic untrusted WAL")

    def test_socket_policy_denies_nonlocal_without_network(self):
        for event, args in (
            ("socket.connect", (None, ("192.0.2.1", 443))),
            ("socket.bind", (None, ("0.0.0.0", 0))),
            ("socket.getaddrinfo", ("example.invalid", 443, 0, 0, 0)),
            ("socket.sendto", (None, ("192.0.2.1", 53))),
        ):
            with self.subTest(event=event), self.assertRaises(PermissionError):
                enforce_local_socket(event, args)
        enforce_local_socket("socket.connect", (None, ("127.0.0.1", 8765)))
        enforce_local_socket("socket.getaddrinfo", ("localhost", 8765))
