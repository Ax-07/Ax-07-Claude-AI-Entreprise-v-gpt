"""Trusted-host offline marketing composition, never an HTTP or agent port.

All evidence is historical and comes from one independently verified P2
bundle. It does not assert current rights or that Automation ran the campaign.
No store constructor, transfer, publication, scheduling or restoration.
"""
import json
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .commercial import confirmed, check_digest, fingerprint
from .crm import Conflict

HEX=re.compile(r"[0-9a-f]{64}\Z")

def _sha(value):
    if type(value) is not str or not HEX.fullmatch(value):
        raise ValueError("Empreinte indépendante requise")
    return value

def _studio(root,export_id):
    # The host P2 verifier has already checked the complete Studio archive,
    # export plan, output bytes with FFprobe, and source provenance.
    from ..module_coordination import _open
    from ..studio.models import ident
    from ..studio.provenance import history
    ident(export_id)
    with closing(_open(root/"exports.sqlite3")) as jobs, closing(_open(root/"projects.sqlite3")) as projects:
        jobs.row_factory=projects.row_factory=sqlite3.Row
        row=jobs.execute("SELECT * FROM export_jobs WHERE id=?",(export_id,)).fetchone()
        if row is None or row["status"]!="succeeded":
            raise Conflict("Export Studio vérifié requis")
        plan=json.loads(row["plan"])
        result=json.loads(row["result"])
        versions=plan.get("license_versions",{})
        records=[]
        for aid,version in sorted(versions.items()):
            record=history(projects,aid)
            if not record or type(version) is not int or not 1<=version<=len(record["versions"]):
                raise Conflict("Preuve Studio historique absente")
            records.append({"asset_id":aid,"version_at_render":version,
                            "version_in_bundle":record["versions"][-1]["version"],
                            "provenance_digest":fingerprint(record)})
        return {"kind":"studio_verified_export_evidence","id":export_id,
                "project_id":row["project_id"],"revision":row["revision"],
                "sha256":_sha(result["sha256"]),"size_bytes":result["size"],
                "license_evidence":records,"historical":True,"rights_granted":False}

def _automation(path,receipt_id):
    # The native P2 verifier invokes the V10 offline auditor, which
    # reconstructs and checks every native connector and its source receipt.
    # No constructor is used against the archived store.
    from ..module_coordination import _open
    from ..automation.validation import parse
    from ..automation.connectors import CATALOGUE
    _sha(receipt_id)
    with closing(_open(path)) as db:
        db.row_factory=sqlite3.Row
        row=db.execute("SELECT * FROM automation_connector_receipts WHERE id=?",(receipt_id,)).fetchone()
        if row is None: raise Conflict("Reçu Automation absent")
        result=parse(row["result"])
        if (row["connector"]!="fixture.mail" or result["connector"]!="fixture.mail"
                or result["action"]!=CATALOGUE["fixture.mail"].action
                or result["mode"]!="simulation" or result["state"]!="simulated"
                or result["authorization"] is not False or result["external_effect"] is not False
                or result["real_cost_microusd"]!=0 or result["reference"]["contact_permitted"] is not False):
            raise Conflict("Reçu fictif mail compatible requis")
        return {"kind":"automation_connector_fixture_evidence","id":receipt_id,
                "receipt_digest":_sha(row["digest"]),"source_id":_sha(result["source_id"]),
                "source_digest":_sha(result["source_digest"]),"connector":"fixture.mail",
                "correlation_only":True,"campaign_execution_proven":False,
                "authorization":False,"external_effect":False}

def compose(m,cfg,*,item_key,expected_handoff_digest,bundle_name,bundle_digest,
            studio_export_id,cloud_references,automation_receipt_id,confirm):
    """Compose a detached evidence document under the existing host P0 gate.

    cfg is a trusted host object, not a path or a user-supplied configuration.
    A full native bundle is a precondition. Do not initialize absent stores.
    """
    confirmed(confirm)
    _sha(expected_handoff_digest);_sha(bundle_digest)
    from .. import module_native_backup as native, module_coordination as mc
    from ..module_maintenance import module_access
    from ..multimedia.studio_source import validate_reference, _read_source
    if type(bundle_name) is not str or not native.NAME.fullmatch(bundle_name):
        raise ValueError("Nom de bundle invalide")
    if type(cloud_references) is not list or not 1<=len(cloud_references)<=8:
        raise ValueError("Groupe de références Cloud invalide")
    refs=[validate_reference(ref) for ref in cloud_references]
    if len({r["id"] for r in refs})!=len(refs):raise ValueError("Référence Cloud dupliquée")
    first=m.handoff(item_key)
    check_digest(expected_handoff_digest,first["digest"])
    if first["channel"]!="email":
        raise Conflict("Raccordement Automation mail non compatible avec ce canal")
    root=Path(cfg.data_dir)/native.ROOT/bundle_name
    # Require existing ordinary paths before native.verify (which otherwise
    # creates the root directory). No archive discovery or alternate format.
    mc._regular(Path(cfg.db_path));mc._regular(root.parent,directory=True);mc._regular(root,directory=True)
    with module_access(cfg):
        manifest=native.verify(cfg,bundle_name,bundle_digest)
        if set(manifest["stores"])!=set(native.TARGETS):
            raise Conflict("Bundle P2 des trois stores requis")
        studio=_studio(root/"studio-arrangement",studio_export_id)
        cloud=[]
        for expected in refs:
            # Same native byte validator as verify_native_bundle_references;
            # already under the shared host gate and one verified bundle.
            actual=_read_source(root/"multimedia"/"jobs.sqlite3",expected["id"],immutable=True)
            if actual!=expected:raise Conflict("Référence Cloud divergente")
            cloud.append(actual)
        automation=_automation(root/"automation.db",automation_receipt_id)
        if native.verify(cfg,bundle_name,bundle_digest)!=manifest:
            raise Conflict("Bundle modifié pendant la composition")
    # Recheck current editorial proof after the relatively long native read.
    # The resulting detached proof is historical, not a reusable grant.
    check_digest(first["digest"],m.handoff(item_key)["digest"])
    data={"schema_version":1,"kind":"marketing_native_evidence","mode":"demo",
          "editorial_digest":first["digest"],"item":first["item"],
          "bundle_digest":bundle_digest,"studio":studio,"cloud":cloud,
          "automation":automation,"historical":True,"authorization":False,
          "external_effect":False,"campaign_execution_proven":False}
    return {**data,"digest":fingerprint(data)}
