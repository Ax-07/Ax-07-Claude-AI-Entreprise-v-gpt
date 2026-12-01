"""B8 : conservation technique versionnée, recontrôle multibase, aucun droit."""
import hashlib
import json
import os
from pathlib import Path
import io
import struct
import shutil
import subprocess
import time
import unittest
from unittest.mock import patch
from contextlib import closing

from .recette_integration_b6 import NativeB6
from ai_studio import backup, module_native_backup as native, module_witness as witness
from ai_studio.db import DB
from ai_studio.module_coordination import _open
from ai_studio.studio.creative_render_review import review
from ai_studio.studio.creative_review_history import remember,recheck,rotate_retention,recovery_diagnostic,withdraw,retention_restriction,known_copy_inventory,_inventory_zip,PREFIX,verify_archived,verify_vault_inventory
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
        # Clé aléatoire de fixture, jamais stockée dans le profil ou le ZIP.
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        crypto_key=AESGCM.generate_key(bit_length=256)
        def put(v,**kw):
            return remember(self.cfg,self.store,self.db,self.repo,self.pid,expected_version=v,
                            dossier=dossier,evidence=evidence,**args,**kw)
        def check(receipt,pieces=evidence,**kw):
            if receipt["version"]==2:
                return recheck(self.cfg,self.store,self.db,self.repo,self.pid,
                               expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                               **args,**dict({"retention_key":crypto_key},**kw))
            return recheck(self.cfg,self.store,self.db,self.repo,self.pid,
                           expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                           evidence=pieces,**args,**kw)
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
        with self.assertRaises(StudioError):put(1,retention_key=crypto_key,retain_until=now-1)
        with self.assertRaises(StudioError):put(1,retention_key=b"short",retain_until=now+1800)
        second=put(1,retention_key=crypto_key,retain_until=now+1800)
        self.assertEqual(second["version"],2)
        self.assertNotEqual(first["entry_sha256"],second["entry_sha256"])
        with self.assertRaises(StudioError):check(first)
        self.assertFalse(check(second)["rights_granted"])
        raw=self.db.conn.execute("SELECT v FROM kv WHERE k GLOB ?",(PREFIX+"*",)).fetchone()[0]
        self.assertNotIn(evidence[aid].decode(),raw)
        retained=json.loads(raw)["entries"][-1]["retention"]
        cipher_path=backup._vault(self.cfg)/"creative-review-v1"/(retained["id"]+".enc")
        cipher=cipher_path.read_bytes()
        self.assertEqual(hashlib.sha256(cipher).hexdigest(),retained["sha256"])
        self.assertNotIn(evidence[aid],cipher)
        self.assertNotIn(crypto_key,cipher)
        # Contrôle négatif réel de permissions sur la fixture uniquement.
        if os.name=="nt":
            tool=Path(os.environ["SystemRoot"])/"System32"/"icacls.exe"
            subprocess.run([str(tool),str(cipher_path),"/grant","*S-1-5-32-545:(R)"],
                           capture_output=True,timeout=15,check=True)
            try:
                with self.assertRaises((StudioError,ValueError)):check(second)
            finally:
                subprocess.run([str(tool),str(cipher_path),"/remove:g","*S-1-5-32-545"],
                               capture_output=True,timeout=15,check=True)
        else:
            mode=cipher_path.stat().st_mode & 0o777
            cipher_path.chmod(0o644)
            try:
                with self.assertRaises(StudioError):check(second)
            finally:
                cipher_path.chmod(mode)
        self.assertEqual(cipher_path.read_bytes(),cipher)
        for invalid in (None,AESGCM.generate_key(bit_length=256)):
            with self.assertRaises(StudioError):check(second,retention_key=invalid)
        with self.assertRaises(StudioError):check(second,evidence=evidence)
        with self.assertRaises(StudioError):put(2)
        with patch("ai_studio.studio.creative_review_history.time.time",return_value=now+1800):
            with self.assertRaises(StudioError):check(second)
        cipher_path.write_bytes(cipher[:-1]+bytes([cipher[-1]^1]))
        try:
            with self.assertRaises(StudioError):check(second)
        finally:
            cipher_path.write_bytes(cipher)
        orphan=cipher_path.with_name("orphan.enc")
        cipher_path.rename(orphan)
        try:
            with self.assertRaises(StudioError):check(second)
        finally:
            orphan.rename(cipher_path)
        self.assertTrue(check(second)["technical_evidence_verified"])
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
                inventory=backup._zip_inventory(root/"common"/"pieces_validees.zip")
                verify_vault_inventory(conn,inventory)
                self.assertEqual(inventory["creative-review-v1/"+cipher_path.name],retained["sha256"])
                with self.assertRaises(StudioError):verify_vault_inventory(conn,{})
                import zipfile
                with zipfile.ZipFile(root/"common"/"pieces_validees.zip") as z:
                    self.assertEqual(z.read("creative-review-v1/"+cipher_path.name),cipher)
                with self.assertRaises(StudioError):verify_archived(conn,None)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertTrue(check(second)["technical_evidence_verified"])
        primary,recovery,next_primary,next_recovery=(AESGCM.generate_key(bit_length=256) for _ in range(4))
        def rotate(receipt,old,new,alternate,*,recover=False):
            return rotate_retention(self.cfg,self.store,self.db,self.repo,self.pid,
                  expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                  old_key=old,new_key=new,new_recovery_key=alternate,use_recovery=recover,**args)
        def retained_check(receipt,key,*,recover=False):
            return recheck(self.cfg,self.store,self.db,self.repo,self.pid,
                  expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                  retention_key=key,use_recovery=recover,**args)
        with self.assertRaises(StudioError):rotate(second,crypto_key,primary,primary)
        with self.assertRaises(StudioError):rotate(second,crypto_key,crypto_key,recovery)
        with self.assertRaises(StudioError):rotate(second,next_primary,primary,recovery)
        third=rotate(second,crypto_key,primary,recovery)
        self.assertEqual(third["version"],3)
        self.assertTrue(retained_check(third,primary)["technical_evidence_verified"])
        self.assertFalse(retained_check(third,recovery,recover=True)["rights_granted"])
        with self.assertRaises(StudioError):retained_check(third,recovery)
        with self.assertRaises(StudioError):retained_check(third,crypto_key)
        with self.assertRaises(StudioError):retained_check(second,crypto_key)
        with self.assertRaises(StudioError):put(3,retention_key=primary,retain_until=now+1800)
        with self.assertRaises(StudioError):rotate(third,recovery,primary,next_recovery,recover=True)
        fourth=rotate(third,recovery,next_primary,next_recovery,recover=True)
        self.assertEqual(fourth["version"],4)
        self.assertTrue(retained_check(fourth,next_primary)["technical_evidence_verified"])
        self.assertTrue(retained_check(fourth,next_recovery,recover=True)["technical_evidence_verified"])
        for old in (primary,recovery,crypto_key):
            for recover in (False,True):
                with self.assertRaises(StudioError):retained_check(fourth,old,recover=recover)
        # Le cycle précédent ne vérifiait que les deux KEK de la version
        # immédiatement antérieure ; les secrets de v1/v2 restaient réutilisables.
        fresh=AESGCM.generate_key(bit_length=256)
        for historical in (crypto_key,primary,recovery):
            with self.assertRaises(StudioError):rotate(fourth,next_primary,historical,fresh)
            with self.assertRaises(StudioError):rotate(fourth,next_primary,fresh,historical)
        with self.assertRaises(StudioError):
            put(4,retention_key=next_primary,recovery_key=next_recovery,retain_until=now+3500)
        raw=self.db.conn.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()[0]
        chain=json.loads(raw)["entries"]
        self.assertEqual([x["retention"]["retain_until"] for x in chain[1:]],[now+1800]*3)
        self.assertEqual([x["retention"]["format"] for x in chain[1:]],["aes256gcm-v1","aes256gcm-kw-v2","aes256gcm-kw-v2"])
        for entry in chain[1:]:
            b=(cipher_path.parent/(entry["retention"]["id"]+".enc")).read_bytes()
            for secret in (crypto_key,primary,recovery,next_primary,next_recovery,evidence[aid]):
                self.assertNotIn(secret,b)
        self.db.conn.close()
        self.db=DB(self.cfg.db_path)
        self.assertTrue(retained_check(fourth,next_recovery,recover=True)["technical_evidence_verified"])
        # Bundle indépendant du coffre actif, sans restauration réelle.
        self.db.conn.close()
        try:
            recovery_root,recovery_digest=native.capture(self.cfg,"b8-recovery")
            native.verify(self.cfg,"b8-recovery",recovery_digest)
        finally:
            self.db=DB(self.cfg.db_path)
        def diagnostic(secret,receipt=fourth,manifest=recovery_digest,name="b8-recovery",external=False):
            return recovery_diagnostic(self.cfg,self.store,self.db,self.repo,self.pid,
                  expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                  bundle_name=name,bundle_sha256=manifest,recovery_key=secret,external=external,**args)
        with self.assertRaises((Conflict,StudioError)):diagnostic(next_primary)
        with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,manifest="0"*64)
        with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,receipt=third)
        with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,name="b8-proof",manifest=digest)
        # Copie du véritable bundle complet sur destination externe configurée
        # simulée. La copie standard du seul common ne suffit pas au diagnostic.
        configured_mount=Path(self.cfg.data_dir)/"b8-copy-fixtures"/"configured-mount"
        external_bundle=configured_mount/"AI-Enterprise-Studio"/"b8-recovery"
        external_bundle.parent.mkdir(parents=True)
        shutil.copytree(recovery_root,external_bundle)
        shutil.copytree(recovery_root/"common",external_bundle.parent/"common-only")
        external_before=backup._file_inventory(external_bundle)
        latest_file=cipher_path.parent/(chain[-1]["retention"]["id"]+".enc")
        moved=latest_file.with_name("fixture-moved.enc")
        latest_file.rename(moved)
        try:
            with self.assertRaises(StudioError):retained_check(fourth,next_recovery,recover=True)
            diagnostic_result=diagnostic(next_recovery)
            self.assertTrue(diagnostic_result["archived_recovery_verified"])
            for field in ("restored","technical_evidence_verified","legal_rights_verified","rights_granted","render_allowed"):
                self.assertFalse(diagnostic_result[field])
            self.assertFalse(latest_file.exists())
            old_external=self.cfg.data["backup"]["external_dir"]
            try:
                self.cfg.data["backup"]["external_dir"]=str(configured_mount)
                remote=diagnostic(next_recovery,external=True)
                self.assertTrue(remote["archived_recovery_verified"])
                self.assertEqual(remote["archive_scope"],"external-configured")
                self.assertFalse(remote["independent_custody_verified"])
                for flag in ("restored","technical_evidence_verified","legal_rights_verified","rights_granted","render_allowed"):
                    self.assertFalse(remote[flag])
                for secret in (next_primary,crypto_key):
                    with self.assertRaises((Conflict,StudioError)):diagnostic(secret,external=True)
                with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,manifest="0"*64,external=True)
                with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,name="common-only",external=True)
                with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,name="../b8-recovery",external=True)
                self.cfg.data["backup"]["external_dir"]=str(configured_mount/"unavailable")
                with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery,external=True)
                self.assertFalse((configured_mount/"unavailable").exists())
            finally:
                self.cfg.data["backup"]["external_dir"]=old_external
            self.assertEqual(external_before,backup._file_inventory(external_bundle))
            self.assertFalse(latest_file.exists())
        finally:
            moved.rename(latest_file)
        self.assertEqual(self.db.conn.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()[0],raw)
        # Une autre portée du même projet est un autre dossier. Avant le
        # correctif, remember n'examinait pas les secrets du dossier draft.
        standard_args=dict(args,profile="standard")
        standard_reference=review(self.cfg,self.store,self.db,self.repo,self.pid,**standard_args)["reference"]
        standard_dossier={"reference":standard_reference,"claims":dossier["claims"]}
        standard_primary,standard_recovery=(AESGCM.generate_key(bit_length=256) for _ in range(2))
        def put_standard(first_key,second_key):
            return remember(self.cfg,self.store,self.db,self.repo,self.pid,expected_version=0,
                        dossier=standard_dossier,evidence=evidence,retention_key=first_key,
                        recovery_key=second_key,retain_until=now+1800,**standard_args)
        before_keys=backup._file_inventory(cipher_path.parent)
        for historical in (crypto_key,primary,recovery,next_primary,next_recovery):
            with self.assertRaisesRegex(StudioError,"Ancienne clé"):
                put_standard(historical,standard_recovery)
            with self.assertRaisesRegex(StudioError,"Ancienne clé"):
                put_standard(standard_primary,historical)
        self.assertEqual(before_keys,backup._file_inventory(cipher_path.parent))
        self.assertIsNone(self.db.conn.execute("SELECT v FROM kv WHERE k=?",(PREFIX+self.pid+":standard",)).fetchone())
        standard_receipt=put_standard(standard_primary,standard_recovery)
        self.assertEqual(standard_receipt["version"],1)
        self.assertTrue(recheck(self.cfg,self.store,self.db,self.repo,self.pid,expected_version=1,
                               entry_sha256=standard_receipt["entry_sha256"],retention_key=standard_recovery,
                               use_recovery=True,**standard_args)["technical_evidence_verified"])
        for shared in (standard_primary,standard_recovery):
            with self.assertRaisesRegex(StudioError,"Ancienne clé"):
                rotate(fourth,next_primary,shared,fresh)
            with self.assertRaisesRegex(StudioError,"Ancienne clé"):
                rotate(fourth,next_primary,fresh,shared)
        # Reproduire les ports de rétention historiques sur de vraies copies
        # du coffre archivé, exclusivement dans le profil temporaire.
        copies=Path(self.cfg.data_dir)/"b8-copy-fixtures"
        local_copies=copies/"local"
        external_copies=copies/"external"
        local_copies.mkdir(parents=True)
        external_copies.mkdir()
        old=local_copies/"a"
        new=local_copies/"z"
        shutil.copytree(root/"common",old)
        shutil.copytree(recovery_root/"common",new)
        self.assertEqual(backup.verify_dir(old),[])
        self.assertEqual(backup.verify_dir(new),[])
        # La rétention historique sait lire le common, mais ne doit pas
        # effacer un bundle complet qui l'englobe (ni son temporaire).
        guarded=copies/"guarded-bundles"
        guarded.mkdir()
        complete=guarded/"a-bundle"
        last=guarded/"z-ordinary"
        shutil.copytree(external_bundle,complete)
        shutil.copytree(new,last)
        complete_before=backup._file_inventory(complete)
        self.assertTrue(backup._creative_copy_protected(complete))
        self.assertEqual(backup._prune_verified(guarded,1,published=last),[])
        self.assertEqual(complete_before,backup._file_inventory(complete))
        source_dir=copies/"guarded-source"
        source_dir.mkdir()
        replacement=source_dir/"a-bundle"
        shutil.copytree(new,replacement)
        replacement_before=backup._file_inventory(replacement)
        with self.assertRaises(backup.BackupError):backup._copy_external(self.cfg,replacement,guarded)
        with self.assertRaises(backup.BackupError):backup._publish_verified(replacement,complete)
        self.assertEqual(complete_before,backup._file_inventory(complete))
        self.assertEqual(replacement_before,backup._file_inventory(replacement))
        partial_bundle=guarded/"stage.en-cours"
        (partial_bundle/"common").mkdir(parents=True)
        shutil.copy2(new/"pieces_validees.zip",partial_bundle/"common"/"pieces_validees.zip")
        stage_before=backup._file_inventory(partial_bundle)
        stage_source=source_dir/"stage"
        shutil.copytree(new,stage_source)
        with self.assertRaises(backup.BackupError):backup._copy_external(self.cfg,stage_source,guarded)
        self.assertEqual(stage_before,backup._file_inventory(partial_bundle))
        self.assertFalse((guarded/"stage").exists())
        manifest_only=guarded/"manifest-only.en-cours"
        manifest_only.mkdir()
        shutil.copy2(external_bundle/"manifest.json",manifest_only/"manifest.json")
        self.assertTrue(backup._creative_copy_protected(manifest_only))
        old_inventory=backup._file_inventory(old)
        # Reprise d'une copie temporaire : distinguer une base saine
        # ordinaire d'une base portant le reçu, même sans ZIP.
        import sqlite3
        partial=copies/"partial.en-cours"
        partial.mkdir()
        shutil.copy2(recovery_root/"common"/"studio.db",partial/"studio.db")
        partial_inventory=backup._file_inventory(partial)
        self.assertTrue(backup._creative_copy_protected(partial))
        with self.assertRaises(backup.BackupError):backup._refuse_protected_copy(partial)
        self.assertEqual(backup._file_inventory(partial),partial_inventory)
        with zipfile.ZipFile(partial/"pieces_validees.zip","w"):
            pass
        self.assertTrue(backup._creative_copy_protected(partial))
        ordinary=copies/"ordinary.en-cours"
        ordinary.mkdir()
        with closing(sqlite3.connect(ordinary/"studio.db")) as ordinary_db:
            ordinary_db.execute("CREATE TABLE kv(k TEXT PRIMARY KEY,v TEXT)")
            ordinary_db.commit()
        self.assertFalse(backup._creative_copy_protected(ordinary))
        backup._refuse_protected_copy(ordinary)
        marker=ordinary/"studio.db-wal"
        marker.write_bytes(b"fictional unresolved sidecar")
        self.assertTrue(backup._creative_copy_protected(ordinary))
        with self.assertRaises(backup.BackupError):backup._refuse_protected_copy(ordinary)
        self.assertEqual(marker.read_bytes(),b"fictional unresolved sidecar")
        damaged=copies/"damaged.en-cours"
        damaged.mkdir()
        (damaged/"studio.db").write_bytes(b"fictional unreadable database")
        self.assertTrue(backup._creative_copy_protected(damaged))
        self.assertEqual(backup._prune_verified(local_copies,1,published=new),[])
        self.assertEqual(backup._file_inventory(old),old_inventory)
        with self.assertRaises(backup.BackupError):backup._publish_verified(new,old)
        self.assertEqual(backup._file_inventory(old),old_inventory)
        self.assertTrue(new.is_dir())
        ext=backup._copy_external(self.cfg,old,external_copies)
        external_inventory=backup._file_inventory(ext)
        with self.assertRaises(backup.BackupError):backup._copy_external(self.cfg,old,external_copies)
        newer=backup._copy_external(self.cfg,new,external_copies)
        self.assertEqual(backup._prune_verified(external_copies,1,published=newer),[])
        self.assertEqual(backup._file_inventory(ext),external_inventory)
        def restrict(receipt,action,previous=None,confirmed=True):
            return retention_restriction(self.cfg,self.db,self.pid,profile="draft",
                 expected_version=receipt["version"],entry_sha256=receipt["entry_sha256"],
                 expected_policy_sha256=previous,action=action,session=self.session,confirmed=confirmed)
        with self.assertRaises((Conflict,StudioError)):restrict(fourth,"erase-requested")
        with self.assertRaises((Conflict,StudioError)):restrict(fourth,"hold",confirmed=False)
        # Le retrait demeure possible, mais un dossier encore actif ne peut
        # jamais obtenir une demande d'effacement, même après l'échéance.
        with patch("ai_studio.studio.creative_review_history.time.time",return_value=now+1900):
            with self.assertRaises((Conflict,StudioError)):restrict(fourth,"erase-requested")
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        standard_withdrawn=withdraw(self.cfg,self.db,self.pid,profile="standard",expected_version=1,
                         entry_sha256=standard_receipt["entry_sha256"],session=self.session,confirmed=True)
        self.assertEqual(standard_withdrawn["state"],"withdrawn")
        with self.assertRaises((Conflict,StudioError)):retained_check(fourth,next_primary)
        withdrawn=withdraw(self.cfg,self.db,self.pid,profile="draft",expected_version=4,
                            entry_sha256=fourth["entry_sha256"],session=self.session,confirmed=True)
        self.assertEqual((withdrawn["version"],withdrawn["state"]),(5,"withdrawn"))
        self.assertFalse(withdrawn["render_allowed"])
        witness.check(self.cfg.db_path,self.db.conn)
        with self.assertRaises((Conflict,StudioError)):restrict(withdrawn,"erase-requested")
        before_policy=self.db.conn.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()[0]
        all_cipher={p.name:p.read_bytes() for p in cipher_path.parent.iterdir()}
        with patch("ai_studio.studio.creative_review_history.time.time",return_value=now+1900):
            requested=restrict(withdrawn,"erase-requested")
            self.assertFalse(requested["erasure_authorized"])
            self.assertFalse(requested["keys_destroyed"])
            self.assertFalse(requested["copies_erased"])
            with self.assertRaises((Conflict,StudioError)):restrict(withdrawn,"hold")
            held=restrict(withdrawn,"hold",requested["policy_sha256"])
            self.assertFalse(held["erasure_authorized"])
            with self.assertRaises((Conflict,StudioError)):
                restrict(withdrawn,"erase-requested",held["policy_sha256"])
        self.assertEqual(all_cipher,{p.name:p.read_bytes() for p in cipher_path.parent.iterdir()})
        restricted_raw=self.db.conn.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()[0]
        self.assertEqual([x["action"] for x in json.loads(restricted_raw)["retention_policy"]],
                         ["erase-requested","hold"])
        # Un rejeu du seul état de politique, sans toucher au dossier, échoue P2.
        self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(before_policy,key))
        self.db.conn.commit()
        try:
            with self.assertRaises(witness.WitnessError):
                restrict(withdrawn,"hold")
        finally:
            self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(restricted_raw,key))
            self.db.conn.commit()
        witness.check(self.cfg.db_path,self.db.conn)
        with self.assertRaises((Conflict,StudioError)):
            put(5,retention_key=next_primary,recovery_key=next_recovery,retain_until=now+3500)
        # Une restauration de la chaîne pré-retrait ne rétablit pas le droit.
        self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(raw,key))
        self.db.conn.commit()
        try:
            with self.assertRaises(witness.WitnessError):retained_check(fourth,next_primary)
        finally:
            self.db.conn.execute("UPDATE kv SET v=? WHERE k=?",(restricted_raw,key))
            self.db.conn.commit()
        witness.check(self.cfg.db_path,self.db.conn)
        with self.assertRaises((Conflict,StudioError)):check(withdrawn)
        with self.assertRaises((Conflict,StudioError)):diagnostic(next_recovery)
        self.assertEqual(backup._file_inventory(old),old_inventory)
        self.assertEqual(backup._file_inventory(ext),external_inventory)
        with self.assertRaises(StudioError):Queue(self.store).enqueue(self.pid,2,"draft")
        reconcile_creative(self.cfg,self.store,self.db,aid,expected_version=1,
                           session=self.session,confirmed=True)
        self.db.conn.close()
        try:
            _,later_digest=native.capture(self.cfg,"b8-withdrawn")
            native.verify(self.cfg,"b8-withdrawn",later_digest)
            # Inventaire des racines réelles du contrat sur profil fictif ;
            # aucun effacement, déplacement ou réinjection par le diagnostic.
            known_local=backup.backup_dir(self.cfg)/"known-local"
            shutil.copytree(old,known_local)
            local_bundle=backup.backup_dir(self.cfg)/"known-local-bundle"
            shutil.copytree(external_bundle,local_bundle)
            local_bundle_before=backup._file_inventory(local_bundle)
            local_bundle_partial=backup.backup_dir(self.cfg)/"known-local-bundle.en-cours"
            shutil.copytree(manifest_only,local_bundle_partial)
            known_partial=backup.backup_dir(self.cfg)/"known-partial.en-cours"
            shutil.copytree(partial,known_partial)
            external_mount=copies/"configured-mount"
            external_root=external_mount/"AI-Enterprise-Studio"
            external_root.mkdir(parents=True,exist_ok=True)
            shutil.copytree(ext,external_root/"known-external")
            # Les limites doivent être appliquées avant l'allocation de
            # ZipFile, et une archive à faux en-tête ne doit pas compter
            # comme un ciphertext observé.
            many=backup.backup_dir(self.cfg)/"many.en-cours"
            many.mkdir()
            with zipfile.ZipFile(many/"pieces_validees.zip","w") as archive:
                for n in range(8193):
                    archive.writestr(str(n),b"")
            with (many/"pieces_validees.zip").open("rb") as stream:
                with patch("zipfile.ZipFile",side_effect=AssertionError("Allocation ZIP prématurée")):
                    with self.assertRaises(StudioError):_inventory_zip(stream,8192)
            with patch("zipfile.ZipFile",side_effect=AssertionError("Allocation ZIP prématurée")):
                self.assertTrue(backup._creative_copy_protected(many))
                with self.assertRaises(backup.BackupError):backup._refuse_protected_copy(many)
            forged=io.BytesIO()
            with zipfile.ZipFile(forged,"w") as archive:
                archive.writestr("a",b"fixture")
            damaged_directory=bytearray(forged.getvalue())
            end=damaged_directory.rfind(bytes.fromhex("504b0506"))
            self.assertGreaterEqual(end,0)
            struct.pack_into("<I",damaged_directory,end+12,8*1024**2+1)
            with patch("zipfile.ZipFile",side_effect=AssertionError("Allocation ZIP prématurée")):
                with self.assertRaises(StudioError):_inventory_zip(io.BytesIO(damaged_directory),8192)
            invalid=backup.backup_dir(self.cfg)/"invalid.en-cours"
            invalid.mkdir()
            with zipfile.ZipFile(invalid/"pieces_validees.zip","w") as archive:
                archive.writestr("creative-review-v1/"+cipher_path.name,b"fictional-not-a-ciphertext")
            invalid_before=backup._file_inventory(invalid)
            many_before=backup._file_inventory(many)
            broken=backup.backup_dir(self.cfg)/"broken.en-cours"
            broken.mkdir()
            shutil.copy2(known_local/"pieces_validees.zip",broken/"pieces_validees.zip")
            (broken/"studio.db").write_bytes(b"fictional unreadable database")
            broken_before=backup._file_inventory(broken)
            raw_archive=Path(self.cfg.data_dir)/"archives"/"fictional-copy"/"pieces_validees.restauration"/"creative-review-v1"
            raw_archive.mkdir(parents=True)
            raw_copy=raw_archive/cipher_path.name
            shutil.copy2(cipher_path,raw_copy)
            # Le stockage brut est une copie de fixture chiffrée ; le port
            # n'essaie jamais de lever les restrictions pour la lire.
            before=backup._file_inventory(known_local)
            old_ext=self.cfg.data["backup"]["external_dir"]
            try:
                self.cfg.data["backup"]["external_dir"]=str(external_mount)
                inv=known_copy_inventory(self.cfg,session=self.session,confirmed=True)
                self.assertEqual(inv["scopes"]["external"],"observed")
                for scope in ("live","native","local","external","restore"):
                    self.assertTrue(any(x["scope"]==scope for x in inv["locations"]))
                for scope in ("live","native","local","external"):
                    self.assertTrue(any(x["scope"]==scope and x["status"]=="receipt-matched"
                        and any(c["sha256"]==retained["sha256"] for c in x["ciphertexts"]) for x in inv["locations"]))
                local_indeterminate=[x for x in inv["locations"] if x["scope"]=="local" and x["status"]=="indeterminate"]
                self.assertGreaterEqual(len(local_indeterminate),5)
                self.assertEqual(broken_before,backup._file_inventory(broken))
                self.assertEqual(local_bundle_before,backup._file_inventory(local_bundle))
                expected_bundle_id=hashlib.sha256(("local"+chr(0)+"known-local-bundle/common").encode("utf-8")).hexdigest()
                self.assertTrue(any(x["copy_id"]==expected_bundle_id and x["status"]=="receipt-matched"
                    and len(x["ciphertexts"])==3 for x in inv["locations"]))
                self.assertEqual(complete_before,backup._file_inventory(complete))
                self.assertEqual(stage_before,backup._file_inventory(partial_bundle))
                self.assertTrue(any(x["scope"]=="external" and x["status"]=="receipt-matched"
                    and len(x["ciphertexts"])==3 for x in inv["locations"]))
                self.assertFalse(any(c["sha256"]==hashlib.sha256(b"fictional-not-a-ciphertext").hexdigest()
                    for x in inv["locations"] for c in x["ciphertexts"]))
                self.assertEqual(many_before,backup._file_inventory(many))
                self.assertEqual(invalid_before,backup._file_inventory(invalid))
                self.assertEqual(external_before,backup._file_inventory(external_bundle))
                for flag in ("inventory_complete","external_keys_verified","keys_destroyed","copies_erased",
                             "erasure_authorized","legal_rights_verified","rights_granted","render_allowed"):
                    self.assertFalse(inv[flag])
                self.assertNotIn(str(external_mount),json.dumps(inv))
                self.assertNotIn("known-external",json.dumps(inv))
                self.assertNotIn(evidence[aid].decode("ascii"),json.dumps(inv))
                for secret in (crypto_key,primary,recovery,next_primary,next_recovery,standard_primary,standard_recovery):
                    self.assertNotIn(secret.hex(),json.dumps(inv))
                self.assertEqual(before,backup._file_inventory(known_local))
                self.assertEqual(raw_copy.read_bytes(),cipher_path.read_bytes())
                with self.assertRaises((Conflict,StudioError)):
                    known_copy_inventory(self.cfg,session=self.session,confirmed=False)
                self.cfg.data["backup"]["external_dir"]=str(copies/"absent-mount")
                unavailable=known_copy_inventory(self.cfg,session=self.session,confirmed=True)
                self.assertEqual(unavailable["scopes"]["external"],"unavailable")
                self.assertFalse(unavailable["inventory_complete"])
                self.assertFalse((copies/"absent-mount").exists())
            finally:
                self.cfg.data["backup"]["external_dir"]=old_ext
            with self.assertRaisesRegex(CoordinationError,"Historique commun divergent"):
                native.restore_missing(self.cfg,"b8-proof",digest,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)


if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([NativeB8("test_b8_versioned_review_recheck_and_bundle")]))
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
