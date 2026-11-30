"""Propositions et approbations persistantes ; application dans SQLite Studio."""
from contextlib import contextmanager, ExitStack
import copy
import json
import threading

from ..models import Conflict, Missing, ident, integer, label, require, validate
from ..repository import asset_license, stamp, uid
from ..templates.models import ALLOWED_LICENSES, fingerprint as template_fingerprint
from ..stream import verified_blob
from ..file_identity import descriptor_identity, verify_path
from .models import (MAX_BYTES, MAX_DURATION, MAX_PROPOSALS, build, canonical, digest,
                     end_ticks, selected_ids)
from .providers import LocalSimulation

SLOTS=threading.BoundedSemaphore(2)


def fingerprint(asset):
    return {**template_fingerprint(asset), **{k:asset[k] for k in ('width','height','codec')}}


class Arrangement:
    def __init__(self,store,provider=None):
        self.store=store
        self.provider=provider if provider is not None else LocalSimulation()

    @contextmanager
    def transaction(self):
        with self.store.transaction(True) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS studio_arrangements(
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES studio_projects(id),
                revision INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','applied')),
                created TEXT NOT NULL, approved TEXT, rejected TEXT, applied TEXT,
                applied_revision INTEGER)""")
            yield conn

    def _row(self,conn,pid,aid):
        self.store.row(conn,pid)
        row=conn.execute("SELECT * FROM studio_arrangements WHERE id=? AND project_id=?",
                         (ident(aid),pid)).fetchone()
        if row is None:
            raise Missing("Proposition introuvable")
        require(digest(row["payload"])==row["digest"],"Proposition altérée")
        return dict(row)

    @staticmethod
    def _public(row,detail=True):
        result={k:v for k,v in row.items() if k!="payload"}
        if detail:
            result.update(json.loads(row["payload"]))
        return result

    def list(self,pid):
        with self.transaction() as conn:
            self.store.row(conn,pid)
            return [self._public(dict(r),False) for r in conn.execute(
                "SELECT * FROM studio_arrangements WHERE project_id=? ORDER BY created DESC,id",(pid,))]

    def get(self,pid,aid):
        with self.transaction() as conn:
            return self._public(self._row(conn,pid,aid))

    def _check(self,conn,expected):
        assets=self.store.assets(conn)
        for aid,record in expected.items():
            require(aid in assets and fingerprint(assets[aid])==record["fingerprint"],"Média modifié")
            require(asset_license(conn,aid)==record["license"] and record["license"]["status"] in ALLOWED_LICENSES,
                    "Droits du média modifiés ou insuffisants")
        return assets

    @contextmanager
    def _verify(self,expected):
        require(sum(x["fingerprint"]["size"] for x in expected.values())<=MAX_BYTES,"Quota d’analyse dépassé")
        if not SLOTS.acquire(blocking=False):
            raise Conflict("Analyse locale occupée")
        try:
            with ExitStack() as stack:
                verified={}
                for aid,record in expected.items():
                    stream,asset,identity=stack.enter_context(verified_blob(self.store,aid))
                    require(fingerprint(asset)==record["fingerprint"],"Média modifié")
                    verified[aid]=(stream,asset,identity)
                yield verified
        finally:
            SLOTS.release()

    def _recheck(self,conn,expected,verified):
        assets=self._check(conn,expected)
        for aid,(stream,asset,identity) in verified.items():
            require(descriptor_identity(stream.fileno())==identity,"Fichier modifié")
            verify_path(self.store.blobs/(asset["sha256"]+asset["suffix"]),identity)
        return assets

    def propose(self,pid,revision,brief,duration,ids):
        brief=label(brief,1000)
        integer(duration,1,MAX_DURATION)
        ids=selected_ids(ids)
        with self.transaction() as conn:
            self.store._expect(self.store.row(conn,pid),revision)
            before=self.store.current(conn,pid)["document"]
            require(not before["archived"],"Projet archivé")
            assets=self.store.assets(conn)
            expected={}
            analysis=[]
            for aid in ids:
                require(aid in assets,"Média inconnu")
                a=assets[aid]
                rights=asset_license(conn,aid)
                require(rights["status"] in ALLOWED_LICENSES,"Droits déclarés insuffisants")
                expected[aid]={"fingerprint":fingerprint(a),"license":rights}
                analysis.append({k:a[k] for k in ("id","kind","duration_ticks","width","height","codec","size")})
                analysis[-1]["license_status"]=rights["status"]
            require(conn.execute("SELECT COUNT(*) FROM studio_arrangements").fetchone()[0]<MAX_PROPOSALS,
                    "Limite de propositions atteinte")
        with self._verify(expected) as verified:
            # Aucun accès au Store, chemin, fichier brut ou secret transmis.
            context={"brief":brief,"duration_ticks":duration,"end_ticks":end_ticks(before),
                     "settings":copy.deepcopy(before["settings"]),"media":analysis}
            try:
                plan=self.provider.propose(copy.deepcopy(context))
            except Exception:
                raise Conflict("Fournisseur d’arrangement indisponible") from None
            after,used=build(before,plan,assets,ids,duration)
            aid=uid()
            payload=canonical({"proposal_id":aid,"source_project":pid,"source_revision":revision,
                               "provider":"simulation_locale" if type(self.provider) is LocalSimulation else "interface_injectee",
                               "brief":brief,"duration_ticks":duration,"analysis":analysis,
                               "before":before,"after":after,"media":{a:expected[a] for a in ids if a in used}})
            with self.transaction() as conn:
                self.store._expect(self.store.row(conn,pid),revision)
                self._recheck(conn,expected,verified)
                require(conn.execute("SELECT COUNT(*) FROM studio_arrangements").fetchone()[0]<MAX_PROPOSALS,
                        "Limite de propositions atteinte")
                conn.execute("INSERT INTO studio_arrangements VALUES(?,?,?,?,?,'pending',?,NULL,NULL,NULL,NULL)",
                             (aid,pid,revision,payload,digest(payload),stamp()))
                return self._public(self._row(conn,pid,aid))

    def _decision(self,conn,pid,aid,revision,token,statuses):
        row=self._row(conn,pid,aid)
        integer(revision,1,2**63-2)
        if row["revision"]!=revision or row["digest"]!=token or row["status"] not in statuses:
            raise Conflict("Proposition, empreinte ou état obsolète")
        payload=json.loads(row["payload"])
        require(payload["proposal_id"]==aid and payload["source_project"]==pid and payload["source_revision"]==revision,
                "Proposition incohérente")
        return row,payload

    def approve(self,pid,aid,revision,token):
        with self.transaction() as conn:
            row,payload=self._decision(conn,pid,aid,revision,token,("pending",))
            self.store._expect(self.store.row(conn,pid),revision)
            self._check(conn,payload["media"])
            conn.execute("UPDATE studio_arrangements SET status='approved',approved=? WHERE id=?",(stamp(),aid))
            return self._public(self._row(conn,pid,aid))

    def reject(self,pid,aid,revision,token):
        with self.transaction() as conn:
            self._decision(conn,pid,aid,revision,token,("pending","approved"))
            conn.execute("UPDATE studio_arrangements SET status='rejected',rejected=? WHERE id=?",(stamp(),aid))
            return self._public(self._row(conn,pid,aid))

    def apply(self,pid,aid,revision,token):
        with self.transaction() as conn:
            row,payload=self._decision(conn,pid,aid,revision,token,("approved",))
            self.store._expect(self.store.row(conn,pid),revision)
            self._check(conn,payload["media"])
        with self._verify(payload["media"]) as verified:
            with self.transaction() as conn:
                row,current=self._decision(conn,pid,aid,revision,token,("approved",))
                self.store._expect(self.store.row(conn,pid),revision)
                assets=self._recheck(conn,current["media"],verified)
                require(self.store.current(conn,pid)["document"]==current["before"],"Montage source modifié")
                validate(current["after"],assets)
                project=self.store._change(conn,pid,revision,"save",current["after"])
                require(project["revision"]==revision+1,"Proposition sans modification")
                conn.execute("UPDATE studio_arrangements SET status='applied',applied=?,applied_revision=? WHERE id=?",
                             (stamp(),project["revision"],aid))
                return {"project":project,"proposal":self._public(self._row(conn,pid,aid))}
