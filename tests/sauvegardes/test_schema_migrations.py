"""R09 : bases temporaires fictives, aucune configuration métier ni appel externe."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio import local_ai as ai, schema_migrations as schema
from ai_studio.db import DB, SCHEMA


class SchemaMigrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "studio.db"
        self.cfg = SimpleNamespace(data_dir=self.root)

    def open_db(self):
        db = DB(self.path)
        self.addCleanup(db.conn.close)
        return db

    def raw(self, path=None):
        con = sqlite3.connect(path or self.path)
        self.addCleanup(con.close)
        return con

    def child(self, code, *args):
        return subprocess.Popen([sys.executable, "-c", code, *map(str, args)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_studio_migrates_legacy_once_and_preserves_history(self):
        con = self.raw()
        con.executescript(SCHEMA)
        con.execute("INSERT INTO tasks(title,agent,created_at,updated_at) VALUES ('fictif','pdg','2025','2025')")
        con.execute("INSERT INTO sales(id,created_at,amount,currency,task_id,recorded_at) VALUES ('demo','2025',10,'EUR',1,'2025')")
        con.execute("INSERT INTO chat(role,text,created_at) VALUES ('owner','fictif','2025')")
        con.commit()
        con.close()
        db = self.open_db()
        self.assertEqual(schema.check_version(db.conn, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
        self.assertEqual(db.one("SELECT stage,project_manager FROM sales")[:], ("a_livrer","chef_projet"))
        self.assertEqual(db.one("SELECT title,order_ref,activity FROM tasks")[:], ("fictif",1,"services"))
        self.assertEqual(db.one("SELECT text,thread_id FROM chat")[:], ("fictif",1))
        db.run("UPDATE tasks SET activity=NULL WHERE id=1")
        db.conn.close()
        with patch.object(DB, "_baseline_r09", side_effect=AssertionError("rejeu interdit")):
            db = self.open_db()
        self.assertIsNone(db.one("SELECT activity FROM tasks")[0])
        self.assertEqual(db.one("SELECT COUNT(*) FROM _hq_schema_migrations")[0], len(schema.STUDIO_MIGRATIONS))

    def test_individual_scope_backfills_only_proven_historical_creations(self):
        con = self.raw()
        con.executescript(SCHEMA)
        for title in ("Ancienne tâche individuelle", "Tâche ordinaire"):
            con.execute("INSERT INTO tasks(title,agent,created_at,updated_at) VALUES (?,'data','2025','2025')", (title,))
        con.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES "
                    "('2025','proprietaire','task','Tâche textuelle #1 créée',1)")
        con.commit()
        con.close()
        db = self.open_db()
        self.assertEqual([tuple(r) for r in db.q("SELECT id,selected_text_only FROM tasks ORDER BY id")], [(1,1),(2,0)])
        self.assertEqual([r["id"] for r in db.next_tasks(10)], [2])
        self.assertIsNone(db.claim_task(1, 0))
        with self.assertRaises(sqlite3.IntegrityError):
            db.set_task(1, selected_text_only=0)
        db.conn.rollback()
        self.assertEqual(db.task(1)["selected_text_only"], 1)

    def test_engine_migrates_legacy_once_and_keeps_states(self):
        path = ai.root(self.cfg) / "engine.sqlite"
        con = self.raw(path)
        con.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,state TEXT NOT NULL,payload TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL,progress INTEGER NOT NULL DEFAULT 0,message TEXT NOT NULL DEFAULT '',gpu TEXT,worker_pid INTEGER)")
        con.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES ('generate','running','{}',1,1)")
        con.commit()
        con.close()
        with ai.store(self.cfg) as db:
            self.assertEqual(schema.check_version(db, schema.ENGINE_MIGRATIONS), 1)
            self.assertEqual(db.execute("SELECT id,state,claim_token,child_started FROM jobs").fetchone()[:], (1,"running",None,0))
        with patch.object(ai, "_baseline_r09", side_effect=AssertionError("rejeu interdit")):
            with ai.store(self.cfg) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM _hq_schema_migrations").fetchone()[0], 1)

    def test_future_versions_fail_closed_in_both_stores(self):
        engine = ai.root(self.cfg) / "engine.sqlite"
        for path in (self.path, engine):
            con = self.raw(path)
            con.execute("CREATE TABLE marker(value TEXT)")
            con.execute("INSERT INTO marker VALUES ('intact')")
            con.execute("PRAGMA user_version=99")
            con.commit()
            con.close()
        with self.assertRaises(schema.SchemaError):
            DB(self.path)
        with self.assertRaises(schema.SchemaError):
            with ai.store(self.cfg):
                self.fail("ouverture future")
        for path in (self.path, engine):
            con = self.raw(path)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 99)
            self.assertEqual(con.execute("SELECT value FROM marker").fetchone()[0], "intact")
            self.assertEqual(con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [("marker",)])

    def test_wrong_registry_refuses_open(self):
        db = self.open_db()
        db.run("UPDATE _hq_schema_migrations SET name='engine-baseline-r09' WHERE version=1")
        db.conn.close()
        with self.assertRaises(schema.SchemaError):
            DB(self.path)

    def test_incomplete_registry_refuses_open_in_both_stores(self):
        for path, names in ((self.path, schema.STUDIO_MIGRATIONS),
                            (ai.root(self.cfg) / "engine.sqlite", schema.ENGINE_MIGRATIONS)):
            con = self.raw(path)
            con.execute("CREATE TABLE _hq_schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL)")
            con.execute("INSERT INTO _hq_schema_migrations VALUES (1,?)", (names[0],))
            con.execute("PRAGMA user_version=1")
            con.commit()
            with self.assertRaises(schema.SchemaError):
                schema.check_version(con, names)
            con.close()
        with self.assertRaises(schema.SchemaError):
            DB(self.path)
        with self.assertRaises(schema.SchemaError):
            with ai.store(self.cfg):
                self.fail("registre incomplet accepté")

    def test_exception_rolls_back_ddl_data_and_registry(self):
        con = self.raw()
        con.execute("CREATE TABLE marker(value TEXT)")
        con.execute("INSERT INTO marker VALUES ('avant')")
        con.commit()
        def bad(c):
            schema.execute_script(c, "ALTER TABLE marker ADD COLUMN extra TEXT;\nUPDATE marker SET value='apres';")
            raise RuntimeError("panne fictive")
        with self.assertRaises(RuntimeError):
            schema.migrate(con, ("test",), (bad,))
        self.assertEqual(schema.check_version(con, ("test",)), 0)
        self.assertEqual(con.execute("SELECT * FROM marker").fetchall(), [("avant",)])
        schema.migrate(con, ("test",), (lambda c: c.execute("ALTER TABLE marker ADD COLUMN extra TEXT"),))
        self.assertEqual(schema.check_version(con, ("test",)), 1)

    def test_abrupt_exit_rolls_back_real_studio_migration(self):
        con = self.raw()
        con.executescript(SCHEMA)
        con.execute("INSERT INTO chat(role,text,created_at) VALUES ('owner','intact','2025')")
        con.commit()
        con.close()
        code = """
import os,sys
from ai_studio.db import DB
original=DB._baseline_r09
def crash(self,conn):
    original(self,conn)
    os._exit(37)
DB._baseline_r09=crash
DB(sys.argv[1])
"""
        proc = self.child(code, self.path)
        out, err = proc.communicate(timeout=45)
        self.assertEqual(proc.returncode, 37, err)
        con = self.raw()
        self.assertEqual(schema.check_version(con, schema.STUDIO_MIGRATIONS), 0)
        self.assertNotIn("thread_id", [r[1] for r in con.execute("PRAGMA table_info(chat)")])
        self.assertEqual(con.execute("SELECT text FROM chat").fetchone()[0], "intact")
        con.close()
        db = self.open_db()
        self.assertEqual(db.one("SELECT text,thread_id FROM chat")[:], ("intact",1))

    def test_abrupt_exit_rolls_back_real_engine_migration(self):
        code = """
import os,sys
from pathlib import Path
from types import SimpleNamespace
from ai_studio import local_ai as ai
original=ai._baseline_r09
def crash(conn):
    original(conn)
    os._exit(38)
ai._baseline_r09=crash
with ai.store(SimpleNamespace(data_dir=Path(sys.argv[1]))):
    pass
"""
        proc = self.child(code, self.root)
        out, err = proc.communicate(timeout=45)
        self.assertEqual(proc.returncode, 38, err)
        con = self.raw(ai.root(self.cfg)/"engine.sqlite")
        self.assertEqual(schema.check_version(con, schema.ENGINE_MIGRATIONS), 0)
        self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE name='jobs'").fetchone())
        con.close()
        with ai.store(self.cfg) as db:
            self.assertEqual(schema.check_version(db, schema.ENGINE_MIGRATIONS), 1)

    def test_two_processes_migrate_each_database_once(self):
        code = """
import sys,time
from pathlib import Path
from types import SimpleNamespace
from ai_studio.db import DB
from ai_studio import local_ai as ai
root=Path(sys.argv[1])
deadline=time.monotonic()+30
while not (root/'go').exists():
    if time.monotonic()>deadline: sys.exit(4)
    time.sleep(.02)
db=DB(root/'studio.db')
db.conn.close()
with ai.store(SimpleNamespace(data_dir=root)) as conn:
    pass
"""
        procs = [self.child(code, self.root) for _ in range(2)]
        try:
            (self.root/"go").touch()
            for proc in procs:
                out, err = proc.communicate(timeout=90)
                self.assertEqual(proc.returncode, 0, err)
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        for path, names in ((self.path, schema.STUDIO_MIGRATIONS),
                            (ai.root(self.cfg)/"engine.sqlite", schema.ENGINE_MIGRATIONS)):
            con = self.raw(path)
            self.assertEqual(schema.check_version(con, names), len(names))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM _hq_schema_migrations").fetchone()[0], len(names))

    def test_sqlite_backup_retains_version_and_old_backup_stays_unmodified(self):
        db = self.open_db()
        db.add_task("fictif","pdg")
        copy = self.root/"copy.db"
        con = self.raw(copy)
        db.conn.backup(con)
        self.assertEqual(schema.check_version(con, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
        self.assertEqual(con.execute("SELECT title FROM tasks").fetchone()[0], "fictif")
        legacy = self.root/"legacy.db"
        old = self.raw(legacy)
        old.execute("CREATE TABLE marker(value TEXT)")
        old.commit()
        old.close()
        before = legacy.read_bytes()
        uri = legacy.resolve().as_uri() + "?mode=ro&immutable=1"
        ro = sqlite3.connect(uri, uri=True)
        try:
            self.assertEqual(schema.check_version(ro, schema.STUDIO_MIGRATIONS), 0)
        finally:
            ro.close()
        self.assertEqual(legacy.read_bytes(), before)
