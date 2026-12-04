"""Preuves de fichiers isolés : données fictives, aucune exécution modèle."""
import hashlib
import os
from unittest.mock import patch

from ai_studio import missions, isolated_evidence as evidence
from ai_studio.workspace_io import isolated_root
from test_core import Base


class IsolatedEvidenceTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Objectif documentaire fictif")
        missions.assign_pm(self.db, "objectif", self.oid)
        self.tid = self.db.add_task("Document", "atelier", objective_id=self.oid,
                                    created_by="chef_projet", execution_scope="isolated_document")
        self.assertIsNotNone(self.db.claim_task(self.tid, 0))
        self.root = isolated_root(self.tid)
        self.rel = self.root + "/note.md"
        self.path = self.cfg.workspace / self.rel
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(b"Document fictif")

    def capture(self, paths=None):
        return evidence.capture(self.cfg, self.db, self.tid, self.oid, [self.rel] if paths is None else paths)

    def verify(self, manifest):
        return evidence.verify(self.cfg, self.db, self.tid, self.oid, manifest)

    def done(self, outcome="completed"):
        self.db.set_task(self.tid, status="done", outcome=outcome)

    def test_exact_hash_size_and_identity(self):
        manifest = self.capture()
        self.assertEqual(manifest, {"version":1,"task_id":self.tid,"objective_id":self.oid,"attempt":1,
                         "files":[{"path":self.rel,"size":15,
                                   "sha256":hashlib.sha256(b"Document fictif").hexdigest()}]})
        self.done()
        self.assertEqual(self.verify(manifest),manifest["files"])
        self.assertEqual(self.db.task_cost(self.tid),0)

    def test_missing_empty_directory_and_unsupported_file_refused(self):
        for name in ("absent.md","vide.txt","dossier.md","archive.zip"):
            p=self.path.with_name(name)
            if name=="dossier.md":
                p.mkdir()
            elif name!="absent.md":
                p.write_bytes(b"" if name=="vide.txt" else b"Fictif")
            with self.assertRaises(ValueError):
                self.capture([self.root+"/"+name])

    def test_paths_reject_other_task_traversal_alias_and_duplicate(self):
        for paths in ([], [self.rel,self.rel], [self.rel,self.root+"/NOTE.MD"],
                      ["travaux-isoles/tache-9999/note.md"], [self.root+"/../note.md"],
                      [self.root+"/note.md:flux"], [self.root+"/CON.txt"],
                      [self.root+"/.ecriture-temp.md"], [self.root+"/note.md "],
                      [self.root+"//note.md"], [self.root+"\\note.md"]):
            with self.assertRaises(ValueError):
                self.capture(paths)

    def test_hardlink_rejected(self):
        alias=self.path.with_name("alias.md")
        os.link(self.path,alias)
        with self.assertRaisesRegex(ValueError,"alias"):
            self.capture()
        with self.assertRaisesRegex(ValueError,"alias"):
            self.capture([self.root+"/alias.md"])

    def test_changed_or_removed_content_detected(self):
        manifest=self.capture()
        self.done()
        self.path.write_bytes(b"Document modifie")
        with self.assertRaisesRegex(ValueError,"modifié"):
            self.verify(manifest)
        self.path.unlink()
        with self.assertRaises(ValueError):
            self.verify(manifest)

    def test_partial_wrong_attempt_or_wrong_objective_refused(self):
        manifest=self.capture()
        self.done("partial")
        with self.assertRaises(ValueError):
            self.verify(manifest)
        self.done()
        with self.assertRaises(ValueError):
            evidence.verify(self.cfg,self.db,self.tid,self.oid+1,manifest)
        self.db.set_task(self.tid,attempts=2)
        with self.assertRaisesRegex(ValueError,"périmé"):
            self.verify(manifest)
        with self.assertRaises(ValueError):
            self.capture()

    def test_file_and_total_limits(self):
        other=self.path.with_name("autre.txt")
        other.write_bytes(b"Autre fictif")
        with patch.object(evidence,"MAX_FILE_BYTES",10):
            with self.assertRaises(ValueError):
                self.capture()
        with patch.object(evidence,"MAX_TOTAL_BYTES",20):
            with self.assertRaises(ValueError):
                self.capture([self.rel,self.root+"/autre.txt"])
        self.assertEqual(len(self.capture([self.rel,self.root+"/autre.txt"])["files"]),2)

    def test_manifest_validation_rejects_bad_schema_and_hash(self):
        manifest=self.capture()
        self.done()
        for bad in ({**manifest,"version":True}, {**manifest,"attempt":"1"},
                    {**manifest,"files":[]}, {**manifest,"task_id":999},
                    {**manifest,"files":[{**manifest["files"][0],"sha256":"x"}]},
                    {**manifest,"files":[{**manifest["files"][0],"sha256":"0"*64}]}):
            with self.assertRaises(ValueError):
                self.verify(bad)

    def test_transactional_manifest_and_done_survive_reopen(self):
        from ai_studio.db import DB
        manifest=self.capture()
        evidence.finish_with_manifest(self.cfg,self.db,self.tid,self.oid,1,manifest,"Fictif",0)
        other=DB(self.cfg.db_path)
        try:
            self.assertEqual(other.task(self.tid)["outcome"],"completed")
            self.assertEqual(evidence.load_verified(self.cfg,other,self.tid,self.oid),manifest)
        finally:
            other.conn.close()

    def test_transaction_rolls_back_proof_if_terminal_write_fails(self):
        import sqlite3
        manifest=self.capture()
        self.db.run("CREATE TRIGGER fictive_terminal_failure BEFORE UPDATE OF status ON tasks "
                    "WHEN NEW.status='done' BEGIN SELECT RAISE(ABORT,'fictif'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            evidence.finish_with_manifest(self.cfg,self.db,self.tid,self.oid,1,manifest,"Fictif",0)
        self.assertEqual(self.db.task(self.tid)["status"],"running")
        self.assertIsNone(self.db.kv_get(evidence.manifest_key(self.tid,1)))
        self.assertFalse(self.db.conn.in_transaction)

    def test_manifest_changed_between_declaration_and_finish_refused(self):
        manifest=self.capture()
        self.path.write_bytes(b"Contenu modifie")
        with self.assertRaises(ValueError):
            evidence.finish_with_manifest(self.cfg,self.db,self.tid,self.oid,1,manifest,"Fictif",0)
        self.assertEqual(self.db.task(self.tid)["status"],"running")
        self.assertIsNone(self.db.kv_get(evidence.manifest_key(self.tid,1)))

    def test_partial_diagnostic_is_durable_and_not_a_proof(self):
        from ai_studio.db import DB
        self.assertTrue(evidence.finish_partial(self.db,self.tid,self.oid,1,"Brouillon",0,
                                                reason="explicit_partial"))
        other=DB(self.cfg.db_path)
        try:
            self.assertEqual(evidence.partial_diagnostic(other,self.tid,self.oid,1),
                             {"version":1,"task_id":self.tid,"objective_id":self.oid,
                              "attempt":1,"reason":"explicit_partial"})
            self.assertIsNone(other.kv_get(evidence.manifest_key(self.tid,1)))
            with self.assertRaises(ValueError):
                evidence.load_verified(self.cfg,other,self.tid,self.oid)
            self.assertFalse(evidence.finish_partial(other,self.tid,self.oid,1,"Autre",0,
                                                     reason="task_budget"))
            self.assertEqual(evidence.partial_diagnostic(other,self.tid,self.oid,1)["reason"],
                             "explicit_partial")
        finally:
            other.conn.close()

    def test_partial_diagnostic_failure_rolls_back_terminal_state(self):
        import sqlite3
        self.db.run("CREATE TRIGGER fictive_partial_failure BEFORE INSERT ON kv "
                    "WHEN NEW.k LIKE 'isolated_partial:v1:%' BEGIN SELECT RAISE(ABORT,'fictif'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            evidence.finish_partial(self.db,self.tid,self.oid,1,"Brouillon",0,reason="proof_invalid")
        self.assertEqual(self.db.task(self.tid)["status"],"running")
        self.assertIsNone(self.db.kv_get(evidence.partial_key(self.tid,1)))
        self.assertFalse(self.db.conn.in_transaction)

    def test_historical_partial_without_diagnostic_not_adopted(self):
        self.done("partial")
        self.assertIsNone(evidence.partial_diagnostic(self.db,self.tid,self.oid,1))
        self.assertIsNone(self.db.kv_get(evidence.partial_key(self.tid,1)))

    def test_windows_cross_stat_ctime_difference_is_not_a_content_change(self):
        from types import SimpleNamespace
        import stat
        values = dict(st_dev=7,st_ino=42,st_size=15,st_mtime_ns=100,
                      st_ctime_ns=10,st_birthtime_ns=10,st_nlink=1,st_mode=stat.S_IFREG)
        path_stat=SimpleNamespace(**values)
        fd_stat=SimpleNamespace(**{**values,"st_ctime_ns":20})
        self.assertTrue(evidence._same_opened(path_stat,fd_stat,windows=True))
        self.assertFalse(evidence._same_opened(path_stat,fd_stat,windows=False))
        for key,value in (("st_dev",8),("st_ino",43),("st_size",16),("st_mtime_ns",101),
                          ("st_birthtime_ns",11),("st_nlink",2),("st_mode",stat.S_IFDIR)):
            different=SimpleNamespace(**{**vars(fd_stat),key:value})
            self.assertFalse(evidence._same_opened(path_stat,different,windows=True),key)

    def test_descriptor_change_during_read_is_still_refused(self):
        from types import SimpleNamespace
        original=os.fstat
        calls=[]
        def changed(fd):
            s=original(fd)
            calls.append(fd)
            if len(calls)==1:
                return s
            return SimpleNamespace(st_dev=s.st_dev,st_ino=s.st_ino,st_size=s.st_size,
                                   st_mtime_ns=s.st_mtime_ns,st_ctime_ns=s.st_ctime_ns+1,
                                   st_nlink=s.st_nlink,st_mode=s.st_mode)
        with patch.object(evidence.os,"fstat",side_effect=changed):
            with self.assertRaisesRegex(ValueError,"pendant lecture"):
                evidence._file(self.cfg.workspace.resolve(),self.rel,evidence.MAX_FILE_BYTES)
        self.assertGreaterEqual(len(calls),2)
