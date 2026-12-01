"""Creative H against real, pinned native P2/Studio/Automation/CRM packages.

Run only on disposable CI checkouts and temporary profiles. No host files are
patched; no native validator, financial service or maintenance gate replaced.
"""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest

CLOUD = Path(__file__).resolve().parents[2]
ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

REFS = {
    "studio": ("studio", "446b1110fbcb9e49e812ad11a9c73fd3ca1909ff"),
    "automation": ("automation", "f51433c99926d530b975ccfdb6efc04546571dfc"),
    "business": ("crm", "74ab7b468187671fae3a0ef519bedcd58be59634"),
}


def head(path):
    return subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()


def mount():
    if head(ROOT) != "7e714b45ac0c1a68dae3f1456f0faa60b060e40e":
        raise RuntimeError("Unexpected native P2 reference")
    import ai_studio
    sources = {"multimedia": CLOUD}
    for package, (folder, sha) in REFS.items():
        path = ROOT.parent / folder
        if head(path) != sha:
            raise RuntimeError("Unexpected native module: " + package)
        sources[package] = path
    for package, checkout in sources.items():
        path = checkout / "ai_studio" / package
        name = "ai_studio." + package
        if name in sys.modules:
            raise RuntimeError("Unexpected preloaded package: " + name)
        spec = importlib.util.spec_from_file_location(name, path / "__init__.py",
                submodule_search_locations=[str(path)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        setattr(ai_studio, package, module)
    print("Native H pins:", head(ROOT), head(CLOUD), REFS, flush=True)


mount()
from ai_studio import auth, backup, medias, module_native_backup as native
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy
from ai_studio.studio.repository import Store, EMPTY_LICENSE
from ai_studio.studio.integration import transfer_media, inspect_creative_bundle
from ai_studio.studio.mission import bind_owner, bind_order_owner
from ai_studio.studio.models import StudioError
from ai_studio.studio.provenance import history
from ai_studio.automation.workflows import Repository as AutomationRepository
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.catalog import AUDIO_FORMAT
from ai_studio.multimedia.contracts import Request, Conflict, InvalidRequest
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.studio_source import (verified_media_reference, revalidate_reference,
    verify_native_bundle_reference, verify_native_bundle_references)
from ai_studio.multimedia.source_authorization import authorize_source, revoke_source, authorized_source
from test_core import Base


def automation_document():
    def node(id, kind, config):
        return {"id": id, "type": kind, "type_version": 1, "config": config,
                "position": {"x": 0, "y": 0}}
    return {"schema_version": 1, "name": "Fixture", "description": "", "autonomy": 3, "enabled": False,
            "nodes": [node("start", "trigger.manual", {}),
                      node("research", "agent.task", {"agent_id": "recherche", "instruction": "Fictif"}),
                      node("review", "control.approval", {"action": "accept_draft"})],
            "edges": [{"from": "start", "output": "event", "to": "research", "input": "trigger"},
                      {"from": "research", "output": "result", "to": "review", "input": "document"}],
            "budget": {"currency": "USD", "max_run_microusd": 0, "max_day_microusd": 0,
                       "max_month_microusd": 0, "max_step_microusd": 0},
            "limits": {"max_steps": 10, "max_iterations": 0, "max_parallel_steps": 1,
                       "max_duration_seconds": 300, "max_retries": 0}}


class NativeCreativeH(Base):
    def setUp(self):
        super().setUp()
        self.cfg.data["budget"].update(daily_usd=5, monthly_usd=5, per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"] = 5
        self.store = Store(self.cfg)
        self.project = self.store.create("Mission fictive")
        self.objective = self.db.add_objective("Fictif")
        bind_owner(self.cfg, self.store, self.db, self.project["id"], self.objective, confirmed=True)
        # Genuine legacy Studio provenance and license, distinct from Creative.
        image = self.cfg.data_dir / "medias" / "independent.png"
        image.parent.mkdir(exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=c=red:s=64x64", "-frames:v", "1", "-threads", "1", str(image)],
                       check=True, capture_output=True, timeout=30)
        mid = medias.register(self.cfg, self.db, image, "Fixture", "", "fixture", status="approved")
        row = self.db.one("SELECT sha256,updated_at FROM medias WHERE id=?", (mid,))
        self.asset = transfer_media(self.cfg, self.store, self.db,
                    {"version": 2, "kind": "socle_image", "id": mid,
                     "sha256": row["sha256"], "updated_at": row["updated_at"]})["asset"]
        self.store.set_license(self.asset["id"], dict(EMPTY_LICENSE, status="owned", holder="Fixture"),
                               EMPTY_LICENSE, expected_version=1)
        self.auto = AutomationRepository(self.cfg.data_dir / "automation.db")
        self.wid = self.auto.create(automation_document(), author="owner")
        self.cloud = Repository(self.cfg.data_dir / "multimedia" / "jobs.sqlite3")
        service = Service(self.cloud)
        self.refs = []
        requests = (
            Request("demo", "demo-video", "text_to_video", "Fixture", 2, "16:9"),
            Request("demo", "demo-image", "text_to_image", "Fixture", 1, "1:1"),
            Request("elevenlabs", "fixture-tts", "text_to_speech", "Fixture", 2, AUDIO_FORMAT, "fixture-voice-a"),
        )
        for i, request in enumerate(requests):
            job = service.create("h-" + str(i), request)
            jid = job["id"]
            self.cloud.request_approval(jid)
            self.cloud.approve_demo(jid, job["request_hash"], "h-approval-" + str(i))
            service.submit_next(jid)
            service.poll(jid)
            self.assertEqual(service.poll(jid)["state"], "succeeded")
            self.assertEqual(service.download(jid)["state"], "verified")
            self.refs.append(verified_media_reference(self.cloud, jid))
        # Actual terminal R05 receipt, distinct from all zero-cost media.
        adapter = FinanceAdapter(self.cfg, self.db, self.cloud)
        task = self.db.add_task("Mission financière fictive", "creative", objective_id=self.objective)
        paid = self.cloud.create_runway_simulation("native-finance",
                    Request("runway", "gen4.5", "text_to_video", "Fixture", 2, "16:9"))
        self.quote = adapter.prepare(paid["id"], task)
        adapter.authorize(self.quote.job_id, self.quote.fingerprint, confirmed=True, session=auth.get_key(self.cfg))
        adapter.reserve(self.quote.job_id, self.quote.fingerprint)
        adapter.settle(self.quote.job_id, self.quote.fingerprint, 120000)
        self.cloud.cancel_local(paid["id"])

    def snapshot(self):
        self.db.conn.close()
        return native.capture(self.cfg, "bundle")

    def move_stores(self):
        preserved = self.dir / "preserved"
        preserved.mkdir()
        for key in native.TARGETS:
            (self.cfg.data_dir / key).rename(preserved / key)

    def verify_restored(self):
        self.assertEqual(Store(self.cfg).get(self.project["id"]), self.project)
        with Store(self.cfg).transaction() as conn:
            record = history(conn, self.asset["id"])
            self.assertEqual(len(record["versions"]), 2)
            self.assertEqual(record["versions"][-1]["license"]["status"], "owned")
        self.assertEqual(AutomationRepository(self.cfg.data_dir / "automation.db").get(self.wid)["document"],
                         automation_document())
        reopened = Repository(self.cloud.path)
        for ref in self.refs:
            self.assertEqual(revalidate_reference(reopened, ref), ref)
            self.assertEqual(len(reopened.media_history(ref["id"])), 1)
        self.db = DB(self.cfg.db_path)
        adapter = FinanceAdapter(self.cfg, self.db, reopened)
        self.assertEqual(adapter.status(self.quote.job_id, self.quote.fingerprint)["financial_state"], "settled")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 1)
        with self.assertRaises(Conflict):
            adapter.reserve(self.quote.job_id, self.quote.fingerprint)

    def test_native_roundtrip_three_formats_and_receipt(self):
        dest, digest = self.snapshot()
        self.assertEqual(native.verify(self.cfg, "bundle", digest)["stores"], list(native.TARGETS))
        before = native._inventory(dest)
        for ref in self.refs:
            self.assertEqual(verify_native_bundle_reference(self.cfg, "bundle", digest, ref), ref)
        self.assertEqual(native._inventory(dest), before)
        with self.assertRaises(CoordinationError):
            verify_native_bundle_reference(self.cfg, "bundle", "0" * 64, self.refs[0])
        with self.assertRaisesRegex(Conflict, "stale_creative_reference"):
            verify_native_bundle_reference(self.cfg, "bundle", digest, dict(self.refs[0], sha256="a" * 64))
        common_hash = backup._sha256(self.cfg.db_path)
        with self.assertRaisesRegex(CoordinationError, "existant"):
            native.restore_missing(self.cfg, "bundle", digest, confirmed=True)
        self.move_stores()
        self.assertEqual(native.restore_missing(self.cfg, "bundle", digest, confirmed=True), list(native.TARGETS))
        self.assertEqual(backup._sha256(self.cfg.db_path), common_hash)
        self.verify_restored()

    def test_studio_native_refusal_even_with_bound_mission(self):
        before = self.store.media_list()
        for ref in self.refs:
            with self.assertRaises(StudioError):
                transfer_media(self.cfg, self.store, self.db, ref)
        self.assertEqual(self.store.media_list(), before)
        self.assertEqual(self.store.get(self.project["id"]), self.project)
        with self.store.transaction() as conn:
            self.assertEqual(len(history(conn, self.asset["id"])["versions"]), 2)
        for ref in self.refs:
            self.assertEqual(revalidate_reference(self.cloud, ref), ref)

    def test_native_crash_recovery_then_restore(self):
        dest, digest = self.snapshot()
        before = backup._sha256(self.cfg.db_path)
        self.move_stores()
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(ROOT),
                            "--crash", str(self.dir), digest], capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 83, p.stderr)
        with self.assertRaises(MaintenanceBusy):
            DB(self.cfg.db_path)
        with self.assertRaises(MaintenanceBusy):
            verify_native_bundle_references(self.cfg, "bundle", digest, self.refs)
        with self.assertRaises(Conflict):
            Repository(self.cloud.path)
        keep = backup.recover_restore(self.cfg)
        self.assertTrue((keep / "studio-arrangement.restauration-interrompue").is_dir())
        self.assertFalse(any((self.cfg.data_dir / k).exists() for k in native.TARGETS))
        self.assertEqual(native.restore_missing(self.cfg, "bundle", digest, confirmed=True), list(native.TARGETS))
        self.assertEqual(backup._sha256(self.cfg.db_path), before)
        self.verify_restored()

    def test_batch_reference_group_exact_and_immutable(self):
        dest, digest = self.snapshot()
        before = native._inventory(dest)
        ordered = list(reversed(self.refs))
        self.assertEqual(verify_native_bundle_references(self.cfg, "bundle", digest, ordered), ordered)
        for group in ([], [self.refs[0]] * 2, tuple(self.refs), [self.refs[0]] * 33):
            with self.assertRaisesRegex(InvalidRequest, "invalid_creative_reference_group"):
                verify_native_bundle_references(self.cfg, "bundle", digest, group)
        stale = [self.refs[0], dict(self.refs[1], revision=self.refs[1]["revision"] + 1), self.refs[2]]
        with self.assertRaisesRegex(Conflict, "stale_creative_reference"):
            verify_native_bundle_references(self.cfg, "bundle", digest, stale)
        self.assertEqual(native._inventory(dest), before)
        self.assertEqual(verify_native_bundle_references(self.cfg, "bundle", digest, self.refs), self.refs)
        # Archive inspection can never recreate a live missing store.
        self.move_stores()
        self.assertEqual(verify_native_bundle_references(self.cfg, "bundle", digest, self.refs), self.refs)
        self.assertFalse(any((self.cfg.data_dir / k).exists() for k in native.TARGETS))
        self.assertEqual(native._inventory(dest), before)

    def test_missing_live_store_cannot_be_reinitialized_before_native_restore(self):
        dest, digest = self.snapshot()
        before = native._inventory(dest)
        common_hash = backup._sha256(self.cfg.db_path)
        self.move_stores()
        # A new owner-session facade also constructs Repository; it must
        # fail before creating a directory or a new jobs database.
        for operation in (lambda: Repository(self.cloud.path),
                          lambda: self.cloud.get(self.refs[0]["id"]),
                          lambda: self.cloud.list_jobs()):
            with self.assertRaisesRegex(Conflict, "cloud_storage_recovery_required"):
                operation()
        self.assertFalse(self.cloud.path.parent.exists())
        self.assertEqual(native._inventory(dest), before)
        self.assertEqual(verify_native_bundle_references(self.cfg, "bundle", digest, self.refs), self.refs)
        self.assertEqual(native.restore_missing(self.cfg, "bundle", digest, confirmed=True), list(native.TARGETS))
        self.assertEqual(backup._sha256(self.cfg.db_path), common_hash)
        self.verify_restored()

    def test_owner_source_authorization_exact_scope_and_bytes(self):
        import hashlib
        pid = self.project["id"]
        session = auth.get_key(self.cfg)
        other = self.store.create("Autre mission")
        bind_owner(self.cfg, self.store, self.db, other["id"], self.db.add_objective("Autre"), confirmed=True)
        before = self.store.media_list(), self.store.get(pid)
        for ref in self.refs:
            with self.assertRaisesRegex(Conflict, "source_owner_confirmation_required"):
                authorize_source(self.cfg, self.store, self.db, self.cloud, pid, ref,
                                 expected_version=0, session="invalid", confirmed=True)
            record = authorize_source(self.cfg, self.store, self.db, self.cloud, pid, ref,
                                      expected_version=0, session=session, confirmed=True)
            self.assertEqual((record["version"],record["state"],record["rights_granted"]), (1,"authorized",False))
            with self.assertRaisesRegex(Conflict, "source_authorization_already_exists"):
                authorize_source(self.cfg, self.store, self.db, self.cloud, pid, ref,
                                 expected_version=0, session=session, confirmed=True)
            for wrong_pid, wrong_ref, version in ((other["id"],ref,1),(pid,dict(ref,sha256="a"*64),1),(pid,ref,2)):
                with self.assertRaises(Conflict):
                    with authorized_source(self.cfg,self.store,self.db,self.cloud,wrong_pid,wrong_ref,
                                           expected_version=version,session=session):
                        self.fail("Unexpected bytes")
            with authorized_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=1,session=session) as (proof,data):
                self.assertEqual(proof,record)
                self.assertEqual(hashlib.sha256(data).hexdigest(),ref["sha256"])
                self.assertEqual(len(data),ref["size_bytes"])
            with self.assertRaises(StudioError):
                transfer_media(self.cfg,self.store,self.db,ref)
        self.assertEqual((self.store.media_list(),self.store.get(pid)),before)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)
        dest,digest=self.snapshot()
        self.db=DB(self.cfg.db_path)
        self.assertEqual(inspect_creative_bundle(self.cfg,self.store,self.db,pid,"bundle",digest,self.refs,
                         confirmed=True)["transfer_allowed"],False)
        self.assertEqual(verify_native_bundle_references(self.cfg,"bundle",digest,self.refs),self.refs)

    def test_revocation_terminal_and_old_bundle_cannot_restore(self):
        pid=self.project["id"]
        ref=self.refs[1]
        session=auth.get_key(self.cfg)
        authorize_source(self.cfg,self.store,self.db,self.cloud,pid,ref,
                         expected_version=0,session=session,confirmed=True)
        _,old_digest=self.snapshot()
        self.db=DB(self.cfg.db_path)
        self.db.run("UPDATE objectives SET status='paused' WHERE id=?",(self.objective,))
        with self.assertRaisesRegex(Conflict,"source_mission_scope_required"):
            with authorized_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=1,session=session):
                self.fail("Paused mission")
        revoked=revoke_source(self.cfg,self.db,ref,expected_version=1,session=session,confirmed=True)
        self.assertEqual((revoked["version"],revoked["state"]),(2,"revoked"))
        self.db.run("UPDATE objectives SET status='active' WHERE id=?",(self.objective,))
        with self.assertRaises(Conflict):
            authorize_source(self.cfg,self.store,self.db,self.cloud,pid,ref,
                             expected_version=0,session=session,confirmed=True)
        self.db.conn.close()
        _,new_digest=native.capture(self.cfg,"revoked")
        self.move_stores()
        with self.assertRaisesRegex(CoordinationError,"Historique commun divergent"):
            native.restore_missing(self.cfg,"bundle",old_digest,confirmed=True)
        self.assertFalse(any((self.cfg.data_dir/k).exists() for k in native.TARGETS))
        self.assertEqual(native.restore_missing(self.cfg,"revoked",new_digest,confirmed=True),list(native.TARGETS))
        self.verify_restored()
        with self.assertRaisesRegex(Conflict,"stale_source_authorization"):
            with authorized_source(self.cfg,Store(self.cfg),self.db,Repository(self.cloud.path),pid,ref,
                                   expected_version=1,session=session):
                self.fail("Revoked bytes")

    def test_corrupt_source_refusal_and_revoke_without_bytes(self):
        from ai_studio.multimedia.source_authorization import PREFIX, validate_archived_authorizations
        pid=self.project["id"]
        session=auth.get_key(self.cfg)
        for ref,ext in zip(self.refs,("mp4","png","wav")):
            path=self.cloud.path.with_name(self.cloud.path.name+".media") / ref["token"] / ("result."+ext)
            original=path.read_bytes()
            job_before=self.cloud.get(ref["id"]),self.cloud.history(ref["id"]),self.cloud.media_history(ref["id"])
            path.write_bytes(b"fixture invalid media")
            with self.assertRaisesRegex(Conflict,"creative_source_integrity"):
                authorize_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=0,
                                 session=session,confirmed=True)
            self.assertIsNone(self.db.kv_get(PREFIX+ref["id"]))
            self.assertEqual(path.read_bytes(),b"fixture invalid media")
            path.write_bytes(original)
            record=authorize_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=0,
                                    session=session,confirmed=True)
            raw=self.db.kv_get(PREFIX+ref["id"])
            path.write_bytes(b"fixture invalid media")
            with self.assertRaisesRegex(Conflict,"creative_source_integrity"):
                with authorized_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=1,session=session):
                    self.fail("Corrupt bytes released")
            # Exercise the actual archive authorization validator with an
            # offline copy of this store. No live profile/archive is repaired.
            import shutil
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as temp:
                root=Path(temp)/"multimedia"
                shutil.copytree(self.cloud.path.parent,root)
                with self.assertRaisesRegex(Conflict,"source_authorization_archive_integrity"):
                    validate_archived_authorizations(root,self.db.conn)
            self.assertEqual(self.db.kv_get(PREFIX+ref["id"]),raw)
            self.assertEqual(revoke_source(self.cfg,self.db,ref,expected_version=1,session=session,
                                          confirmed=True),dict(record,version=2,state="revoked"))
            self.assertEqual(path.read_bytes(),b"fixture invalid media")
            self.assertEqual((self.cloud.get(ref["id"]),self.cloud.history(ref["id"]),
                              self.cloud.media_history(ref["id"])),job_before)
            path.write_bytes(original)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

    def test_common_cas_concurrent_consent_and_revocation(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from contextlib import closing
        import sqlite3
        import hashlib
        from ai_studio.multimedia.source_authorization import PREFIX
        ref=self.refs[1]
        pid=self.project["id"]
        session=auth.get_key(self.cfg)
        ready=Barrier(2,timeout=30)

        def consent():
            db=DB(self.cfg.db_path)
            try:
                store=Store(self.cfg)
                repo=Repository(self.cloud.path)
                ready.wait()
                try:
                    record=authorize_source(self.cfg,store,db,repo,pid,ref,expected_version=0,
                                            session=session,confirmed=True)
                    return ("authorized",record)
                except Conflict as exc:
                    return (str(exc),None)
            finally:
                db.conn.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(consent) for _ in range(2)]
            results=[f.result(timeout=90) for f in futures]
        self.assertEqual(sorted(x[0] for x in results),["authorized","source_authorization_already_exists"])
        record=next(x[1] for x in results if x[0]=="authorized")
        raw=self.db.kv_get(PREFIX+ref["id"])
        # Real SQLite reservation held throughout delivery of bounded bytes.
        # A second connection cannot take a writer reservation in this scope.
        with authorized_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=1,
                               session=session) as (proof,data):
            self.assertEqual(proof,record)
            self.assertEqual(hashlib.sha256(data).hexdigest(),ref["sha256"])
            with closing(sqlite3.connect(self.cfg.db_path,timeout=0,isolation_level=None)) as other:
                with self.assertRaisesRegex(sqlite3.OperationalError,"locked"):
                    other.execute("BEGIN IMMEDIATE")
            self.assertEqual(self.db.kv_get(PREFIX+ref["id"]),raw)
        # Explicit owner revocation through a separate native connection
        # can now commit once; it is not replayed by the read operation.
        other_db=DB(self.cfg.db_path)
        try:
            revoked=revoke_source(self.cfg,other_db,ref,expected_version=1,session=session,confirmed=True)
            self.assertEqual(revoked,dict(record,version=2,state="revoked"))
            with self.assertRaisesRegex(Conflict,"stale_source_authorization"):
                revoke_source(self.cfg,other_db,ref,expected_version=1,session=session,confirmed=True)
        finally:
            other_db.conn.close()
        with self.assertRaisesRegex(Conflict,"stale_source_authorization"):
            with authorized_source(self.cfg,self.store,self.db,self.cloud,pid,ref,expected_version=1,session=session):
                self.fail("Revoked bytes")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

    def test_tampered_bundle_refused_without_restoration(self):
        dest, digest = self.snapshot()
        ref = self.refs[1]
        path = dest / "multimedia" / "jobs.sqlite3.media" / ref["token"] / "result.png"
        path.write_bytes(b"tamper")
        with self.assertRaises(CoordinationError):
            verify_native_bundle_reference(self.cfg, "bundle", digest, ref)
        self.assertEqual(path.read_bytes(), b"tamper")
        self.assertTrue(self.cloud.path.is_file())


class NativeUnboundSourceH(Base):
    def test_order_first_binding_and_lost_profile_refusal(self):
        from ai_studio.db import iso
        from ai_studio.multimedia.recovery_guard import KEY, marker_path, check_binding, assert_before_db_open, assert_legacy_restore_allowed
        store=Store(self.cfg)
        project=store.create("Commande fictive")
        pid=project["id"]
        stamp=iso()
        self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at,stage) VALUES (?,?,?,?,?,?,?,?)",
                    ("source-order",stamp,1,"EUR","fixture@example.invalid",0,stamp,"a_livrer"))
        order=self.db.one("SELECT rowid FROM sales WHERE id='source-order'")[0]
        scope=bind_order_owner(self.cfg,store,self.db,pid,order,confirmed=True)
        cloud=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        service=Service(cloud)
        job=service.create("first-source",Request("demo","demo-image","text_to_image","Fixture",1,"1:1"))
        jid=job["id"]
        cloud.request_approval(jid)
        cloud.approve_demo(jid,job["request_hash"],"first-source-approval")
        service.submit_next(jid)
        service.poll(jid)
        self.assertEqual(service.poll(jid)["state"],"succeeded")
        self.assertEqual(service.download(jid)["state"],"verified")
        ref=verified_media_reference(cloud,jid)
        session=auth.get_key(self.cfg)
        marker=marker_path(self.cfg)
        self.assertFalse(marker.exists())
        with self.assertRaises(Conflict):
            authorize_source(self.cfg,store,self.db,cloud,pid,ref,expected_version=0,
                             session=session,confirmed=False)
        self.assertFalse(marker.exists())
        self.assertIsNone(self.db.kv_get(KEY))
        record=authorize_source(self.cfg,store,self.db,cloud,pid,ref,expected_version=0,
                                session=session,confirmed=True)
        self.assertEqual(record["binding"],scope)
        self.assertEqual(check_binding(self.cfg,self.db.conn),self.db.kv_get(KEY))
        with authorized_source(self.cfg,store,self.db,cloud,pid,ref,expected_version=1,session=session) as (proof,data):
            self.assertEqual(proof,record)
            self.assertEqual(len(data),ref["size_bytes"])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0],0)
        self.db.run("UPDATE sales SET stage='livree' WHERE rowid=?",(order,))
        with self.assertRaisesRegex(Conflict,"source_mission_scope_required"):
            with authorized_source(self.cfg,store,self.db,cloud,pid,ref,expected_version=1,session=session):
                self.fail("Closed order")
        revoked=revoke_source(self.cfg,self.db,ref,expected_version=1,session=session,confirmed=True)
        self.assertEqual(revoked["state"],"revoked")
        # Simulate the loss of both profile identifiers in a disposable profile
        # with no financial history. The surviving source history must veto a
        # fresh binding and a legacy common restore, even after store loss.
        marker.rename(marker.with_name("preserved-source-binding"))
        self.db.run("DELETE FROM kv WHERE k=?",(KEY,))
        cloud.path.parent.rename(self.cfg.data_dir/"preserved-source-store")
        with self.assertRaisesRegex(Conflict,"creative_financial_recovery_required"):
            check_binding(self.cfg,self.db.conn,allow_unbound=True)
        with self.assertRaisesRegex(Conflict,"creative_financial_recovery_required"):
            assert_before_db_open(self.cfg)
        with self.assertRaisesRegex(Conflict,"creative_common_restore_forbidden"):
            assert_legacy_restore_allowed(self.cfg)
        self.assertFalse(marker.exists())
        self.assertFalse(cloud.path.parent.exists())
        with self.assertRaisesRegex(Conflict,"cloud_storage_recovery_required"):
            Repository(cloud.path)
        self.assertFalse(cloud.path.parent.exists())
        self.assertFalse(marker.exists())
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] == "--crash":
        cfg = load_config(Path(sys.argv[3]))
        original = os.rename
        def crash(source, dest):
            if Path(source).name == "multimedia.restauration":
                os._exit(83)
            return original(source, dest)
        # The same fault injection technique as the qualified native P2 recipe:
        # interrupt publication, not validation or maintenance.
        native.os.rename = crash
        native.restore_missing(cfg, "bundle", sys.argv[4], confirmed=True)
        raise SystemExit(84)
    program = unittest.main(argv=[sys.argv[0]], verbosity=2, exit=False)
    result = program.result
    if result.testsRun != 11 or result.skipped:
        raise SystemExit("Native Creative H: eleven tests required without skips")
    raise SystemExit(0 if result.wasSuccessful() else 1)
