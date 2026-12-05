"""B6 : vérification technique locale d'un dossier distinct, pas une licence.

Cette fonction reste sans persistance, transport HTTP, job, export, signature d'ayant droit ou
permission au worker. Les octets justificatifs restent dans l'appel local.
Le plan est calculé par le véritable planificateur, sous la réservation B2.
"""
import hashlib
import json
import time

from .models import fields, require, integer
from .creative_draft import document_sources,exact_sources,document_reservation,verify_document
from .render.planner import plan
from .provenance import history
from ..multimedia.source_authorization import _owner,_json


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _reference(store,local,pid,expected_revision,profile,binding):
    store._expect(store.row(local,pid),expected_revision)
    doc=store.current(local,pid)["document"]
    sources=document_sources(local,doc)
    require(bool(sources),"Aucune source Creative dans le document")
    candidate=plan(doc,store.assets(local),profile)
    return doc,{"version":1,"project_id":pid,"revision":expected_revision,
                "profile":profile,"binding":binding,"plan_sha256":_sha(_json(candidate).encode("utf-8")),
                "document_sha256":_sha(_json(doc).encode("utf-8")),"sources":sources}


def review(cfg,store,db,repository,pid,*,expected_revision,profile,session,confirmed,
           dossier=None,evidence=None):
    """Obtenir la référence, puis revérifier avec les pièces distinctes.

    Ce contrôle atteste des octets et des références, non de l'authenticité
    juridique, de l'identité de l'émetteur ou de la validité d'une licence.
    Il n'est consommable par aucun port de rendu.
    """
    _owner(cfg,session,confirmed)
    integer(expected_revision,1,2**63-2)
    with document_reservation(cfg,store,db,repository,pid,session=session,
                              confirmed=confirmed) as (common,local,binding):
        return _review_locked(cfg,store,repository,pid,expected_revision,profile,session,
                              confirmed,dossier,evidence,common,local,binding)


def _review_locked(cfg,store,repository,pid,expected_revision,profile,session,
                   confirmed,dossier,evidence,common,local,binding):
    """Réutilisé sans transaction imbriquée par la conservation technique."""
    doc,reference=_reference(store,local,pid,expected_revision,profile,binding)
    verify_document(store,repository,common,local,pid,binding,doc,exact_sources(reference["sources"]))
    verified=False
    if dossier is not None or evidence is not None:
        fields(dossier,("reference","claims"))
        # Canonical encoding avoids bool/int equivalence in comparisons.
        require(_json(dossier["reference"])==_json(reference),"Référence de plan divergente")
        claims=dossier["claims"]
        require(type(claims) is list and type(evidence) is dict
                and 0<len(claims)==len(reference["sources"])<=24,"Pièces distinctes requises")
        sources={s["asset_id"]:s for s in reference["sources"]}
        require(set(evidence)==set(sources),"Ensemble des pièces divergent")
        seen=set()
        total=0
        now=int(time.time())
        for claim in claims:
            fields(claim,("source","scope","evidence_sha256","valid_from","valid_until"))
            source=claim["source"]
            fields(source,("asset_id","version","sha256"))
            aid=source["asset_id"]
            require(type(aid) is str and aid in sources and aid not in seen
                    and _json(source)==_json(sources[aid]),"Source de pièce divergente")
            seen.add(aid)
            require(claim["scope"]=="local-render-review","Portée non qualifiée")
            begin=integer(claim["valid_from"],0,2**63-2)
            end=integer(claim["valid_until"],0,2**63-2)
            require(begin<=now<end,"Période déclarée inactive")
            data=evidence[aid]
            require(type(data) is bytes and 0<len(data)<=16384,"Pièce hors limites")
            total+=len(data)
            require(total<=65536 and type(claim["evidence_sha256"]) is str
                    and _sha(data)==claim["evidence_sha256"],"Empreinte de pièce divergente")
            record=history(local,aid)
            # Refuser une copie du consentement ou de la référence source
            # en guise de pièce, même réencodée en JSON.
            try:
                candidate=json.loads(data)
            except (ValueError,UnicodeError,RecursionError):
                candidate=None
            source_record=record["source"]
            require(candidate not in (source_record,source_record["authorization"],
                                       source_record["authorization"]["reference"],source),
                    "Le consentement n'est pas une preuve distincte")
        require(seen==set(sources) and all(c["valid_from"]<=int(time.time())<c["valid_until"] for c in claims),
                "Pièces manquantes ou période inactive")
        verified=True
    _owner(cfg,session,confirmed)
    return {"reference":reference,"technical_evidence_verified":verified,
            "legal_rights_verified":False,"rights_granted":False,"render_allowed":False}
