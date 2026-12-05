"""Cross-branch recipe: actual pinned native P2 CRM guard on disposable snapshots only."""
from pathlib import Path
import hashlib
import sqlite3
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from test_business_support import SupportTest
from test_business_marketing import MarketingTest

def snapshot(db,path):
    with sqlite3.connect(path) as dest:
        db.conn.backup(dest)
        dest.execute("PRAGMA journal_mode=DELETE")
    # sqlite connection context does not close; explicitly scoped via CPython
    # refcount is not required: close the connection below before inspecting.
    dest.close()
    assert not any(Path(str(path)+suffix).exists() for suffix in ("-wal","-shm","-journal"))

class NativeSupport(unittest.TestCase):
    def test_support_amendment_native_guard(self):
        fixture=SupportTest()
        fixture.setUp()
        try:
            s,o,r=fixture.ready()
            d=s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
            feedback=s.feedback(d["id"],d["digest"],True,"Retour initial fictif",True)
            old=fixture.path.parent/"old.db"
            live=fixture.path.parent/"current.db"
            same=fixture.path.parent/"same.db"
            snapshot(fixture.db,old)
            s.revise(o["id"],0,feedback["digest"],"feedback",{"satisfied":False,"note":"Correction fictive","reason":"Erreur de saisie"},True)
            snapshot(fixture.db,live);snapshot(fixture.db,same)
            code="""
import sys
from pathlib import Path
import ai_studio
from ai_studio.module_native_backup import _crm_check
from ai_studio.module_maintenance import CoordinationError
ai_studio.__path__.insert(0,str(Path(sys.argv[1])/"ai_studio"))
live,saved=map(Path,sys.argv[2:4])
try:
    _crm_check(live,saved)
except CoordinationError as exc:
    if sys.argv[4]!="refuse" or "Preuves CRM divergentes" not in str(exc): raise
else:
    if sys.argv[4]!="accept": raise AssertionError("Historique support divergent accepté")
"""
            hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (old,live,same)}
            for target,expected in ((same,"accept"),(old,"refuse")):
                subprocess.run([sys.executable,"-c",code,str(ROOT),str(live),str(target),expected],
                               cwd=ROOT/".native-support-p2"/"socle",check=True)
            self.assertEqual({p:hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes},hashes)
            for p in hashes:
                self.assertFalse(any(Path(str(p)+s).exists() for s in ("-wal","-shm","-journal")))
        finally:fixture.doCleanups()

    def test_marketing_review_native_guard(self):
        fixture=MarketingTest()
        fixture.setUp()
        try:
            s=fixture.setup_marketing()
            b=fixture.change(s,"brand",fixture.brand(s),"prepared")
            c=fixture.change(s,"campaign",fixture.campaign(s,b),"prepared")
            item=fixture.change(s,"item",fixture.item(s,c),"prepared")
            review=s.review(item["entity_key"],item["revision"],item["digest"],0,None,"draft","Texte fictif","",True)
            old=fixture.path.parent/"old.db"
            live=fixture.path.parent/"current.db"
            same=fixture.path.parent/"same.db"
            snapshot(fixture.db,old)
            s.review(item["entity_key"],item["revision"],item["digest"],1,review["digest"],"approved","Texte fictif","Validation",True)
            snapshot(fixture.db,live);snapshot(fixture.db,same)
            code="""
import sys
from pathlib import Path
import ai_studio
from ai_studio.module_native_backup import _crm_check
from ai_studio.module_maintenance import CoordinationError
ai_studio.__path__.insert(0,str(Path(sys.argv[1])/"ai_studio"))
live,saved=map(Path,sys.argv[2:4])
try:
    _crm_check(live,saved)
except CoordinationError as exc:
    if sys.argv[4]!="refuse" or "Preuves CRM divergentes" not in str(exc): raise
else:
    if sys.argv[4]!="accept": raise AssertionError("Historique marketing divergent accepté")
"""
            hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (old,live,same)}
            for target,expected in ((same,"accept"),(old,"refuse")):
                subprocess.run([sys.executable,"-c",code,str(ROOT),str(live),str(target),expected],
                               cwd=ROOT/".native-support-p2"/"socle",check=True)
            self.assertEqual({p:hashlib.sha256(p.read_bytes()).hexdigest() for p in hashes},hashes)
            for p in hashes:
                self.assertFalse(any(Path(str(p)+s).exists() for s in ("-wal","-shm","-journal")))
        finally:fixture.doCleanups()

if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(NativeSupport)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==2 and not result.skipped else 1)
