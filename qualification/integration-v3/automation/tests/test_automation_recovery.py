"""Offline V10 recovery rehearsal. All stores are disposable fixtures."""
import io
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ai_studio.automation.offline_recovery import FixtureArchive, OfflineRefusal, inspect_offline
from ai_studio.automation.design import Design, sha
from ai_studio.automation.engine import Engine
from ai_studio.automation.library import Library
from ai_studio.automation.connectors import Connectors
from ai_studio.automation.scheduler import Scheduler
from ai_studio.automation.workflows import Repository
from ai_studio.automation.http_api import storage
from test_automation_library import template, values, instance, sources, connector
from test_automation_design import request, decision
from test_automation_business_exchange import fixture
from test_server import ServerBase

class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.workspace=FixtureArchive()
        self.addCleanup(self.workspace._tmp.cleanup)
        self.path=self.workspace.path
        self.repo=Repository(self.path)

    def test_roundtrip_cross_phase_receipts_and_no_reexecution(self):
        rows=sources(self.path)
        c=Connectors(self.path)
        receipts=[]
        from ai_studio.automation.connectors import catalogue
        for spec in catalogue()["connectors"]:
            req=connector(rows[spec["source_action"]]["id"],spec["id"],spec["action"])
            receipts.append((req,c.submit(req)))
        lib=Library(self.path)
        lib.save("demo",0,template(),mode="simulation")
        p=lib.preview("demo",1,values(),mode="simulation")
        body=instance(p)
        created=lib.instantiate("demo",1,body)
        lib.save("demo",1,template("video"),mode="simulation")
        d=Design(self.path)
        proposal=d.propose(request())
        d.decide("series",1,decision(proposal))
        before=inspect_offline(self.path)
        self.assertEqual(before["connector_receipts"],4)
        self.assertFalse(before["global_restore_allowed"])
        archive,digest=self.workspace.capture()
        restored=self.workspace.restore(archive,expected_digest=digest,confirmed=True)
        self.assertEqual(inspect_offline(restored),before)
        self.assertEqual(Library(restored).instantiate("demo",1,body),created)
        for req,expected in receipts:
            self.assertEqual(Connectors(restored).submit(req),expected)
        self.assertEqual(inspect_offline(restored),before)
        self.assertEqual(inspect_offline(self.path),before)
        with self.assertRaises(FileExistsError):
            self.workspace.restore(archive,expected_digest=digest,confirmed=True)

    def test_nonterminal_run_and_pending_design_refused(self):
        wid=self.repo.create(fixture(),author="owner")
        engine=Engine(self.path)
        rid=engine.start(wid,version=1,request_key="run",mode="simulation")
        with self.assertRaises(OfflineRefusal):
            self.workspace.capture()
        engine.cancel(rid)
        design=Design(self.path)
        p=design.propose(request())
        with self.assertRaises(OfflineRefusal):
            self.workspace.capture()
        design.decide("series",1,decision(p,"reject"))
        self.workspace.capture()

    def test_divergent_history_and_digest_refused(self):
        archive,digest=self.workspace.capture()
        with self.assertRaises(OfflineRefusal):
            self.workspace.restore(archive,expected_digest="0"*64,confirmed=True)
        with self.assertRaises(PermissionError):
            self.workspace.restore(archive,expected_digest=digest,confirmed=False)
        self.assertFalse((self.workspace.root/"restored").exists())
        self.repo.create(fixture(),author="owner")
        with self.assertRaises(OfflineRefusal):
            self.workspace.restore(archive,expected_digest=digest,confirmed=True)
        self.assertFalse((self.workspace.root/"restored"/"automation.db").exists())
        self.assertEqual(inspect_offline(self.path)["workflows"],1)

    def test_missing_fixture_restores_only_verified_archive(self):
        wid=self.repo.create(fixture(),author="owner")
        archive,digest=self.workspace.capture()
        # This is the disposable fixture, never a user's database.
        self.path.unlink()
        restored=self.workspace.restore(archive,expected_digest=digest,confirmed=True)
        self.assertFalse(self.path.exists())
        self.assertEqual(Repository(restored).get(wid)["document"],fixture())

    def test_strict_archive_members_and_manifest(self):
        archive,digest=self.workspace.capture()
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            manifest=source.read("manifest.json")
            raw=source.read("automation.db")
        for extra,content in (("../outside",raw),("manifest.json",manifest),("foreign.db",raw)):
            buffer=io.BytesIO()
            with zipfile.ZipFile(buffer,"w") as z:
                z.writestr("manifest.json",manifest)
                z.writestr("automation.db",raw)
                z.writestr(extra,content)
            forged=buffer.getvalue()
            with self.assertRaises(OfflineRefusal):
                self.workspace.restore(forged,expected_digest=sha(forged),confirmed=True)
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w") as z:
            z.writestr("manifest.json",b"{}")
            z.writestr("automation.db",raw)
        with self.assertRaises(OfflineRefusal):
            self.workspace.restore(buffer.getvalue(),expected_digest=sha(buffer.getvalue()),confirmed=True)
        self.assertFalse((self.workspace.root/"restored").exists())

    def test_preflight_refuses_sidecar_schema_and_missing_file(self):
        before=self.path.read_bytes()
        aux=Path(str(self.path)+"-wal")
        aux.write_bytes(b"fixture")
        with self.assertRaises(OfflineRefusal):
            inspect_offline(self.path)
        self.assertEqual(aux.read_bytes(),b"fixture")
        aux.unlink()
        self.assertEqual(self.path.read_bytes(),before)
        absent=self.workspace.root/"absent.db"
        with self.assertRaises(OfflineRefusal):
            inspect_offline(absent)
        self.assertFalse(absent.exists())
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("PRAGMA user_version=9")
        with self.assertRaises(OfflineRefusal):
            inspect_offline(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],9)

    def test_schema_and_semantic_tamper_refused(self):
        wid=self.repo.create(fixture(),author="owner")
        with closing(sqlite3.connect(self.path)) as db,db:
            trigger=db.execute("SELECT sql FROM sqlite_master WHERE name='automation_versions_no_update'").fetchone()[0]
            db.execute("DROP TRIGGER automation_versions_no_update")
            db.execute("UPDATE automation_versions SET digest='bad' WHERE workflow_id=?",(wid,))
            db.execute(trigger)
        with self.assertRaises(OfflineRefusal):
            inspect_offline(self.path)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE unexpected(id INTEGER)")
        with self.assertRaises(OfflineRefusal):
            inspect_offline(self.path)

    def test_interprocess_abrupt_exit_before_commit(self):
        script="""
import os,sqlite3,sys
from ai_studio.automation.workflows import Repository
from ai_studio.automation.design import candidate
p=sys.argv[1]
repo=Repository(p)
db=sqlite3.connect(p,isolation_level=None)
db.execute('PRAGMA foreign_keys=ON')
db.execute('BEGIN IMMEDIATE')
raw,digest=repo._prepare(candidate('research',None))
repo._create(db,raw,digest,'owner')
os._exit(17)
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.path)],capture_output=True,timeout=30)
        self.assertEqual(result.returncode,17,result.stderr)
        # Native SQLite recovery, then a committed write to clear any cold journal.
        self.repo.create(fixture(),author="owner")
        self.assertEqual(inspect_offline(self.path)["workflows"],1)
        archive,digest=self.workspace.capture()
        restored=self.workspace.restore(archive,expected_digest=digest,confirmed=True)
        self.assertEqual(inspect_offline(restored)["workflows"],1)

    def test_ready_schedule_and_uncertain_mock_refused(self):
        from ai_studio.automation.governance import MockGovernance
        from test_automation_governance import graph, grants, limits
        wid=self.repo.create(graph(),author="owner")
        scheduler=Scheduler(self.path)
        schedule=scheduler.create(wid,version=1,request_key="s",definition={"kind":"event","topic":"demo"},mode="simulation")
        schedule=scheduler.control(schedule["id"],action="resume",expected_revision=schedule["revision"])
        with self.assertRaises(OfflineRefusal):
            self.workspace.capture()
        scheduler.control(schedule["id"],action="pause",expected_revision=schedule["revision"])
        owner=MockGovernance(self.path,actor="owner",role="owner")
        operator=MockGovernance(self.path,actor="operator")
        owner.configure(grants(wid),limits(100),expected_revision=0)
        rid=operator.start(wid,version=1,request_key="mock",activity="activity",team="team",agent="agent",mode="simulation")
        engine=Engine(self.path)
        engine.advance(rid)
        op=operator.prepare(rid,maximum_microusd=60)
        oid,h=op["id"],op["digest"]
        owner.decide(oid,h,approve=True)
        operator.reserve(oid,h)
        operator.claim(oid,h)
        operator.uncertain(oid,h)
        engine.cancel(rid)
        with self.assertRaises(OfflineRefusal):
            self.workspace.capture()
        owner.reconcile(oid,h,outcome="settled",actual_microusd=30)
        archive,digest=self.workspace.capture()
        restored=self.workspace.restore(archive,expected_digest=digest,confirmed=True)
        self.assertEqual(inspect_offline(restored)["unresolved_mock_operations"],0)

    def test_separate_fixture_profiles_do_not_share_references(self):
        from ai_studio.automation.workflows import NotFound
        source=sources(self.path)["core.mission"]
        with FixtureArchive() as other:
            with self.assertRaises(NotFound):
                Connectors(other.path).submit(connector(source["id"]))
            self.assertEqual(inspect_offline(other.path)["workflows"],0)
            self.assertEqual(inspect_offline(other.path)["connector_receipts"],0)
        self.assertEqual(inspect_offline(self.path)["workflows"],1)

    def test_native_validator_refuses_ready_schedules(self):
        # Contrat hôte du 05/12/2026 : en pause (état de création, reprise explicite seulement) ou
        # désactivée acceptée ; prête refusée.
        from ai_studio.automation.native_contract import validate_store
        wid=self.repo.create(fixture(),author="owner")
        scheduler=Scheduler(self.path)
        schedule=scheduler.create(wid,version=1,request_key="native",definition={"kind":"event","topic":"demo"},mode="simulation")
        self.assertEqual(inspect_offline(self.path)["non_disabled_schedules"],1)
        self.assertEqual(validate_store(self.path)["non_disabled_schedules"],1)
        ready=scheduler.control(schedule["id"],action="resume",expected_revision=schedule["revision"])
        with self.assertRaises(OfflineRefusal):
            validate_store(self.path)
        scheduler.control(schedule["id"],action="disable",expected_revision=ready["revision"])
        self.assertEqual(validate_store(self.path)["non_disabled_schedules"],0)

    def test_native_validator_refuses_wal_header_without_sidecars(self):
        from ai_studio.automation.native_contract import validate_store
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode=WAL").fetchone()[0],"wal")
        before=self.path.read_bytes()
        with self.assertRaises(OfflineRefusal):
            validate_store(self.path)
        self.assertEqual(self.path.read_bytes(),before)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0],"delete")
        self.assertFalse(validate_store(self.path)["global_restore_allowed"])

    def test_active_writer_blocks_capture(self):
        with closing(sqlite3.connect(self.path,isolation_level=None)) as gate:
            gate.execute("BEGIN IMMEDIATE")
            with self.assertRaises((OfflineRefusal,sqlite3.OperationalError)):
                self.workspace.capture()
            gate.rollback()
        self.workspace.capture()

class RecoveryHttpTest(ServerBase):
    def test_readiness_owner_only_and_no_restore_route(self):
        path="/api/automation/integration-readiness"
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        self.assertEqual(self.req("GET",path,headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        status,result,_=self.req("GET",path)
        self.assertEqual(status,200,result)
        self.assertEqual(result["schema_version"],10)
        self.assertFalse(result["global_restore_allowed"])
        self.assertFalse(result["authorization"])
        self.assertEqual(result["active_runs"],0)
        self.assertEqual(self.req("GET",path+"?path=anything")[0],400)
        headers={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.req("POST",path,{},headers)[0],404)
        self.assertEqual(self.req("POST","/api/automation/restore",{},headers)[0],404)
        self.assertEqual(self.req("POST","/api/automation/backup",{},headers)[0],404)
