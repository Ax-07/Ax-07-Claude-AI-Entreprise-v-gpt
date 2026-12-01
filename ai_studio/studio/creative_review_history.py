"""Historique technique B8 dans le KV commun ; jamais une autorité de rendu.

Seules les empreintes, références et portées déclarées sont conservées en KV.
Les anciens dossiers exigent les originaux représentés. Le candidat optionnel
conserve les ciphertexts dans le coffre commun, avec clé distincte en mémoire.
Aucun octet justificatif en clair, identifiant de titulaire ou secret en KV.
La file et le worker de rendu n'utilisent PAS ces reçus comme autorisation.
"""
from copy import deepcopy
import json
import re
import time

from .models import fields,require,ident,integer,Conflict,StudioError
from .creative_draft import document_reservation,exact_sources
from .creative_render_review import _review_locked,_sha
from .render.planner import plan
from .render.profiles import PROFILES
from ..multimedia.source_authorization import _owner,_host,_transaction,_binding_shape,_json
from .. import module_witness
from . import creative_evidence as vault

PREFIX="creative:render-review:v1:"
MAX_VERSIONS=16
MAX_RECORDS=1024
MAX_BYTES=256*1024
HEX=re.compile(r"[0-9a-f]{64}\Z")


def _digest(obj):
    return _sha(_json(obj).encode("utf-8"))


def _key(pid,profile):
    require(type(profile) is str and profile in PROFILES,"Profil inconnu")
    return PREFIX+ident(pid)+":"+profile


def _dossier(d,pid,profile,stamp):
    fields(d,("reference","claims"))
    r=d["reference"]
    fields(r,("version","project_id","revision","profile","binding","plan_sha256","document_sha256","sources"))
    require(type(r["version"]) is int and r["version"]==1 and r["project_id"]==pid
            and r["profile"]==profile and _binding_shape(r["binding"]),"Référence historique invalide")
    integer(r["revision"],1,2**63-2)
    require(all(type(r[k]) is str and HEX.fullmatch(r[k]) for k in ("plan_sha256","document_sha256")),
            "Empreinte historique invalide")
    sources=exact_sources(r["sources"])
    require(len(sources)<=24 and type(d["claims"]) is list and len(d["claims"])==len(sources),
            "Pièces historiques invalides")
    seen=set()
    for c in d["claims"]:
        fields(c,("source","scope","evidence_sha256","valid_from","valid_until"))
        found=exact_sources([c["source"]])
        aid=next(iter(found))
        require(aid not in seen and sources.get(aid)==found[aid] and c["scope"]=="local-render-review"
                and type(c["evidence_sha256"]) is str and HEX.fullmatch(c["evidence_sha256"]),
                "Pièce historique divergente")
        seen.add(aid)
        lo=integer(c["valid_from"],0,2**63-2)
        hi=integer(c["valid_until"],0,2**63-2)
        require(lo<=stamp<hi,"Période de vérification historique incohérente")
    require(seen==set(sources),"Inventaire des pièces divergent")


def _retention(record,dossier,stamp):
    fields(record,("format","id","retain_until","size","sha256"))
    require(record["format"] in ("aes256gcm-v1","aes256gcm-kw-v2"),"Chiffrement inconnu")
    ident(record["id"])
    integer(record["size"],114 if record["format"]=="aes256gcm-kw-v2" else 34,vault.MAX_CIPHER)
    require(type(record["sha256"]) is str and HEX.fullmatch(record["sha256"]),
            "Empreinte de conservation invalide")
    integer(record["retain_until"],stamp+1,min(c["valid_until"] for c in dossier["claims"]))


def _decode(raw,pid,profile):
    require(type(raw) is str and len(raw)<=MAX_BYTES,"Historique de pièces hors limites")
    try:
        value=json.loads(raw)
        require(_json(value)==raw,"Historique non canonique")
        fields(value,("contract_version","entries","retention_policy")
               if isinstance(value,dict) and "retention_policy" in value else
               ("contract_version","entries"))
        require(type(value["contract_version"]) is int and value["contract_version"]==1
                and type(value["entries"]) is list and 1<=len(value["entries"])<=MAX_VERSIONS,
                "Version de dossier incompatible")
        previous=None
        last_stamp=0
        for n,e in enumerate(value["entries"],1):
            fields(e,("version","previous_sha256","state","checked_at","dossier","retention")
                   if isinstance(e,dict) and "retention" in e else
                   ("version","previous_sha256","state","checked_at","dossier"))
            require(type(e["version"]) is int and e["version"]==n and e["previous_sha256"]==previous,
                    "Chaîne de dossier divergente")
            stamp=integer(e["checked_at"],0,2**63-2)
            require(stamp>=last_stamp,"Chronologie de dossier divergente")
            if e["state"]=="reviewed":
                _dossier(e["dossier"],pid,profile,stamp)
                if "retention" in e:
                    _retention(e["retention"],e["dossier"],stamp)
                require("retention" in e or not any("retention" in old for old in value["entries"][:n-1]),
                        "Retour à un dossier sans conservation interdit")
                if any(old.get("retention",{}).get("format")=="aes256gcm-kw-v2" for old in value["entries"][:n-1]):
                    require(e["retention"]["format"]=="aes256gcm-kw-v2","Retour au chiffrement sans récupération interdit")
            else:
                require("retention" not in e,"Retrait avec pièce inattendue")
                require(e["state"]=="withdrawn" and n>1 and e["dossier"] is None
                        and value["entries"][n-2]["state"]=="reviewed","Retrait invalide")
            previous=_digest(e)
            last_stamp=stamp
        if "retention_policy" in value:
            _policy_validate(value["retention_policy"],value["entries"])
        return value
    except (ValueError,TypeError,KeyError,OverflowError,RecursionError) as exc:
        raise Conflict("Historique technique de pièces incohérent") from exc


def _policy_validate(events,entries):
    """Journal restrictif, borné, scellé dans le même KV P2 ; jamais un droit."""
    require(type(events) is list and 1<=len(events)<=2,"Politique de conservation invalide")
    require(any("retention" in e for e in entries),"Politique sans conservation")
    previous=None
    last_stamp=0
    for n,event in enumerate(events,1):
        fields(event,("sequence","previous_sha256","receipt_version","receipt_sha256","at","action"))
        require(type(event["sequence"]) is int and event["sequence"]==n
                and event["previous_sha256"]==previous,"Chaîne de politique divergente")
        version=integer(event["receipt_version"],1,len(entries))
        receipt=entries[version-1]
        stamp=integer(event["at"],receipt["checked_at"],2**63-2)
        require(stamp>=last_stamp and _digest(receipt)==event["receipt_sha256"],
                "Politique hors dossier")
        require(event["action"] in ("hold","erase-requested"),"Action de conservation inconnue")
        if n==2:
            require(events[0]["action"]=="erase-requested" and event["action"]=="hold"
                    and version>=events[0]["receipt_version"],"Transition de conservation interdite")
        if event["action"]=="erase-requested":
            require(receipt["state"]=="withdrawn" and all(e["retention"]["retain_until"]<=stamp
                    for e in entries[:version] if "retention" in e),"Effacement prématuré")
        require(all(e["state"]=="withdrawn" for e in entries[version:]),
                "Nouvelle conservation après restriction")
        previous=_digest(event)
        last_stamp=stamp


def _policy(raw):
    return json.loads(raw).get("retention_policy",[]) if raw is not None else []


def _unrestricted(raw):
    require(not _policy(raw),"Conservation gelée ou effacement demandé")


def _read(conn,pid,profile):
    key=_key(pid,profile)
    row=conn.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()
    return (key,None,[]) if row is None else (key,row[0],_decode(row[0],pid,profile)["entries"])


def _append(conn,key,raw,entries,expected,state,dossier,*,db_path,retention=None):
    if type(expected) is not int or expected!=len(entries):
        raise Conflict("Version de dossier obsolète")
    # Réserver toujours la dernière version pour un retrait restrictif.
    require(len(entries)<MAX_VERSIONS-(1 if state=="reviewed" else 0),"Limite de versions atteinte")
    entry={"version":len(entries)+1,"previous_sha256":_digest(entries[-1]) if entries else None,
           "state":state,"checked_at":int(time.time()),"dossier":deepcopy(dossier)}
    if retention is not None:
        entry["retention"]=deepcopy(retention)
    payload={"contract_version":1,"entries":[*entries,entry]}
    if _policy(raw):
        require(state=="withdrawn","Conservation gelée ou effacement demandé")
        payload["retention_policy"]=_policy(raw)
    value=_json(payload)
    pid,profile=key[len(PREFIX):].split(":")
    _decode(value,pid,profile)
    if raw is None:
        require(conn.execute("SELECT COUNT(*) FROM kv WHERE k GLOB ?",(PREFIX+"*",)).fetchone()[0]<MAX_RECORDS,
                "Quota de dossiers atteint")
        conn.execute("INSERT INTO kv(k,v) VALUES(?,?)",(key,value))
    elif conn.execute("UPDATE kv SET v=? WHERE k=? AND v=?",(value,key,raw)).rowcount!=1:
        raise Conflict("Version de dossier concurrente")
    # Même protocole P2 que les décisions financières : après le CAS, avant
    # le commit commun. Un arrêt entre scellement et commit bloque, jamais
    # de recalcul automatique d'un témoin à partir d'un historique ancien.
    module_witness.seal(db_path,conn)
    return {"version":entry["version"],"entry_sha256":_digest(entry),"state":state,
            "legal_rights_verified":False,"rights_granted":False,"render_allowed":False}


def _retained_entries(common):
    rows=common.execute("SELECT k,v FROM kv WHERE k GLOB ? ORDER BY k LIMIT ?",(PREFIX+"*",MAX_RECORDS+1)).fetchall()
    require(len(rows)<=MAX_RECORDS,"Quota de dossiers dépassé")
    for key,raw in rows:
        parts=key[len(PREFIX):].split(":")
        require(len(parts)==2 and _key(*parts)==key,"Clé de dossier invalide")
        for entry in _decode(raw,*parts)["entries"]:
            if "retention" in entry:
                yield entry


def _expected_vault(common):
    expected={}
    for entry in _retained_entries(common):
        record=entry["retention"]
        name=vault._relative(record)
        require(name not in expected,"Collision de pièces chiffrées")
        expected[name]=record
    require(sum(record["size"] for record in expected.values())<=vault.MAX_TOTAL,"Quota de conservation dépassé")
    return expected


def verify_vault_inventory(common,inventory):
    vault.verify_inventory(inventory,_expected_vault(common))


def verify_live_vault(cfg,common):
    expected=_expected_vault(common)
    vault.verify_live(cfg,expected)
    return expected


def remember(cfg,store,db,repo,pid,*,expected_revision,profile,expected_version,
             dossier,evidence,session,confirmed,retention_key=None,retain_until=None,recovery_key=None):
    """Métadonnées exactes ; conservation chiffrée candidate, locale et explicite."""
    _owner(cfg,session,confirmed)
    integer(expected_revision,1,2**63-2)
    with document_reservation(cfg,store,db,repo,pid,session=session,confirmed=confirmed) as (common,local,binding):
        key,raw,entries=_read(common,pid,profile)
        if type(expected_version) is not int or expected_version!=len(entries):
            raise Conflict("Version de dossier obsolète")
        _unrestricted(raw)
        # Après première conservation, aucun nouvel enregistrement ne peut
        # contourner les clés historiques ni renouveler implicitement le délai.
        require(not any("retention" in e for e in entries),
                "Conservation existante : rotation vérifiée uniquement")
        result=_review_locked(cfg,store,repo,pid,expected_revision,profile,session,confirmed,
                              dossier,evidence,common,local,binding)
        require(result["technical_evidence_verified"] is True,"Pièces distinctes requises")
        expected=verify_live_vault(cfg,common)
        require(len(entries)<MAX_VERSIONS-1,"Limite de versions atteinte")
        if raw is None:
            require(common.execute("SELECT COUNT(*) FROM kv WHERE k GLOB ?",(PREFIX+"*",)).fetchone()[0]<MAX_RECORDS,
                    "Quota de dossiers atteint")
        retention=None
        if retention_key is not None or retain_until is not None or recovery_key is not None:
            require(recovery_key is not None or not any(e.get("retention",{}).get("format")=="aes256gcm-kw-v2" for e in entries),
                    "Retour au chiffrement sans récupération interdit")
            integer(retain_until,int(time.time())+1,min(c["valid_until"] for c in dossier["claims"]))
            # Des clés partagées entre deux dossiers rendraient impossible
            # leur destruction cryptographique indépendante.
            keys=(retention_key,) if recovery_key is None else (retention_key,recovery_key)
            vault.require_unused_keys(cfg,_retained_entries(common),keys=keys,session=session)
            _owner(cfg,session,confirmed)
            retention=vault.publish(cfg,dossier,len(entries)+1,evidence,key=retention_key,session=session,
                                    retain_until=retain_until,used_bytes=sum(x["size"] for x in expected.values()),
                                    recovery_key=recovery_key)
            _owner(cfg,session,confirmed)
        else:
            require(not any("retention" in e for e in entries),"Retour à un dossier sans conservation interdit")
        return _append(common,key,raw,entries,expected_version,"reviewed",dossier,db_path=cfg.db_path,retention=retention)


def recheck(cfg,store,db,repo,pid,*,expected_revision,profile,expected_version,
            entry_sha256,evidence=None,session,confirmed,retention_key=None,use_recovery=False):
    """Revalider les originaux, le plan, la mission, les octets et le dernier reçu.

    Ce port n'est pas une permission : aucun effet E1 ne peut le consommer
    seul. Réutilisable ultérieurement sous la réservation de chaque effet.
    """
    _owner(cfg,session,confirmed)
    integer(expected_revision,1,2**63-2)
    with document_reservation(cfg,store,db,repo,pid,session=session,confirmed=confirmed) as (common,local,binding):
        _,raw,entries=_read(common,pid,profile)
        _unrestricted(raw)
        require(bool(entries) and type(expected_version) is int and expected_version==len(entries)
                and entries[-1]["state"]=="reviewed" and _digest(entries[-1])==entry_sha256,
                "Dossier absent, retiré ou obsolète")
        require(type(use_recovery) is bool,"Choix de récupération invalide")
        verify_live_vault(cfg,common)
        latest=entries[-1]
        if "retention" in latest:
            require(evidence is None and int(time.time())<latest["retention"]["retain_until"],
                    "Pièce conservée expirée ou remplacement interdit")
            evidence=vault.load(cfg,latest["dossier"],latest["version"],latest["retention"],
                                key=retention_key,session=session,use_recovery=use_recovery)
        else:
            require(retention_key is None and not use_recovery,"Dossier sans pièce conservée")
        result=_review_locked(cfg,store,repo,pid,expected_revision,profile,session,confirmed,
                              latest["dossier"],evidence,common,local,binding)
        require(result["technical_evidence_verified"] is True,"Pièces distinctes requises")
        if "retention" in latest:
            require(int(time.time())<latest["retention"]["retain_until"],"Conservation expirée")
        return {**result,"version":expected_version,"entry_sha256":entry_sha256}


def _checked_copy_path(path,kind):
    """Périmètre existant, sans résolution préalable d'un lien."""
    import os
    from pathlib import Path
    from .security import checked
    path=Path(os.path.abspath(path))
    for parent in reversed(path.parents):
        checked(parent,"dir")
    return checked(path,kind)


def _external_copy_root(cfg):
    import os
    from pathlib import Path
    ext=cfg.get("backup","external_dir",default="")
    require(type(ext) is str and bool(ext),"Destination externe non configurée")
    return Path(os.path.expandvars(os.path.expanduser(ext)))/"AI-Enterprise-Studio"


def _inventory_zip(stream,max_members,*,max_central=8*1024**2):
    """Borner les allocations avant ZipFile, même si le ZIP ment sur son nombre.
    _EndRecData est le lecteur EOCD/ZIP64 de CPython testé par les matrices ;
    toute indisponibilité ou divergence est un refus, pas un fallback illimité.
    Le proxy borne aussi les lectures si le fichier change entre les contrôles.
    """
    import zipfile
    class BoundedReader:
        def __init__(self,source):
            self.source=source
        def __getattr__(self,name):
            return getattr(self.source,name)
        def read(self,size=-1):
            if size<0:
                data=self.source.read(max_central+1)
                require(len(data)<=max_central,"Lecture ZIP hors limites")
                return data
            require(size<=max_central,"Lecture ZIP hors limites")
            return self.source.read(size)
    limited=BoundedReader(stream)
    try:
        end=zipfile._EndRecData(limited)
        require(end is not None and end[zipfile._ECD_DISK_NUMBER]==end[zipfile._ECD_DISK_START]==0
                and end[zipfile._ECD_ENTRIES_THIS_DISK]==end[zipfile._ECD_ENTRIES_TOTAL]
                and 0<=end[zipfile._ECD_ENTRIES_TOTAL]<=max_members
                and 0<=end[zipfile._ECD_SIZE]<=max_central,
                "Répertoire ZIP hors limites ou invalide")
        declared=end[zipfile._ECD_ENTRIES_TOTAL]
    except (AttributeError,IndexError,TypeError) as exc:
        raise StudioError("Précontrôle ZIP indisponible") from exc
    archive=zipfile.ZipFile(limited)
    try:
        require(len(archive.infolist())==declared,"Nombre de membres ZIP divergent")
        return archive
    except BaseException:
        archive.close()
        raise


def recovery_diagnostic(cfg,store,db,repo,pid,*,expected_revision,profile,expected_version,
                        entry_sha256,bundle_name,bundle_sha256,recovery_key,session,confirmed,
                        external=False):
    """Exercice local sans restauration : déchiffrer le même reçu depuis P2.

    L'empreinte du bundle doit être fournie indépendamment. Aucun original,
    secret, fichier ou droit n'est retourné. Ce diagnostic ne remplace pas
    recheck : il n'autorise aucun effet et ne répare pas le coffre actif.
    """
    import sqlite3
    import zipfile
    from contextlib import closing
    from pathlib import Path
    from .. import module_native_backup as native, module_coordination as mc
    _owner(cfg,session,confirmed)
    require(type(external) is bool,"Périmètre de récupération invalide")
    integer(expected_revision,1,2**63-2)
    with document_reservation(cfg,store,db,repo,pid,session=session,confirmed=confirmed) as (common,local,binding):
        key,raw,entries=_read(common,pid,profile)
        _unrestricted(raw)
        require(bool(entries) and type(expected_version) is int and expected_version==len(entries)
                and entries[-1]["state"]=="reviewed" and _digest(entries[-1])==entry_sha256
                and entries[-1].get("retention",{}).get("format")=="aes256gcm-kw-v2",
                "Dossier de récupération absent, retiré ou obsolète")
        latest=entries[-1]
        record=latest["retention"]
        require(int(time.time())<record["retain_until"],"Conservation expirée")
        # Ne pas créer un répertoire pour un bundle manquant ; utiliser le
        # nom borné et le vérificateur natif complet existants.
        base=_external_copy_root(cfg) if external else Path(cfg.data_dir)/native.ROOT
        try:
            root=base/native._name(bundle_name)
            _checked_copy_path(root,"dir")
            mc._regular(root.parent,directory=True)
            native._verify(cfg,root,bundle_sha256)
            with closing(mc._open(root/"common"/"studio.db")) as saved:
                row=saved.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()
                require(row is not None and row[0]==raw,"Reçu de récupération divergent")
            with zipfile.ZipFile(root/"common"/"pieces_validees.zip") as pieces:
                entry=pieces.getinfo(vault._relative(record))
                require(entry.file_size==record["size"]<=vault.MAX_CIPHER,"Taille archivée divergente")
                with pieces.open(entry) as stream:
                    cipher=stream.read(vault.MAX_CIPHER+1)
            evidence=vault._decrypt_verified(cipher,latest["dossier"],latest["version"],record,
                         key=recovery_key,session=session,use_recovery=True)
            # Une seconde vérification native lie les octets lus au même
            # bundle et détecte une modification pendant le diagnostic.
            _checked_copy_path(root,"dir")
            native._verify(cfg,root,bundle_sha256)
        except (OSError,KeyError,ValueError,RuntimeError,sqlite3.Error,zipfile.BadZipFile) as exc:
            raise StudioError("Diagnostic de récupération refusé") from exc
        result=_review_locked(cfg,store,repo,pid,expected_revision,profile,session,confirmed,
                              latest["dossier"],evidence,common,local,binding)
        require(result["technical_evidence_verified"] is True and int(time.time())<record["retain_until"],
                "Récupération non vérifiée ou expirée")
        _owner(cfg,session,confirmed)
        return {"archived_recovery_verified":True,"version":expected_version,
                "entry_sha256":entry_sha256,"bundle_sha256":bundle_sha256,
                "archive_scope":"external-configured" if external else "local-native",
                "independent_custody_verified":False,
                "technical_evidence_verified":False,"legal_rights_verified":False,
                "rights_granted":False,"render_allowed":False,"restored":False}


def rotate_retention(cfg,store,db,repo,pid,*,expected_revision,profile,expected_version,
                     entry_sha256,old_key,new_key,new_recovery_key,session,confirmed,use_recovery=False):
    """Nouvelle version chiffrée sous le CAS B8 ; aucune destruction ni prolongation.
    Les anciennes enveloppes et sauvegardes demeurent des preuves historiques.
    """
    _owner(cfg,session,confirmed)
    integer(expected_revision,1,2**63-2)
    require(type(use_recovery) is bool,"Choix de récupération invalide")
    with document_reservation(cfg,store,db,repo,pid,session=session,confirmed=confirmed) as (common,local,binding):
        key,raw,entries=_read(common,pid,profile)
        _unrestricted(raw)
        require(bool(entries) and type(expected_version) is int and expected_version==len(entries)
                and entries[-1]["state"]=="reviewed" and _digest(entries[-1])==entry_sha256
                and "retention" in entries[-1],"Dossier de rotation absent, retiré ou obsolète")
        require(len(entries)<MAX_VERSIONS-1,"Limite de versions atteinte")
        latest=entries[-1]
        record=latest["retention"]
        deadline=record["retain_until"]
        require(int(time.time())<deadline,"Conservation expirée")
        expected=verify_live_vault(cfg,common)
        evidence=vault.load(cfg,latest["dossier"],latest["version"],record,key=old_key,
                            session=session,use_recovery=use_recovery)
        vault.require_fresh_keys(cfg,_retained_entries(common),old_key=old_key,new_key=new_key,
                                 new_recovery_key=new_recovery_key,session=session)
        result=_review_locked(cfg,store,repo,pid,expected_revision,profile,session,confirmed,
                              latest["dossier"],evidence,common,local,binding)
        require(result["technical_evidence_verified"] is True and int(time.time())<deadline,
                "Dossier de rotation non vérifié ou expiré")
        _owner(cfg,session,confirmed)
        retention=vault.publish(cfg,latest["dossier"],len(entries)+1,evidence,key=new_key,
                                session=session,retain_until=deadline,
                                used_bytes=sum(x["size"] for x in expected.values()),recovery_key=new_recovery_key)
        _owner(cfg,session,confirmed)
        return _append(common,key,raw,entries,expected_version,"reviewed",latest["dossier"],
                       db_path=cfg.db_path,retention=retention)


def withdraw(cfg,db,pid,*,profile,expected_version,entry_sha256,session,confirmed):
    """Retrait restrictif possible même si les stores dédiés sont indisponibles."""
    _owner(cfg,session,confirmed)
    with _host(cfg,db) as contracts,_transaction(cfg,db,contracts) as common:
        key,raw,entries=_read(common,pid,profile)
        require(bool(entries) and entries[-1]["state"]=="reviewed" and _digest(entries[-1])==entry_sha256,
                "Dossier absent ou retiré")
        _owner(cfg,session,confirmed)
        return _append(common,key,raw,entries,expected_version,"withdrawn",None,db_path=cfg.db_path)


def retention_restriction(cfg,db,pid,*,profile,expected_version,entry_sha256,
                          expected_policy_sha256,action,session,confirmed):
    """Gel conservatoire ou demande d'effacement, sans aucun effet destructif.
    Même réservation commune que withdraw. Aucun accès aux originaux ni clés.
    Le gel ne peut pas être levé par ce port ni par un avis d'agent.
    """
    _owner(cfg,session,confirmed)
    require(type(action) is str and action in ("hold","erase-requested"),
            "Action de conservation inconnue")
    with _host(cfg,db) as contracts,_transaction(cfg,db,contracts) as common:
        key,raw,entries=_read(common,pid,profile)
        require(bool(entries) and type(expected_version) is int and expected_version==len(entries)
                and _digest(entries[-1])==entry_sha256 and any("retention" in e for e in entries),
                "Dossier de conservation absent ou obsolète")
        policy=_policy(raw)
        previous=_digest(policy[-1]) if policy else None
        require(expected_policy_sha256==previous,"Politique de conservation obsolète")
        require(not policy or (policy[-1]["action"]=="erase-requested" and action=="hold"),
                "Politique de conservation déjà restrictive")
        event={"sequence":len(policy)+1,"previous_sha256":previous,
               "receipt_version":expected_version,"receipt_sha256":entry_sha256,
               "at":int(time.time()),"action":action}
        candidate=json.loads(raw)
        candidate["retention_policy"]=[*policy,event]
        value=_json(candidate)
        _decode(value,pid,profile)
        _owner(cfg,session,confirmed)
        if common.execute("UPDATE kv SET v=? WHERE k=? AND v=?",(value,key,raw)).rowcount!=1:
            raise Conflict("Politique de conservation concurrente")
        module_witness.seal(cfg.db_path,common)
        return {"policy_sha256":_digest(event),"action":action,
                "erasure_authorized":False,"keys_destroyed":False,"copies_erased":False,
                "legal_rights_verified":False,"rights_granted":False,"render_allowed":False}


def known_copy_inventory(cfg, *, session, confirmed):
    """Diagnostic borné des copies connues ; ni recensement global ni droit.

    Même coordination hors ligne P0/P2 que la capture native. Ne crée aucune
    copie, ne déchiffre aucun justificatif, ne persiste aucun inventaire.
    Les chemins et noms de sauvegarde ne sont pas retournés. Une correspondance
    d'octets ne constitue pas une qualification du bundle ou du dépositaire.
    """
    import os
    import sqlite3
    import stat
    import zipfile
    from contextlib import closing
    from itertools import islice
    from pathlib import Path
    from .. import backup, module_coordination as mc, module_native_backup as native
    from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path

    _owner(cfg,session,confirmed)
    max_locations=128
    max_members=8192
    remaining=2*vault.MAX_TOTAL
    locations=[]
    scopes={}
    reserved=vault.DIRECTORY+"/"

    safe_path=_checked_copy_path

    def exists(path):
        try:
            path.lstat()
            return True
        except FileNotFoundError:
            return False

    def slot(scope,label):
        return {"scope":scope,"copy_id":_sha((scope+"\0"+label).encode("utf-8")),
                "status":"indeterminate","ciphertexts":[]}

    def ciphertext(name,raw):
        require(re.fullmatch(r"[0-9a-f]{32}\.enc",name) is not None,
                "Nom de pièce chiffrée invalide")
        return {"id":name[:-4],"size":len(raw),"format":vault._envelope_format(raw),
                "sha256":_sha(raw)}

    def match_receipts(common,item):
        expected=_expected_vault(common)
        actual={reserved+row["id"]+".enc":row for row in item["ciphertexts"]}
        require(set(actual)==set(expected) and len(actual)==len(item["ciphertexts"])
                and all(all(actual[name][field]==record[field] for field in ("format","size","sha256"))
                        for name,record in expected.items()),"Coffre chiffré du bundle divergent")
        item["status"]="receipt-matched"

    def budget(size):
        nonlocal remaining
        require(0<size<=vault.MAX_CIPHER and size<=remaining,"Budget d'inventaire dépassé")
        remaining-=size

    def raw_inventory(directory, item):
        if not exists(directory):
            item["status"]="absent"
            return
        safe_path(directory,"dir")
        with os.scandir(directory) as it:
            files=list(islice(it,MAX_RECORDS*MAX_VERSIONS+1))
        require(len(files)<=MAX_RECORDS*MAX_VERSIONS,"Inventaire de coffre trop grand")
        for entry in sorted(files,key=lambda e:e.name):
            path=safe_path(Path(entry.path),"file")
            size=path.lstat().st_size
            budget(size)
            raw=vault._read(path)
            require(len(raw)==size,"Pièce modifiée pendant inventaire")
            item["ciphertexts"].append(ciphertext(entry.name,raw))
        item["status"]="observed"

    def archive_inventory(folder,item):
        safe_path(folder,"dir")
        if not exists(folder):
            return
        path=folder/"pieces_validees.zip"
        if not exists(path):
            # Une préparation sans base ni coffre est indéterminée ; une
            # base ordinaire saine peut seule constater l'absence de reçu.
            if exists(folder/"studio.db") and not backup._creative_copy_protected(folder):
                item["status"]="no-ciphertext-observed"
            return
        safe_path(path,"file")
        with os.fdopen(os.open(path,OPEN_FLAGS),"rb") as stream:
            identity=descriptor_identity(stream.fileno())
            # Borne de lecture du répertoire central ; grands ZIP à examiner
            # séparément. Ne pas ouvrir les autres pièces ou livrables.
            require(identity[2]<=2*1024**3,"Archive trop grande pour diagnostic")
            with _inventory_zip(stream,max_members) as z:
                members=z.infolist()
                seen=set()
                for member in members:
                    name=member.filename
                    if vault.DIRECTORY not in name.replace("\\","/").casefold().split("/"):
                        continue
                    if member.is_dir() and name==reserved:
                        continue
                    require(name.startswith(reserved) and name not in seen
                            and not member.is_dir()
                            and stat.S_IFMT(member.external_attr>>16) in (0,stat.S_IFREG)
                            and not member.external_attr&0x400,"Entrée Creative ambiguë")
                    seen.add(name)
                    budget(member.file_size)
                    with z.open(member) as cipher:
                        raw=cipher.read(vault.MAX_CIPHER+1)
                    require(len(raw)==member.file_size,"Pièce archivée divergente")
                    item["ciphertexts"].append(ciphertext(name[len(reserved):],raw))
            require(descriptor_identity(stream.fileno())==identity,"Archive modifiée")
            verify_path(path,identity)
        item["ciphertexts"].sort(key=lambda row:row["id"])
        # Concordance avec les reçus de la même copie ; pas avec un
        # manifeste auto-déclaré utilisé comme preuve indépendante.
        try:
            safe_path(folder/"studio.db","file")
            with closing(mc._open(folder/"studio.db")) as saved:
                match_receipts(saved,item)
        except (OSError,ValueError,RuntimeError,KeyError,TypeError,sqlite3.Error):
            item["status"]="indeterminate"

    def inspect(scope,label,fn):
        if len(locations)>=max_locations:
            scopes[scope]="limit"
            return
        item=slot(scope,label)
        locations.append(item)
        try:
            fn(item)
        except (OSError,ValueError,RuntimeError,KeyError,TypeError,sqlite3.Error,zipfile.BadZipFile):
            item["status"]="indeterminate"
        # Une empreinte observée mais différente reste visible, jamais un
        # emplacement réputé sain ou une preuve de disparition.

    def scan(scope,root,kind):
        scopes[scope]="observed"
        try:
            if not exists(root):
                scopes[scope]="unavailable" if scope=="external" else "absent"
                return
            safe_path(root,"dir")
            with os.scandir(root) as it:
                children=list(islice(it,max_locations+1))
            if len(children)>max_locations:
                scopes[scope]="limit"
                return
            for entry in sorted(children,key=lambda e:e.name):
                child=Path(entry.path)
                if not entry.is_dir(follow_symlinks=False):
                    # Mutex et autres fichiers ordinaires ne sont pas des
                    # dossiers de copie. Liens inconnus : état indéterminé.
                    if entry.is_symlink() or getattr(child.lstat(),"st_file_attributes",0)&0x400:
                        inspect(scope,entry.name,lambda item:None)
                    continue
                if kind=="restore":
                    safe_path(child,"dir")
                    for suffix in ("",".restauration",".restauration-interrompue"):
                        directory=child/("pieces_validees"+suffix)/vault.DIRECTORY
                        if exists(directory):
                            inspect(scope,entry.name+suffix,lambda item,d=directory:raw_inventory(d,item))
                else:
                    def check_copy(item,child=child,target=None):
                        safe_path(child,"dir")
                        archive_inventory(child if target is None else target,item)
                    if kind=="native":
                        inspect(scope,entry.name,lambda item:check_copy(item,target=child/"common"))
                    elif kind=="external" and exists(child/"common"):
                        inspect(scope,entry.name+"/common",lambda item:check_copy(item,target=child/"common"))
                        if exists(child/"studio.db") or exists(child/"pieces_validees.zip"):
                            inspect(scope,entry.name,check_copy)
                    else:
                        inspect(scope,entry.name,check_copy)
        except (OSError,ValueError,RuntimeError,KeyError,TypeError):
            scopes[scope]="indeterminate"

    with native._offline(cfg) as common:
        expected=_expected_vault(common)
        def live(item):
            raw_inventory(backup._vault(cfg)/vault.DIRECTORY,item)
            if item["status"]=="absent":
                require(not expected,"Coffre actuel manquant")
            else:
                match_receipts(common,item)
        inspect("live","active",live)
        scan("local",backup.backup_dir(cfg),"backup")
        scan("native",Path(cfg.data_dir)/native.ROOT,"native")
        scan("restore",Path(cfg.data_dir)/"archives","restore")
        ext=cfg.get("backup","external_dir",default="")
        if ext:
            scan("external",_external_copy_root(cfg),"external")
        else:
            scopes["external"]="not-configured"
        _owner(cfg,session,confirmed)
        module_witness.check(cfg.db_path,common)
    return {"scopes":scopes,"locations":locations,"inventory_complete":False,
            "external_keys_verified":False,"keys_destroyed":False,
            "copies_erased":False,"erasure_authorized":False,
            "legal_rights_verified":False,"rights_granted":False,"render_allowed":False}


def verify_archived(common,manifest):
    """Contrôler le reçu historique contre le Studio du MÊME bundle.

    Le coordinateur a déjà contrôlé les octets, la provenance et le Cloud.
    Une preuve historique expirée ou retirée ne confère jamais de droit.
    """
    rows=common.execute("SELECT k,v FROM kv WHERE k GLOB ? ORDER BY k",(PREFIX+"*",)).fetchall()
    if not rows:return
    require(manifest is not None and len(rows)<=MAX_RECORDS,"Store Studio du dossier absent")
    projects={p["id"]:p for p in manifest["projects"]}
    assets={a["id"]:a for a in manifest["assets"]}
    origins={r["asset_id"]:r["source"] for r in manifest.get("media_provenance",[])
             if r["source"].get("kind")=="creative_authorized_media"}
    for key,raw in rows:
        parts=key[len(PREFIX):].split(":")
        require(len(parts)==2 and _key(*parts)==key,"Clé de dossier invalide")
        pid,profile=parts
        require(pid in projects,"Projet du dossier absent")
        revisions={r["revision"]:r for r in projects[pid]["revisions"]}
        for entry in _decode(raw,pid,profile)["entries"]:
            if entry["state"]=="withdrawn":continue
            ref=entry["dossier"]["reference"]
            require(ref["revision"] in revisions,"Révision du dossier absente")
            doc=json.loads(revisions[ref["revision"]]["document"])
            require(_digest(doc)==ref["document_sha256"] and _digest(plan(doc,assets,profile))==ref["plan_sha256"],
                    "Plan historique du dossier divergent")
            binding=common.execute("SELECT v FROM kv WHERE k=?",("studio:mission:v1:"+pid,)).fetchone()
            require(binding is not None and json.loads(binding[0])==ref["binding"],"Mission du dossier divergente")
            expected=[]
            for aid in sorted(doc["asset_ids"]):
                if aid not in origins:continue
                source=origins[aid]
                require(source["authorization"]["project_id"]==pid and
                        source["authorization"]["binding"]==ref["binding"],"Source du dossier hors projet")
                expected.append({"asset_id":aid,"version":1,"sha256":source["sha256"]})
            require(_json(expected)==_json(ref["sources"]),"Sources historiques du dossier divergentes")
