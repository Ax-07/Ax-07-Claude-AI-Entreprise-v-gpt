"""B8 : conservation technique versionnée, recontrôle multibase, aucun droit."""
import hashlib
import time
import unittest
from contextlib import closing

from .recette_integration_b6 import NativeB6
from ai_studio import module_native_backup as native, module_witness as witness
from ai_studio.db import DB
from ai_studio.module_coordination import _open
from ai_studio.studio.creative_render_review import review
from ai_studio.studio.creative_review_history import remember,recheck,withdraw,PREFIX,verify_archived
from ai_studio.studio.models import StudioError
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.creative_transfer import reconcile_creative
from ai_studio.module_maintenance import CoordinationError
from ai_studio.multimedia.contracts import Conflict
from ai_studio.multimedia.source_authorization import revoke_source


class NativeB8(NativeB6):
    def test_b8_versioned_review_recheck_and_bundle(self):
        ref,asset,saved=self.draft("b8-proof")
        aid=asset["id"]
        args={"expected_revision":2,"profile":"draft","session":self.session,"confirmed":True}
        reference=review(self.cfg,self.store,self.db,self.repo,self.pid,**args)["reference"]
        evidence={aid:b"Fictional B8 test evidence, not a licence."}
        now=int(time.time())
        dossier={"reference":reference,"claims":[{"source":reference["sources"][0],
                   "scope":"local-render-review","evidence_sha256":hashlib.sha256(evidence[aid]).hexdigest(),
                   "valid_from":now-60,"valid_until":now+3600}]}
        def put(v):
            return remember(self.cfg,self.store,self.db,self.repo,self.pid,expected_version=v,
                            dossier=dossier,evidence=evidence,**args)
        def check(receipt,pieces=evidence):
            return recheck(self.cfg,self.store,self.db,self.repo,self.pid,
                           expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                           evidence=pieces,**args)
        first=put(0)
        self.assertEqual(first["version"],1)
        key,first_raw=self.db.conn.execute("SELECT k,v FROM kv WHERE k GLOB ?",(PREFIX+"*",)).fetchone()
        first_seal=witness._read(witness.location(self.cfg.db_path))
        self.assertIsNotNone(first_seal)
        witness.check(self.cfg.db_path,self.db.conn)
        self.assertTrue(check(first)["technical_evidence_verified"])
        self.assertFalse(check(first)["render_allowed"])
        with self.assertRaises((Conflict,StudioError)):put(0)
        with self.assertRaises(StudioError):check(first,{aid:b"changed"})
        second=put(1)
        self.assertEqual(second["version"],2)
        self.assertNotEqual(first["entry_sha256"],second["entry_sha256"])
        with self.assertRaises(StudioError):check(first)
        self.assertFalse(check(second)["rights_granted"])
        raw=self.db.conn.execute("SELECT v FROM kv WHERE k GLOB ?",(PREFIX+"*",)).fetchone()[0]
        self.assertNotIn(evidence[aid].decode(),raw)
        self.assertNotEqual(first_seal,witness._read(witness.location(self.cfg.db_path)))
        witness.check(self.cfg.db_path,self.db.conn)
        # Altérations uniquement sur la base de fixture. Une ancienne chaîne
        # valide et une suppression complète doivent être refusées par le
        # véritable port de recontrôle, pas seulement par son CAS.
        for candidate in (first_raw,None):
            if candidate is None:
                self.db.conn.execute("DELETE FROM kv WHERE k=?",(key,))
            else:
                self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(candidate,key))
            self.db.conn.commit()
            try:
                with self.assertRaises(witness.WitnessError):check(second)
            finally:
                self.db.conn.execute("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)",(key,raw))
                self.db.conn.commit()
        self.assertTrue(check(second)["technical_evidence_verified"])
        self.assertEqual(self.store.get(self.pid),saved)
        with self.assertRaises(StudioError):Queue(self.store).enqueue(self.pid,2,"draft")
        self.db.conn.close()
        try:
            root,digest=native.capture(self.cfg,"b8-proof")
            manifest=native.verify(self.cfg,"b8-proof",digest)
            self.assertIn("studio-arrangement",manifest["stores"])
            self.assertIn("multimedia",manifest["stores"])
            with closing(_open(root/"common"/"studio.db")) as conn:
                self.assertEqual(conn.execute("SELECT v FROM kv WHERE k GLOB ?",(PREFIX+"*",)).fetchone()[0],raw)
                with self.assertRaises(StudioError):verify_archived(conn,None)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertTrue(check(second)["technical_evidence_verified"])
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        with self.assertRaises((Conflict,StudioError)):check(second)
        withdrawn=withdraw(self.cfg,self.db,self.pid,profile="draft",expected_version=2,
                            entry_sha256=second["entry_sha256"],session=self.session,confirmed=True)
        self.assertEqual((withdrawn["version"],withdrawn["state"]),(3,"withdrawn"))
        self.assertFalse(withdrawn["render_allowed"])
        witness.check(self.cfg.db_path,self.db.conn)
        restricted_raw=self.db.conn.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()[0]
        # Une restauration de la chaîne pré-retrait ne rétablit pas le droit.
        self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(raw,key))
        self.db.conn.commit()
        try:
            with self.assertRaises(witness.WitnessError):check(second)
        finally:
            self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(restricted_raw,key))
            self.db.conn.commit()
        witness.check(self.cfg.db_path,self.db.conn)
        with self.assertRaises((Conflict,StudioError)):check(withdrawn)
        with self.assertRaises(StudioError):Queue(self.store).enqueue(self.pid,2,"draft")
        reconcile_creative(self.cfg,self.store,self.db,aid,expected_version=1,
                           session=self.session,confirmed=True)
        self.db.conn.close()
        try:
            _,later_digest=native.capture(self.cfg,"b8-withdrawn")
            native.verify(self.cfg,"b8-withdrawn",later_digest)
            with self.assertRaisesRegex(CoordinationError,"Historique commun divergent"):
                native.restore_missing(self.cfg,"b8-proof",digest,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)


if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([NativeB8("test_b8_versioned_review_recheck_and_bundle")]))
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
