"""Sauvegardes complètes et vérifiées (audit OPS-01) : base, livrables, coffre des pièces validées, copie externe."""
import json
import os
import shutil
import sqlite3
import zipfile
from pathlib import Path

from ai_studio import backup
from ai_studio.db import DB, iso
from ai_studio.outgoing import freeze, frozen_path
from test_core import Base


class FullBackupTest(Base):
    def setUp(self):
        super().setUp()
        self.cfg.ensure_dirs()
        (self.cfg.workspace / "livraisons").mkdir(parents=True, exist_ok=True)
        self.report = self.cfg.workspace / "livraisons" / "rapport.md"
        self.report.write_text("Rapport V1", encoding="utf-8")
        self.frozen = freeze(self.cfg, "livraisons/rapport.md")            # pièce jointe validée (coffre)
        self.db.add_objective("Objectif d'origine")

    def test_restore_refuses_live_incident_even_with_force(self):
        from ai_studio.parallel_incident import KEY
        backup.make_backup(self.cfg,self.db,"avant")
        self.db.kv_set(KEY,"")
        self.report.write_text("Preuve actuelle",encoding="utf-8")
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError,"Incident documentaire"):
                backup.restore(self.cfg,"avant",force=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(self.db.kv_get(KEY),"")
        self.assertEqual(self.report.read_text(encoding="utf-8"),"Preuve actuelle")

    def test_backup_of_incident_allowed_but_restore_refused(self):
        from ai_studio.parallel_incident import KEY
        self.db.kv_set(KEY,"incident fictif")
        backup.make_backup(self.cfg,self.db,"incident")
        self.assertEqual(backup.verify(self.cfg,"incident"),[])
        self.db.run("DELETE FROM kv WHERE k=?",(KEY,))
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError,"Incident documentaire"):
                backup.restore(self.cfg,"incident",force=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertIsNone(self.db.kv_get(KEY))

    def test_restore_refuses_rollback_of_resolution_or_manifest(self):
        backup.make_backup(self.cfg,self.db,"avant")
        for key in ("parallel_document_batch:v1:resolution:fictif","isolated_manifest:v1:99:1"):
            self.db.kv_set(key,"preuve fictive")
            self.db.conn.close()
            try:
                with self.assertRaisesRegex(backup.BackupError,"Historique des preuves documentaires"):
                    backup.restore(self.cfg,"avant",force=True)
            finally:
                self.db=DB(self.cfg.db_path)
            self.assertEqual(self.db.kv_get(key),"preuve fictive")
            self.db.run("DELETE FROM kv WHERE k=?",(key,))

    def _document_proof(self):
        from ai_studio.isolated_evidence import manifest_key
        import hashlib
        from ai_studio import missions
        oid=self.db.add_objective("Fictif")
        pm=missions.assign_pm(self.db,"objectif",oid)
        self.db.set_task(pm,status="done",outcome="completed")
        tid=self.db.add_task("Document fictif","atelier",objective_id=oid,
                             created_by="chef_projet",execution_scope="isolated_document")
        self.db.set_task(tid,status="done",attempts=1,outcome="completed")
        rel=f"travaux-isoles/tache-{tid}/note.md"
        path=self.cfg.workspace/rel
        path.parent.mkdir(parents=True)
        path.write_bytes(b"preuve")
        m={"version":1,"task_id":tid,"objective_id":oid,"attempt":1,
           "files":[{"path":rel,"size":6,"sha256":hashlib.sha256(b"preuve").hexdigest()}]}
        self.db.kv_set(manifest_key(tid,1),json.dumps(m))
        return path

    def test_document_backup_checks_proof_bytes_without_restore(self):
        path=self._document_proof()
        backup.make_backup(self.cfg,self.db,"preuve")
        path.write_bytes(b"modifie")
        self.assertEqual(backup.inspect_document_backup(self.cfg,"preuve"),{"manifests":1,"files":1})
        self.assertEqual(path.read_bytes(),b"modifie")

    def test_document_backup_refuses_incoherent_bytes_even_with_valid_bundle(self):
        path=self._document_proof()
        path.write_bytes(b"erreur")
        backup.make_backup(self.cfg,self.db,"divergente")
        self.assertEqual(backup.verify(self.cfg,"divergente"),[])
        with self.assertRaisesRegex(backup.BackupError,"Preuves documentaires"):
            backup.inspect_document_backup(self.cfg,"divergente")
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError,"Preuves documentaires"):
                backup.restore(self.cfg,"divergente",force=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(path.read_bytes(),b"erreur")

    def test_incident_backup_is_not_overwritten_or_pruned(self):
        from ai_studio.parallel_incident import KEY
        self.db.kv_set(KEY,"")
        protected=backup.make_backup(self.cfg,self.db,"2026-01-01")
        with self.assertRaises(backup.BackupError):
            backup.make_backup(self.cfg,self.db,"2026-01-01")
        self.db.run("DELETE FROM kv WHERE k=?",(KEY,))
        self.cfg.data["backup"]["keep"]=1
        backup.make_backup(self.cfg,self.db,"2026-01-02")
        self.assertTrue(protected.is_dir())
        self.assertEqual(backup.verify_dir(protected),[])

    def _recover_fixture(self):
        path=self._document_proof()
        tid=int(path.parent.name.split("-")[-1])
        rel=path.relative_to(self.cfg.workspace).as_posix()
        backup.make_backup(self.cfg,self.db,"preuve")
        return path,tid,rel

    def test_recovery_copy_preserves_damaged_original_and_incident(self):
        from ai_studio.document_recovery import recover_copy
        from ai_studio.parallel_incident import KEY
        path,tid,rel=self._recover_fixture()
        path.write_bytes(b"erreur")
        self.db.kv_set(KEY,"incident fictif")
        before=list(self.db.conn.iterdump())
        self.db.conn.close()
        try:
            first=recover_copy(self.cfg,"preuve",tid,rel,confirmed=True)
            second=recover_copy(self.cfg,"preuve",tid,rel,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertNotEqual(first["directory"],second["directory"])
        self.assertEqual(Path(first["copy"]).read_bytes(),b"preuve")
        self.assertEqual(Path(second["copy"]).read_bytes(),b"preuve")
        receipt=json.loads((Path(first["directory"])/"recu.json").read_text(encoding="utf-8"))
        self.assertFalse(receipt["restored"])
        self.assertEqual(receipt["file"]["sha256"],first["sha256"])
        self.assertEqual(path.read_bytes(),b"erreur")
        self.assertEqual(self.db.kv_get(KEY),"incident fictif")
        self.assertEqual(list(self.db.conn.iterdump()),before)

    def test_recovery_copy_does_not_restore_missing_original(self):
        from ai_studio.document_recovery import recover_copy
        path,tid,rel=self._recover_fixture()
        path.unlink()
        self.db.conn.close()
        try:
            result=recover_copy(self.cfg,"preuve",tid,rel,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertFalse(path.exists())
        self.assertEqual(Path(result["copy"]).read_bytes(),b"preuve")

    def test_recovery_refuses_without_confirmation_or_with_active_connection(self):
        from ai_studio.document_recovery import recover_copy, RecoveryRefused
        path,tid,rel=self._recover_fixture()
        for confirmation in (False,True):
            with self.assertRaises(RecoveryRefused):
                recover_copy(self.cfg,"preuve",tid,rel,confirmed=confirmation)
        self.assertFalse((Path(self.cfg.data_dir)/"recuperations-documentaires").exists())

    def test_recovery_refuses_divergent_live_manifest(self):
        from ai_studio.document_recovery import recover_copy, RecoveryRefused
        from ai_studio.isolated_evidence import manifest_key
        path,tid,rel=self._recover_fixture()
        self.db.kv_set(manifest_key(tid,1),"autre preuve")
        self.db.conn.close()
        try:
            with self.assertRaises(RecoveryRefused):
                recover_copy(self.cfg,"preuve",tid,rel,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertFalse((Path(self.cfg.data_dir)/"recuperations-documentaires").exists())
        self.assertEqual(path.read_bytes(),b"preuve")

    def test_recovery_refuses_unlisted_or_outside_path(self):
        from ai_studio.document_recovery import recover_copy
        path,tid,rel=self._recover_fixture()
        self.db.conn.close()
        try:
            for bad in ("../config.json",f"travaux-isoles/tache-{tid}/autre.md"):
                with self.assertRaises(ValueError):
                    recover_copy(self.cfg,"preuve",tid,bad,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertFalse((Path(self.cfg.data_dir)/"recuperations-documentaires").exists())

    def _reintegrate_fixture(self):
        from ai_studio.document_recovery import recover_copy
        path,tid,rel=self._recover_fixture()
        self.db.conn.close()
        try:
            result=recover_copy(self.cfg,"preuve",tid,rel,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        return path,tid,rel,Path(result["directory"])

    def test_reintegration_preserves_original_and_incident(self):
        from ai_studio.document_recovery import reintegrate_copy
        from ai_studio.parallel_incident import KEY
        path,tid,rel,folder=self._reintegrate_fixture()
        path.write_bytes(b"erreur")
        self.db.kv_set(KEY,"incident fictif")
        before=list(self.db.conn.iterdump())
        self.db.conn.close()
        try:
            result=reintegrate_copy(self.cfg,folder.name,confirmed=True)
            again=reintegrate_copy(self.cfg,folder.name,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(result["status"],"restored")
        self.assertEqual(again["status"],"already_verified")
        self.assertEqual(path.read_bytes(),b"preuve")
        operation=Path(result["directory"])
        self.assertEqual((operation/"original").read_bytes(),b"erreur")
        self.assertTrue((operation/"preparation.json").is_file())
        self.assertTrue(json.loads((operation/"recu.json").read_text(encoding="utf-8"))["restored"])
        self.assertEqual(list(self.db.conn.iterdump()),before)

    def test_reintegration_missing_original(self):
        from ai_studio.document_recovery import reintegrate_copy
        path,tid,rel,folder=self._reintegrate_fixture()
        path.unlink()
        self.db.conn.close()
        try:
            result=reintegrate_copy(self.cfg,folder.name,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(path.read_bytes(),b"preuve")
        self.assertFalse((Path(result["directory"])/"original").exists())

    def test_reintegration_refuses_modified_copy_and_unconfirmed_operation(self):
        from ai_studio.document_recovery import reintegrate_copy, RecoveryRefused
        path,tid,rel,folder=self._reintegrate_fixture()
        path.write_bytes(b"erreur")
        (folder/"fichier"/"note.md").write_bytes(b"fausse")
        self.db.conn.close()
        try:
            for confirmed in (False,True):
                with self.assertRaises(RecoveryRefused):
                    reintegrate_copy(self.cfg,folder.name,confirmed=confirmed)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(path.read_bytes(),b"erreur")
        self.assertEqual(list(folder.glob("reintegration-*")),[])

    def test_reintegration_interruption_preserves_old_file_and_preparation(self):
        from unittest.mock import patch
        from ai_studio.document_recovery import reintegrate_copy, RecoveryRefused
        path,tid,rel,folder=self._reintegrate_fixture()
        path.write_bytes(b"erreur")
        self.db.conn.close()
        real_replace=os.replace
        def fail_replace(src,dst):
            # Windows peut présenter le même dossier avec un alias de chemin.
            # Comparer l'identité du fichier existant, pas son orthographe.
            if Path(dst).exists() and os.path.samefile(dst,path):
                raise OSError("Interruption fictive")
            return real_replace(src,dst)
        try:
            with patch("ai_studio.workspace_io.os.replace",side_effect=fail_replace):
                with self.assertRaises(RecoveryRefused):
                    reintegrate_copy(self.cfg,folder.name,confirmed=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(path.read_bytes(),b"erreur")
        operation=next(folder.glob("reintegration-*"))
        self.assertEqual((operation/"original").read_bytes(),b"erreur")
        self.assertTrue((operation/"preparation.json").exists())
        self.assertFalse((operation/"recu.json").exists())

    def test_backup_contains_everything_with_manifest(self):
        d = backup.make_backup(self.cfg, self.db, "sauv")
        m = json.loads((d / "manifeste.json").read_text(encoding="utf-8"))
        self.assertTrue({"studio.db", "livrables.zip", "pieces_validees.zip"} <= set(m["files"]))
        with zipfile.ZipFile(d / "pieces_validees.zip") as z:
            self.assertTrue(any(n.endswith("rapport.md") for n in z.namelist()))
        self.assertEqual(backup.verify(self.cfg, "sauv"), [])
        self.assertFalse((d.parent / "sauv.en-cours").exists())

    def test_full_restore_brings_back_db_files_and_vault_together(self):
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.add_objective("Ajouté après")
        self.report.write_text("Rapport V2 modifié après", encoding="utf-8")
        (self.cfg.workspace / "livraisons" / "nouveau.md").write_text("créé après", encoding="utf-8")
        self.db.conn.close()
        r = backup.restore(self.cfg, "sauv")
        self.db = DB(self.cfg.db_path)
        self.assertEqual([x[0] for x in self.db.q("SELECT text FROM objectives")], ["Objectif d'origine"])
        self.assertEqual(self.report.read_text(encoding="utf-8"), "Rapport V1")          # livrables cohérents avec la base
        self.assertFalse((self.cfg.workspace / "livraisons" / "nouveau.md").exists())
        self.assertTrue(frozen_path(self.cfg, self.frozen).is_file())                    # coffre restauré et vérifié
        prev = Path(r["previous"])
        self.assertEqual((prev / "workspace" / "livraisons" / "rapport.md").read_text(encoding="utf-8"), "Rapport V2 modifié après")
        self.assertTrue((prev / "studio.db").is_file())                                  # rien n'est effacé

    def test_corrupted_backup_is_refused_before_touching_anything(self):
        d = backup.make_backup(self.cfg, self.db, "sauv")
        with open(d / "livrables.zip", "r+b") as f:
            f.seek(30); f.write(b"XXXX")
        self.assertTrue(any("livrables.zip" in p for p in backup.verify(self.cfg, "sauv")))
        self.db.add_objective("État actuel")
        with self.assertRaises(backup.BackupError):
            backup.restore(self.cfg, "sauv")
        self.assertEqual(len(self.db.q("SELECT 1 FROM objectives")), 2)                  # base actuelle intacte
        self.assertEqual(self.report.read_text(encoding="utf-8"), "Rapport V1")

    def test_old_backup_without_manifest_is_not_restored_blindly(self):
        old = backup.backup_dir(self.cfg) / "ancienne"
        old.mkdir(parents=True)
        shutil.copy2(self.cfg.db_path, old / "studio.db")
        self.assertIn("manifeste", backup.verify(self.cfg, "ancienne")[0])
        with self.assertRaises(backup.BackupError):
            backup.restore(self.cfg, "ancienne")

    def test_restore_refused_while_engine_runs(self):
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.kv_set("last_cycle_at", iso())
        with self.assertRaises(backup.BackupError) as e:
            backup.restore(self.cfg, "sauv")
        self.assertIn("moteur", str(e.exception))

    def test_external_copy_verified_and_pruned(self):
        ext = self.dir / "OneDrive"
        self.cfg.data["backup"].update(external_dir=str(ext), keep=2)
        for day in ("2026-11-26", "2026-11-27", "2026-11-28"):
            self.db.kv_set("last_backup_day", "")
            d = backup.make_backup(self.cfg, self.db, day)
            backup.copy_external(self.cfg, d)
        copies = sorted(p.name for p in (ext / "AI-Enterprise-Studio").iterdir())
        self.assertEqual(copies, ["2026-11-27", "2026-11-28"])
        self.assertEqual(backup.verify_dir(ext / "AI-Enterprise-Studio" / "2026-11-28"), [])

    def test_daily_backup_alerts_when_external_copy_fails(self):
        blocker = self.dir / "pas-un-dossier"
        blocker.write_text("x")
        self.cfg.data["backup"]["external_dir"] = str(blocker)
        notes = []
        import unittest.mock
        from ai_studio import notify
        with unittest.mock.patch.object(notify, "send", lambda c, d, t, m: notes.append(m) or True):
            self.assertIsNotNone(backup.daily(self.cfg, self.db))                         # la sauvegarde locale est faite
        self.assertTrue(any("Copie externe" in n for n in notes))

    def test_prune_removes_read_only_vault_copies(self):
        self.cfg.data["backup"]["keep"] = 1
        backup.make_backup(self.cfg, self.db, "a")
        self.db.conn.close()
        backup.restore(self.cfg, "a")                                                    # coffre restauré en lecture seule
        self.db = DB(self.cfg.db_path)
        backup.make_backup(self.cfg, self.db, "b")
        self.assertEqual([b["name"] for b in backup.list_backups(self.cfg)], ["b"])

    def test_failed_publication_preserves_previous_backup(self):
        from unittest.mock import patch
        d = backup.make_backup(self.cfg, self.db, "sauv")
        self.report.write_text("Version suivante", encoding="utf-8")
        replace = os.replace

        def fail_publish(src, dst):
            if Path(src).name == "sauv.en-cours" and Path(dst) == d:
                raise OSError("panne simulée")
            return replace(src, dst)

        with patch.object(backup.os, "replace", side_effect=fail_publish):
            with self.assertRaises(OSError):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify(self.cfg, "sauv"), [])
        with zipfile.ZipFile(d / "livrables.zip") as z:
            self.assertEqual(z.read("livraisons/rapport.md").decode(), "Rapport V1")

    def test_interrupted_publication_recovers_previous_backup(self):
        d = backup.make_backup(self.cfg, self.db, "sauv")
        previous = backup._previous(d)
        os.replace(d, previous)  # arrêt simulé entre les deux renommages
        backup._recover_previous(d)
        self.assertEqual(backup.verify(self.cfg, "sauv"), [])
        self.assertFalse(previous.exists())

    def test_external_failed_publication_preserves_previous_copy(self):
        from unittest.mock import patch
        self.cfg.data["backup"]["external_dir"] = str(self.dir / "externe")
        d = backup.make_backup(self.cfg, self.db, "sauv")
        ext = backup.copy_external(self.cfg, d)
        self.report.write_text("Version suivante", encoding="utf-8")
        backup.make_backup(self.cfg, self.db, "sauv")
        replace = os.replace

        def fail_publish(src, dst):
            if Path(src).name == "sauv.en-cours" and Path(dst) == ext:
                raise OSError("panne simulée")
            return replace(src, dst)

        with patch.object(backup.os, "replace", side_effect=fail_publish):
            with self.assertRaises(OSError):
                backup.copy_external(self.cfg, d)
        self.assertEqual(backup.verify_dir(ext), [])
        with zipfile.ZipFile(ext / "livrables.zip") as z:
            self.assertEqual(z.read("livraisons/rapport.md").decode(), "Rapport V1")

    def test_restore_refuses_sqlite_sidecars_even_with_force(self):
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.add_objective("Transaction récente")
        wal = Path(str(self.cfg.db_path) + "-wal")
        self.assertTrue(wal.exists())
        with self.assertRaisesRegex(backup.BackupError, "SQLite auxiliaires"):
            backup.restore(self.cfg, "sauv", force=True)
        self.assertTrue(wal.exists())
        self.assertEqual(len(self.db.q("SELECT * FROM objectives")), 2)

    def test_backup_operations_lock(self):
        with backup._operation_lock(backup.backup_dir(self.cfg)):
            with self.assertRaises(backup.BackupError):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertTrue(backup.make_backup(self.cfg, self.db, "sauv").is_dir())

    def test_backup_rejects_paths_outside_root(self):
        for name in ("../externe", "..", "C:externe", "sauv.en-cours"):
            with self.assertRaises(backup.BackupError):
                backup.make_backup(self.cfg, self.db, name)
            with self.assertRaises(backup.BackupError):
                backup.restore(self.cfg, name, force=True)

    def test_restore_heartbeat_probe_does_not_create_sidecars(self):
        self.db.conn.close()
        try:
            self.assertFalse(backup.engine_running(self.cfg, immutable=True))
            backup._require_no_sqlite_sidecars(self.cfg.db_path)
        finally:
            self.db = DB(self.cfg.db_path)

    def test_live_connections_share_gate_and_exclude_restore(self):
        from ai_studio.process_lock import acquire, MaintenanceBusy
        other = DB(self.cfg.db_path)
        try:
            with self.assertRaises(MaintenanceBusy):
                acquire(self.cfg.db_path, exclusive=True)
        finally:
            other.conn.close()
        self.db.conn.close()
        try:
            with acquire(self.cfg.db_path, exclusive=True):
                with self.assertRaises(MaintenanceBusy):
                    DB(self.cfg.db_path)
        finally:
            self.db = DB(self.cfg.db_path)

    def test_idle_server_excludes_restore(self):
        from ai_studio.server import make_server
        from ai_studio.process_lock import acquire, MaintenanceBusy
        srv = make_server(self.cfg, 0)
        self.db.conn.close()
        try:
            with self.assertRaises(MaintenanceBusy):
                acquire(self.cfg.db_path, exclusive=True)
        finally:
            srv.server_close()
            self.db = DB(self.cfg.db_path)

    def test_interrupted_restore_blocks_db_and_can_rollback(self):
        from unittest.mock import patch
        from ai_studio.process_lock import MaintenanceBusy, journal_path
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.add_objective("État avant restauration")
        self.report.write_text("Version actuelle", encoding="utf-8")
        self.db.conn.close()
        replace = os.replace

        def interrupt(src, dst):
            if Path(src).name == "workspace.restauration":
                raise SystemExit("arrêt brutal simulé")
            return replace(src, dst)

        try:
            with patch.object(backup.os, "replace", side_effect=interrupt):
                with self.assertRaises(SystemExit):
                    backup.restore(self.cfg, "sauv")
            self.assertTrue(journal_path(self.cfg.db_path).exists())
            with self.assertRaises(MaintenanceBusy):
                DB(self.cfg.db_path)
            archive = backup.recover_restore(self.cfg)
            self.assertTrue(archive.is_dir())
            self.assertFalse(journal_path(self.cfg.db_path).exists())
            self.assertIsNone(backup.recover_restore(self.cfg))
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "Version actuelle")
        self.assertEqual(len(self.db.q("SELECT * FROM objectives")), 2)

    def test_restore_exception_rolls_back(self):
        from unittest.mock import patch
        from ai_studio.process_lock import journal_path
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.add_objective("État actuel")
        self.report.write_text("Version actuelle", encoding="utf-8")
        self.db.conn.close()
        replace = os.replace

        def interrupt(src, dst):
            if Path(src).name == "pieces_validees.restauration":
                raise OSError("panne simulée")
            return replace(src, dst)

        try:
            with patch.object(backup.os, "replace", side_effect=interrupt):
                with self.assertRaises(OSError):
                    backup.restore(self.cfg, "sauv")
            self.assertFalse(journal_path(self.cfg.db_path).exists())
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "Version actuelle")
        self.assertEqual(len(self.db.q("SELECT * FROM objectives")), 2)

    def test_maintenance_gate_between_processes(self):
        import subprocess
        import sys
        from ai_studio.process_lock import acquire
        script = (
            "import sys\n"
            "from ai_studio.process_lock import acquire, MaintenanceBusy\n"
            "try:\n"
            "    with acquire(sys.argv[1], exclusive=sys.argv[2]=='exclusive'):\n"
            "        pass\n"
            "except MaintenanceBusy:\n"
            "    sys.exit(17)\n"
        )

        def child(mode):
            return subprocess.run([sys.executable, "-c", script, str(self.cfg.db_path), mode],
                                  capture_output=True, text=True, timeout=30)

        shared = child("shared")
        self.assertEqual(shared.returncode, 0, shared.stderr)
        blocked = child("exclusive")
        self.assertEqual(blocked.returncode, 17, blocked.stderr)
        self.db.conn.close()
        try:
            with acquire(self.cfg.db_path, exclusive=True):
                blocked = child("shared")
                self.assertEqual(blocked.returncode, 17, blocked.stderr)
            released = child("exclusive")
            self.assertEqual(released.returncode, 0, released.stderr)
        finally:
            self.db = DB(self.cfg.db_path)

    def test_recovery_can_resume_after_interrupted_rollback(self):
        from unittest.mock import patch
        from ai_studio.process_lock import journal_path
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.add_objective("État à préserver")
        self.report.write_text("Version actuelle", encoding="utf-8")
        self.db.conn.close()
        replace = os.replace

        def interrupt_restore(src, dst):
            if Path(src).name == "pieces_validees.restauration":
                raise SystemExit("arrêt simulé")
            return replace(src, dst)

        def interrupt_rollback(src, dst):
            if Path(src).name == "workspace" and Path(dst) == self.cfg.workspace:
                raise SystemExit("arrêt durant retour arrière")
            return replace(src, dst)

        try:
            with patch.object(backup.os, "replace", side_effect=interrupt_restore):
                with self.assertRaises(SystemExit):
                    backup.restore(self.cfg, "sauv")
            with patch.object(backup.os, "replace", side_effect=interrupt_rollback):
                with self.assertRaises(SystemExit):
                    backup.recover_restore(self.cfg)
            self.assertTrue(journal_path(self.cfg.db_path).exists())
            archive = backup.recover_restore(self.cfg)
            self.assertTrue((archive / "workspace.restauration-interrompue").is_dir())
            self.assertFalse(journal_path(self.cfg.db_path).exists())
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "Version actuelle")
        self.assertEqual(len(self.db.q("SELECT * FROM objectives")), 2)

    def test_media_and_videos_are_backed_up_and_restored(self):
        media = self.cfg.data_dir / "medias"
        videos = self.cfg.data_dir / "videos"
        for folder in (media, videos):
            folder.mkdir(exist_ok=True)
            (folder / "fictif.bin").write_bytes(b"version initiale")
        d = backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify_dir(d), [])
        for folder in (media, videos):
            (folder / "fictif.bin").write_bytes(b"version recente")
        self.db.conn.close()
        try:
            result = backup.restore(self.cfg, "sauv")
            self.assertEqual(set(result["media_restored"]), {"medias", "videos"})
            for folder in (media, videos):
                self.assertEqual((folder / "fictif.bin").read_bytes(), b"version initiale")
                self.assertEqual((Path(result["previous"]) / folder.name / "fictif.bin").read_bytes(), b"version recente")
        finally:
            self.db = DB(self.cfg.db_path)

    def test_backup_rejects_file_change_during_capture(self):
        from unittest.mock import patch
        d = backup.make_backup(self.cfg, self.db, "sauv")
        archive = shutil.make_archive

        def changed(*args, **kwargs):
            result = archive(*args, **kwargs)
            if Path(args[0]).name == "livrables":
                self.report.write_text("Modification concurrente", encoding="utf-8")
            return result

        with patch.object(backup.shutil, "make_archive", side_effect=changed):
            with self.assertRaisesRegex(backup.BackupError, "Fichiers modifiés"):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify_dir(d), [])

    def test_backup_rejects_database_change_during_capture(self):
        from unittest.mock import patch
        archive = shutil.make_archive
        other = DB(self.cfg.db_path)

        def changed(*args, **kwargs):
            result = archive(*args, **kwargs)
            if Path(args[0]).name == "livrables":
                other.add_objective("Écriture concurrente")
            return result

        try:
            with patch.object(backup.shutil, "make_archive", side_effect=changed):
                with self.assertRaisesRegex(backup.BackupError, "Base modifiée"):
                    backup.make_backup(self.cfg, self.db, "sauv")
        finally:
            other.conn.close()

    def test_local_ai_store_obeys_maintenance_gate(self):
        from ai_studio import local_ai
        from ai_studio.process_lock import acquire, MaintenanceBusy
        self.db.conn.close()
        try:
            with acquire(self.cfg.db_path, exclusive=True):
                with self.assertRaises(MaintenanceBusy):
                    with local_ai.store(self.cfg):
                        pass
            with local_ai.store(self.cfg):
                with self.assertRaises(MaintenanceBusy):
                    acquire(self.cfg.db_path, exclusive=True)
        finally:
            self.db = DB(self.cfg.db_path)

    def test_local_queue_and_outputs_round_trip(self):
        from ai_studio import local_ai
        jid = local_ai.enqueue(self.cfg, {"kind": "install"}, start=lambda cfg: None)["id"]
        root = local_ai.root(self.cfg)
        with local_ai.store(self.cfg) as conn:
            conn.execute("UPDATE jobs SET kind='generate' WHERE id=?", (jid,))
        job = local_ai.claim(self.cfg)
        self.assertEqual(job["id"], jid)
        self.assertIsNotNone(local_ai.begin_child(self.cfg, jid, job["claim_token"]))
        outputs = root / "outputs"
        outputs.mkdir()
        (outputs / f"{jid}.mp4").write_bytes(b"video fictive initiale")
        local_ai.update(self.cfg, jid, job["claim_token"], state="done")
        (root / "models").mkdir()
        (root / "models" / "modele.bin").write_bytes(b"exclu")
        d = backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify_dir(d), [])
        self.assertTrue((d / "engine.sqlite").exists())
        with zipfile.ZipFile(d / "local_ai_outputs.zip") as z:
            self.assertEqual(z.namelist(), [f"{jid}.mp4"])
        # Simuler un état de test différent de celui de l'archive, sans worker réel.
        with local_ai.store(self.cfg) as conn:
            conn.execute("UPDATE jobs SET state='failed' WHERE id=?", (jid,))
        (outputs / f"{jid}.mp4").write_bytes(b"video recente")
        self.db.conn.close()
        try:
            result = backup.restore(self.cfg, "sauv")
            self.assertTrue(result["local_ai_restored"])
            self.assertEqual(local_ai.output(self.cfg, jid), b"video fictive initiale")
            self.assertEqual((Path(result["previous"]) / "local_ai_outputs" / f"{jid}.mp4").read_bytes(), b"video recente")
            self.assertTrue((root / "models" / "modele.bin").exists())
        finally:
            self.db = DB(self.cfg.db_path)

    def test_r09_versioned_archive_preserves_both_registries(self):
        from ai_studio import local_ai, schema_migrations as schema
        jid = local_ai.enqueue(self.cfg, {"kind": "install"}, start=lambda cfg: None)["id"]
        d = backup.make_backup(self.cfg, self.db, "r09-versionnee")
        originals = {}
        for filename, names in (("studio.db", schema.STUDIO_MIGRATIONS),
                                ("engine.sqlite", schema.ENGINE_MIGRATIONS)):
            path = d / filename
            con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
            try:
                self.assertEqual(schema.check_version(con, names), len(names))
                originals[filename] = con.execute("SELECT * FROM _hq_schema_migrations").fetchall()
            finally:
                con.close()
        self.db.add_objective("Après capture")
        self.db.conn.close()
        try:
            self.assertTrue(backup.restore(self.cfg, "r09-versionnee")["local_ai_restored"])
            self.db = DB(self.cfg.db_path)
            self.assertEqual([tuple(r) for r in self.db.q("SELECT * FROM _hq_schema_migrations")],
                             originals["studio.db"])
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM objectives")[0], 1)
            with local_ai.store(self.cfg) as con:
                self.assertEqual([tuple(r) for r in con.execute("SELECT * FROM _hq_schema_migrations")],
                                 originals["engine.sqlite"])
                self.assertEqual(con.execute("SELECT state FROM jobs WHERE id=?", (jid,)).fetchone()[0], "queued")
        finally:
            self.db.conn.close()
            self.db = DB(self.cfg.db_path)

    def test_r09_offline_legacy_archive_migrates_only_after_restore(self):
        from ai_studio import local_ai, schema_migrations as schema
        jid = local_ai.enqueue(self.cfg, {"kind": "install"}, start=lambda cfg: None)["id"]
        self.db.run("INSERT INTO chat(role,text,created_at) VALUES ('owner','héritage fictif','2025')")
        self.db.conn.close()
        paths = (Path(self.cfg.db_path), local_ai.root(self.cfg) / "engine.sqlite")
        names = (schema.STUDIO_MIGRATIONS, schema.ENGINE_MIGRATIONS)
        # Reconstituer sur des bases fictives le format pré-R09 : mêmes tables
        # métier que R08, sans les seules métadonnées introduites par R09.
        def version(path, expected_names):
            con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
            try:
                return schema.check_version(con, expected_names)
            finally:
                con.close()
        try:
            for path in paths:
                con = sqlite3.connect(path)
                try:
                    con.execute("DROP TABLE _hq_schema_migrations")
                    con.execute("PRAGMA user_version=0")
                    con.commit()
                    con.execute("PRAGMA journal_mode=DELETE")
                finally:
                    con.close()
            before = [p.read_bytes() for p in paths]
            d = backup.make_offline_backup(self.cfg, "r09-ancienne")
            self.assertEqual([p.read_bytes() for p in paths], before)
            archives = [d / p.name for p in paths]
            archived_bytes = [p.read_bytes() for p in archives]
            self.assertEqual([version(p, n) for p, n in zip(archives, names)], [0, 0])
            self.assertEqual(backup.verify_dir(d), [])
            # Simuler un état plus récent, puis restaurer la sauvegarde ancienne.
            db = DB(self.cfg.db_path)
            try:
                db.add_objective("Après capture")
            finally:
                db.conn.close()
            with local_ai.store(self.cfg) as con:
                con.execute("UPDATE jobs SET state='cancelled' WHERE id=?", (jid,))
            self.assertTrue(backup.restore(self.cfg, "r09-ancienne")["local_ai_restored"])
            self.assertEqual([version(p, n) for p, n in zip(paths, names)], [0, 0])
            self.db = DB(self.cfg.db_path)
            self.assertEqual(schema.check_version(self.db.conn, names[0]), len(names[0]))
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM objectives")[0], 1)
            self.assertEqual(self.db.one("SELECT text FROM chat")[0], "héritage fictif")
            self.assertIsNotNone(self.db.one("SELECT thread_id FROM chat")[0])
            with local_ai.store(self.cfg) as con:
                self.assertEqual(schema.check_version(con, names[1]), 1)
                self.assertEqual(con.execute("SELECT state FROM jobs WHERE id=?", (jid,)).fetchone()[0], "queued")
            self.assertEqual([p.read_bytes() for p in archives], archived_bytes)
            self.assertEqual(backup.verify_dir(d), [])
        finally:
            self.db.conn.close()
            self.db = DB(self.cfg.db_path)

    def test_r09_future_or_incomplete_archive_refused_before_restore(self):
        from ai_studio import local_ai
        local_ai.enqueue(self.cfg, {"kind": "install"}, start=lambda cfg: None)
        cases = (("studio.db", "PRAGMA user_version=99"),
                 ("engine.sqlite", "PRAGMA user_version=99"),
                 ("studio.db", "UPDATE _hq_schema_migrations SET applied_at=''"),
                 ("engine.sqlite", "UPDATE _hq_schema_migrations SET applied_at=''"))
        self.cfg.data["backup"]["keep"] = 10
        labels = []
        for i, (filename, sql) in enumerate(cases):
            label = "r09-invalide-" + str(i)
            d = backup.make_backup(self.cfg, self.db, label)
            # Corruption sémantique malgré un manifeste d'empreintes valide.
            path = d / filename
            con = sqlite3.connect(path)
            try:
                con.execute(sql)
                con.commit()
            finally:
                con.close()
            manifest = d / "manifeste.json"
            data = json.loads(manifest.read_text(encoding="utf-8"))
            data["files"][filename] = {"size": path.stat().st_size, "sha256": backup._sha256(path)}
            manifest.write_text(json.dumps(data), encoding="utf-8")
            self.assertTrue(backup.verify_dir(d))
            labels.append(label)
        self.db.conn.close()
        paths = (Path(self.cfg.db_path), local_ai.root(self.cfg) / "engine.sqlite")
        before = [p.read_bytes() for p in paths]
        try:
            for label in labels:
                with self.subTest(label=label):
                    with self.assertRaisesRegex(backup.BackupError, "non restaurable"):
                        backup.restore(self.cfg, label, force=True)
                    self.assertEqual([p.read_bytes() for p in paths], before)
                    self.assertEqual(self.report.read_text(encoding="utf-8"), "Rapport V1")
        finally:
            self.db = DB(self.cfg.db_path)

    def test_local_queue_active_or_missing_output_refuses_backup(self):
        from ai_studio import local_ai
        jid = local_ai.enqueue(self.cfg, {"kind": "install"}, start=lambda cfg: None)["id"]
        local_ai.claim(self.cfg)
        with self.assertRaisesRegex(backup.BackupError, "File IA locale active"):
            backup.make_backup(self.cfg, self.db, "sauv")
        with local_ai.store(self.cfg) as conn:
            conn.execute("UPDATE jobs SET kind='generate', state='done' WHERE id=?", (jid,))
        with self.assertRaisesRegex(backup.BackupError, "Production IA locale"):
            backup.make_backup(self.cfg, self.db, "sauv")

    def test_local_queue_capture_excludes_cooperative_worker(self):
        from ai_studio import local_ai
        with local_ai.queue_gate(self.cfg):
            with self.assertRaisesRegex(backup.BackupError, "File IA locale occupée"):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertTrue(backup.make_backup(self.cfg, self.db, "sauv").exists())

    def _crash_child(self, mode, stage_name):
        """Arrêt du vrai processus, sans finally ni gestion d'exception Python."""
        import subprocess
        import sys
        script = (
            "import os, sys\n"
            "from pathlib import Path\n"
            "from ai_studio import backup\n"
            "from ai_studio.config import load_config\n"
            "cfg=load_config(Path(sys.argv[1]))\n"
            "real=os.replace\n"
            "def crash(src,dst):\n"
            "    if Path(src).name==sys.argv[3]:\n"
            "        os._exit(73)\n"
            "    return real(src,dst)\n"
            "backup.os.replace=crash\n"
            "if sys.argv[2]=='restore':\n"
            "    backup.restore(cfg,'sauv')\n"
            "else:\n"
            "    backup.recover_restore(cfg)\n"
        )
        return subprocess.run([sys.executable, "-c", script, str(self.dir), mode, stage_name],
                              capture_output=True, text=True, timeout=45)

    def _recover_cli(self):
        import subprocess
        import sys
        return subprocess.run([sys.executable, "-m", "ai_studio", "recuperer-restauration"],
                              env=dict(os.environ, AI_STUDIO_HOME=str(self.dir)),
                              capture_output=True, text=True, timeout=45)

    def test_real_process_exit_then_cli_recovers_workspace_and_database(self):
        from ai_studio.process_lock import journal_path, MaintenanceBusy
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.add_objective("État précédent à conserver")
        self.report.write_text("Version actuelle", encoding="utf-8")
        self.db.conn.close()
        result = self._crash_child("restore", "workspace.restauration")
        self.assertEqual(result.returncode, 73, result.stderr)
        self.assertFalse(self.cfg.workspace.exists())
        self.assertTrue(journal_path(self.cfg.db_path).exists())
        with self.assertRaises(MaintenanceBusy):
            DB(self.cfg.db_path)
        recovered = self._recover_cli()
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertFalse(journal_path(self.cfg.db_path).exists())
        self.db = DB(self.cfg.db_path)
        self.assertEqual(self.report.read_text(encoding="utf-8"), "Version actuelle")
        self.assertEqual(len(self.db.q("SELECT * FROM objectives")), 2)

    def test_real_process_exit_during_queue_restore_and_rollback(self):
        from ai_studio import local_ai
        from ai_studio.process_lock import journal_path, MaintenanceBusy
        jid = local_ai.enqueue(self.cfg, {"kind": "install"}, start=lambda cfg: None)["id"]
        with local_ai.store(self.cfg) as conn:
            conn.execute("UPDATE jobs SET kind='generate', state='done' WHERE id=?", (jid,))
        outputs = local_ai.root(self.cfg) / "outputs"
        outputs.mkdir()
        video = outputs / f"{jid}.mp4"
        video.write_bytes(b"ancienne video")
        backup.make_backup(self.cfg, self.db, "sauv")
        with local_ai.store(self.cfg) as conn:
            conn.execute("UPDATE jobs SET message='etat recent' WHERE id=?", (jid,))
        video.write_bytes(b"video recente")
        self.db.conn.close()
        crashed = self._crash_child("restore", "engine.sqlite.restauration")
        self.assertEqual(crashed.returncode, 73, crashed.stderr)
        self.assertTrue(journal_path(self.cfg.db_path).exists())
        with self.assertRaises(MaintenanceBusy):
            with local_ai.store(self.cfg):
                pass
        crashed_again = self._crash_child("rollback", "local_ai_outputs")
        self.assertEqual(crashed_again.returncode, 73, crashed_again.stderr)
        recovered = self._recover_cli()
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertFalse(journal_path(self.cfg.db_path).exists())
        self.db = DB(self.cfg.db_path)
        self.assertEqual(local_ai.output(self.cfg, jid), b"video recente")
        with local_ai.store(self.cfg) as conn:
            self.assertEqual(conn.execute("SELECT message FROM jobs WHERE id=?", (jid,)).fetchone()[0], "etat recent")

    def test_recovery_refuses_missing_original_and_keeps_marker(self):
        from ai_studio.process_lock import journal_path
        from unittest.mock import patch
        backup.make_backup(self.cfg, self.db, "sauv")
        self.db.conn.close()
        replace = os.replace

        def crash(src, dst):
            if Path(src).name == "workspace.restauration":
                raise SystemExit("interruption")
            return replace(src, dst)
        with patch.object(backup.os, "replace", side_effect=crash):
            with self.assertRaises(SystemExit):
                backup.restore(self.cfg, "sauv")
        marker = journal_path(self.cfg.db_path)
        journal = json.loads(marker.read_text(encoding="utf-8"))
        original = self.cfg.data_dir / "archives" / journal["archive"] / "workspace"
        moved = original.with_name("workspace.test-deplace")
        os.replace(original, moved)
        try:
            with self.assertRaisesRegex(backup.BackupError, "État précédent incomplet"):
                backup.recover_restore(self.cfg)
            self.assertTrue(marker.exists())
        finally:
            os.replace(moved, original)
            backup.recover_restore(self.cfg)
            self.db = DB(self.cfg.db_path)

    def test_offline_backup_refuses_live_connections_and_captures_at_rest(self):
        from ai_studio.process_lock import MaintenanceBusy, acquire
        from unittest.mock import patch
        with self.assertRaisesRegex(backup.BackupError, "arrêter"):
            backup.make_offline_backup(self.cfg, "hors-ligne")
        self.db.conn.close()
        original = backup._file_inventory
        def check_gate(root):
            with self.assertRaises(MaintenanceBusy):
                acquire(self.cfg.db_path)
            return original(root)
        try:
            with patch.object(backup, "_file_inventory", side_effect=check_gate):
                d = backup.make_offline_backup(self.cfg, "hors-ligne")
            self.assertEqual(backup.verify_dir(d), [])
            self.assertEqual(json.loads((d / "manifeste.json").read_text(encoding="utf-8"))["capture"], "offline")
            con = sqlite3.connect(d / "studio.db")
            try:
                self.assertEqual(con.execute("SELECT text FROM objectives").fetchone()[0], "Objectif d'origine")
            finally:
                con.close()
        finally:
            self.db = DB(self.cfg.db_path)

    def test_backup_refuses_open_transaction_without_losing_previous(self):
        d = backup.make_backup(self.cfg, self.db, "sauv")
        self.db.conn.execute("BEGIN")
        try:
            with self.assertRaisesRegex(backup.BackupError, "Transaction SQLite ouverte"):
                backup.make_backup(self.cfg, self.db, "sauv")
        finally:
            self.db.conn.rollback()
        self.assertEqual(backup.verify_dir(d), [])

    def test_same_connection_write_during_capture_refused(self):
        from unittest.mock import patch
        d = backup.make_backup(self.cfg, self.db, "sauv")
        archive = shutil.make_archive
        def changed(*args, **kwargs):
            result = archive(*args, **kwargs)
            if Path(args[0]).name == "livrables":
                self.db.add_objective("Écriture sur la même connexion")
            return result
        with patch.object(backup.shutil, "make_archive", side_effect=changed):
            with self.assertRaisesRegex(backup.BackupError, "Base modifiée"):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify_dir(d), [])

    def test_change_during_verification_prevents_publication(self):
        from unittest.mock import patch
        d = backup.make_backup(self.cfg, self.db, "sauv")
        verify = backup.verify_dir
        def changed(path):
            result = verify(path)
            self.report.write_text("Modifié pendant vérification", encoding="utf-8")
            return result
        with patch.object(backup, "verify_dir", side_effect=changed):
            with self.assertRaisesRegex(backup.BackupError, "Fichiers modifiés"):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify_dir(d), [])

    def test_config_change_during_capture_preserves_previous(self):
        from unittest.mock import patch
        d = backup.make_backup(self.cfg, self.db, "sauv")
        original_config = (d / "config.json").read_bytes()
        archive = shutil.make_archive
        def changed(*args, **kwargs):
            result = archive(*args, **kwargs)
            if Path(args[0]).name == "livrables":
                (self.cfg.root / "config.json").write_text('{"fiction": true}', encoding="utf-8")
            return result
        with patch.object(backup.shutil, "make_archive", side_effect=changed):
            with self.assertRaisesRegex(backup.BackupError, "Configuration modifiée"):
                backup.make_backup(self.cfg, self.db, "sauv")
        self.assertEqual(backup.verify_dir(d), [])
        self.assertEqual((d / "config.json").read_bytes(), original_config)

    def test_prune_keeps_previous_valid_backup_when_newest_is_corrupt(self):
        self.cfg.data["backup"]["keep"] = 3
        old = backup.make_backup(self.cfg, self.db, "a")
        corrupt = backup.make_backup(self.cfg, self.db, "z")
        (corrupt / "studio.db").write_bytes(b"corruption fictive")
        self.cfg.data["backup"]["keep"] = 1
        new = backup.make_backup(self.cfg, self.db, "b")
        self.assertTrue(old.is_dir())
        self.assertTrue(new.is_dir())
        self.assertEqual(backup.verify_dir(old), [])
        self.assertEqual(backup.verify_dir(new), [])
        self.assertTrue(backup.verify_dir(corrupt))

    def test_external_retention_keeps_valid_copy_when_newest_is_corrupt(self):
        self.cfg.data["backup"].update(keep=3, external_dir=str(self.dir / "externe"))
        old = backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, "a"))
        corrupt = backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, "z"))
        (corrupt / "studio.db").write_bytes(b"corruption fictive")
        self.cfg.data["backup"]["keep"] = 1
        new = backup.copy_external(self.cfg, backup.make_backup(self.cfg, self.db, "b"))
        self.assertTrue(old.is_dir())
        self.assertEqual(backup.verify_dir(old), [])
        self.assertEqual(backup.verify_dir(new), [])
        self.assertTrue(backup.verify_dir(corrupt))

    def test_prune_does_not_delete_on_verification_exception(self):
        from unittest.mock import patch
        self.cfg.data["backup"]["keep"] = 3
        old = backup.make_backup(self.cfg, self.db, "a")
        backup.make_backup(self.cfg, self.db, "b")
        self.cfg.data["backup"]["keep"] = 1
        with patch.object(backup, "verify_dir", side_effect=PermissionError("accès indisponible")):
            self.assertEqual(backup.prune(self.cfg), [])
        self.assertEqual(backup.verify_dir(old), [])

    def test_retention_never_removes_just_published_local_or_external_copy(self):
        # Les deux sauvegardes sont saines ; le nom de la seconde se classe avant
        # celui de la première. La publication doit rendre un chemin utilisable.
        self.cfg.data["backup"].update(keep=1, external_dir=str(self.dir / "externe"))
        old = backup.make_backup(self.cfg, self.db, "z")
        old_external = backup.copy_external(self.cfg, old)
        new = backup.make_backup(self.cfg, self.db, "a")
        self.assertEqual(backup.verify_dir(new), [])
        new_external = backup.copy_external(self.cfg, new)
        self.assertEqual(backup.verify_dir(new_external), [])
        self.assertEqual(backup.verify_dir(old), [])
        self.assertEqual(backup.verify_dir(old_external), [])
