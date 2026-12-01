"""Catalogue et projets dans une même transaction SQLite ; versions append-only."""
from ..cooperation import store_operation
from contextlib import ExitStack, contextmanager
import json
import threading

from ..models import Conflict, Missing, ident, integer, label, require
from ..repository import asset_license, stamp, uid
from ..stream import verified_blob
from ..file_identity import descriptor_identity, verify_path
from .models import (ALLOWED_LICENSES, MAX_TEMPLATES, MAX_VERSIONS, category, fingerprint,
                     freeze, instantiate)

VERIFY_SLOTS=threading.BoundedSemaphore(2)


def ensure_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_templates(
        id TEXT PRIMARY KEY, head INTEGER NOT NULL, created TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_template_versions(
        template_id TEXT NOT NULL REFERENCES studio_templates(id), version INTEGER NOT NULL,
        name TEXT NOT NULL, category TEXT NOT NULL, source_project TEXT NOT NULL,
        source_revision INTEGER NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL,
        PRIMARY KEY(template_id,version))""")



class Catalog:
    def __init__(self,store):
        self.store=store

    @contextmanager
    def transaction(self):
        # Tables additives, contrat de stockage propre à G1. Aucun changement de user_version B.
        with self.store.transaction(True) as conn:
            ensure_schema(conn)
            yield conn

    @staticmethod
    def _head(conn,tid):
        row=conn.execute("SELECT * FROM studio_templates WHERE id=?",(ident(tid),)).fetchone()
        if row is None:
            raise Missing("Template introuvable")
        return row["head"]

    @staticmethod
    def _version(conn,tid,version):
        row=conn.execute("SELECT * FROM studio_template_versions WHERE template_id=? AND version=?",
                         (ident(tid),integer(version,1,MAX_VERSIONS))).fetchone()
        if row is None:
            raise Missing("Version de template introuvable")
        return dict(row)

    @staticmethod
    def _public(row,detail=False):
        result={k:v for k,v in row.items() if k!="payload"}
        data=json.loads(row["payload"])
        result["parameter_count"]=len(data["parameters"])
        if detail:
            result["parameters"]=data["parameters"]
            result["document"]=data["document"]
        return result

    def list(self,search="",group=""):
        require(isinstance(search,str) and len(search)<=120,"Recherche invalide")
        if group:
            category(group)
        with self.transaction() as conn:
            rows=conn.execute("""SELECT v.* FROM studio_templates t JOIN studio_template_versions v
                                 ON v.template_id=t.id AND v.version=t.head ORDER BY v.created DESC,t.id""")
            return [self._public(dict(r)) for r in rows if (not group or group==r["category"])
                    and search.casefold() in r["name"].casefold()]

    def versions(self,tid):
        with self.transaction() as conn:
            self._head(conn,tid)
            return [self._public(dict(r)) for r in conn.execute(
                "SELECT * FROM studio_template_versions WHERE template_id=? ORDER BY version DESC",(tid,))]

    def get(self,tid,version):
        with self.transaction() as conn:
            return self._public(self._version(conn,tid,version),True)

    def _insert(self,conn,tid,version,name,group,source_project,source_revision,payload):
        conn.execute("INSERT INTO studio_template_versions VALUES(?,?,?,?,?,?,?,?)",
                     (tid,version,label(name),category(group),source_project,source_revision,
                      json.dumps(payload,ensure_ascii=True,allow_nan=False,separators=(",",":"),sort_keys=True),stamp()))
        return self._public(self._version(conn,tid,version),True)

    @staticmethod
    def _new_id(conn):
        require(conn.execute("SELECT COUNT(*) FROM studio_templates").fetchone()[0]<MAX_TEMPLATES,"Catalogue plein")
        tid=uid()
        conn.execute("INSERT INTO studio_templates VALUES(?,1,?)",(tid,stamp()))
        return tid

    def _source(self,conn,pid,expected):
        row=self.store.row(conn,pid)
        self.store._expect(row,expected)
        doc=self.store.current(conn,pid)["document"]
        from ..provenance import require_no_creative_use
        require_no_creative_use(conn,doc["asset_ids"])
        return freeze(doc,self.store.assets(conn))

    @store_operation
    def capture(self,pid,expected,name,group,tid=None,head=None):
        with self.transaction() as conn:
            payload=self._source(conn,pid,expected)
            if tid is None:
                tid=self._new_id(conn)
                version=1
            else:
                integer(head,1,MAX_VERSIONS)
                if self._head(conn,tid)!=head:
                    raise Conflict("Version de template obsolète")
                require(head<MAX_VERSIONS,"Limite de versions atteinte")
                version=head+1
                conn.execute("UPDATE studio_templates SET head=? WHERE id=?",(version,tid))
            return self._insert(conn,tid,version,name,group,pid,expected,payload)

    @store_operation
    def duplicate(self,tid,version,name):
        with self.transaction() as conn:
            src=self._version(conn,tid,version)
            new=self._new_id(conn)
            return self._insert(conn,new,1,name,src["category"],src["source_project"],
                                src["source_revision"],json.loads(src["payload"]))

    def _check_licenses(self,conn,ids):
        for aid in ids:
            require(asset_license(conn,aid)["status"] in ALLOWED_LICENSES,
                    "Droits déclarés insuffisants pour un média du template")

    @store_operation
    def create_project(self,tid,version,name,values):
        # Aucune écriture de projet avant validation complète. Les vérifications
        # de fichiers coûteuses sont hors transaction d'écriture.
        with self.transaction() as conn:
            row=self._version(conn,tid,version)
            payload=json.loads(row["payload"])
            assets=self.store.assets(conn)
            doc=instantiate(payload,assets,name,values)
            self._check_licenses(conn,doc["asset_ids"])
            expected={a:fingerprint(assets[a]) for a in doc["asset_ids"]}
        if not VERIFY_SLOTS.acquire(blocking=False):
            raise Conflict("Vérifications de templates occupées")
        try:
            with ExitStack() as stack:
                verified={}
                for aid,fp in expected.items():
                    stream,asset,identity=stack.enter_context(verified_blob(self.store,aid))
                    require(fingerprint(asset)==fp,"Média modifié")
                    verified[aid]=(stream,asset,identity)
                with self.transaction() as conn:
                    require(self._version(conn,tid,version)["payload"]==row["payload"],"Version modifiée")
                    assets=self.store.assets(conn)
                    self._check_licenses(conn,doc["asset_ids"])
                    for aid,(stream,asset,identity) in verified.items():
                        require(aid in assets and fingerprint(assets[aid])==expected[aid],"Média modifié")
                        require(descriptor_identity(stream.fileno())==identity,"Fichier modifié")
                        verify_path(self.store.blobs/(asset["sha256"]+asset["suffix"]),identity)
                    return self.store._create(conn,doc)
        finally:
            VERIFY_SLOTS.release()
