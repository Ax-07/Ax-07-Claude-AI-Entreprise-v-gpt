"""Envoi d'un export du montage au Centre de décisions (refonte du studio, étape 3b, 07/12/2026).

Un export rendu (`studio-edit`, statut « succeeded ») devient une demande `youtube_upload`, exactement comme une
vidéo de l'agent Vidéo :
- le fichier est relu et son empreinte comparée à celle validée au rendu, puis copié dans `data/videos/<id>/video.mp4`
  (hors de l'espace des agents, même dossier et même nettoyage que les rendus de l'agent) ;
- une ligne `videos` (statut « proposed », slug `montage-<export>`) le suit jusqu'à la publication ou au refus ;
- le dossier de relecture juridique décrit le montage (pistes, textes à l'écran, médias et licences déclarées) ;
- chaque média doit avoir des droits déclarés suffisants (détenus, sous licence, domaine public).
Rien ne part sans la relecture du Juridique puis la validation du propriétaire (approvals.decide).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil

from .db import iso

PRIVACY = ("private", "unlisted", "public")
FIELDS = {"export_id", "channel", "title", "description", "tags", "privacy", "confirm"}
LICENSE_LABELS = {"owned": "droits détenus", "licensed": "sous licence", "public_domain": "domaine public",
                  "unknown": "inconnu", "restricted": "usage restreint"}


class Conflict(Exception):
    """Export déjà proposé, publié, ou modifié depuis son rendu."""


def _text(value, name, maximum, minimum=0) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} : texte attendu")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise ValueError(f"{name} : {minimum} à {maximum} caractères")
    if "<" in value or ">" in value:                     # refusé par YouTube dans le titre et la description
        raise ValueError(f"{name} : caractères < et > refusés par YouTube")
    return value


def _tags(value) -> list[str]:
    if isinstance(value, str):
        value = [t for t in re.split(r"[,\n]", value)]
    if not isinstance(value, list) or len(value) > 30:
        raise ValueError("Mots-clés : 30 au plus")
    tags = [_text(t, "Mot-clé", 60) for t in value]
    return [t for t in tags if t]


def slug(export_id: str) -> str:
    return "montage-" + export_id


def _export(cfg, export_id):
    """Export rendu, son plan figé, le projet et les médias, lus sous l'accès commun du studio."""
    from .studio.cooperation import access
    from .studio.render.jobs import Queue
    from .studio.repository import Store
    if not isinstance(export_id, str) or not re.fullmatch(r"[0-9a-f]{32}", export_id):
        raise ValueError("Export inconnu")
    with access(cfg):
        store = Store(cfg)
        queue = Queue(store)
        with queue.transaction() as conn:
            job = queue.row(conn, export_id)
        if job["status"] != "succeeded" or not job["result"]:
            raise ValueError("Seul un export rendu et validé peut être proposé")
        root = (store.root / "exports").resolve()
        path = (root / job["result"]["filename"]).resolve()
        if root not in path.parents or not path.is_file():
            raise Conflict("Fichier de l'export introuvable : refaire l'export")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != job["result"]["sha256"]:
            raise Conflict("Le fichier de l'export a changé depuis son rendu : refaire l'export")
        project = store.get(job["project_id"])
        assets = {a["id"]: a for a in store.media_list()}
    return job, data, project, assets


def montage_snapshot(job, project, assets, title, description) -> dict:
    """Description relisible du montage, pour le Juridique (pas de binaire, seulement ce qui est montré et entendu)."""
    ticks = 240000
    scenes = []
    for i, clip in enumerate(sorted(job["plan"]["clips"], key=lambda c: (c["start"], c["kind"])), 1):
        a = assets.get(clip["asset_id"]) if clip["asset_id"] else None
        scene = {"n": i, "debut_s": round(clip["start"] / ticks, 2), "duree_s": round(clip["duration"] / ticks, 2),
                 "type": clip["kind"]}
        if clip["asset_id"] is None:
            scene["texte_a_l_ecran"] = clip.get("text", "")
        else:
            lic = (a or {}).get("license") or {}
            scene.update({"media": (a or {}).get("filename", "média supprimé"),
                          "licence": LICENSE_LABELS.get(lic.get("status"), lic.get("status", "inconnu")),
                          "titulaire": lic.get("holder", ""), "reference": lic.get("reference", "")})
        scenes.append(scene)
    settings = job["plan"]["settings"]
    return {"title": title, "description": description, "source": "montage du propriétaire (studio de montage)",
            "project": project["document"]["name"], "revision": job["revision"], "export": job["id"],
            "format": f"{settings.get('width')}x{settings.get('height')}",
            "duration_s": round(job["plan"]["duration_ticks"] / ticks, 2), "scenes": scenes}


def _require_rights(job, assets):
    from .studio.templates.models import ALLOWED_LICENSES
    missing = sorted({(assets.get(c["asset_id"]) or {}).get("filename", "média supprimé")
                      for c in job["plan"]["clips"] if c["asset_id"] is not None
                      and ((assets.get(c["asset_id"]) or {}).get("license") or {}).get("status") not in ALLOWED_LICENSES})
    if missing:
        raise ValueError("Droits à déclarer dans la médiathèque avant publication : " + ", ".join(missing)[:150])


def propose(cfg, db, body: dict) -> dict:
    from .video import channel as get_channel, videos_dir, VideoError
    if not isinstance(body, dict) or set(body) != FIELDS:
        raise ValueError("Paramètres de publication invalides")
    if body["confirm"] is not True:
        raise ValueError("Confirmer l'envoi au Centre de décisions")
    title = _text(body["title"], "Titre", 100, 1)
    description = _text(body["description"], "Description", 4500)
    tags = _tags(body["tags"])
    if body["privacy"] not in PRIVACY:
        raise ValueError("Visibilité : privée, non répertoriée ou publique")
    try:
        ch = get_channel(cfg, str(body["channel"]))
    except VideoError as e:
        raise ValueError(str(e)[:200]) from None
    job, data, project, assets = _export(cfg, body["export_id"])
    _require_rights(job, assets)
    name = slug(job["id"])
    busy = db.one("SELECT id, status FROM videos WHERE slug=? AND status IN ('proposed','published') "
                  "ORDER BY id DESC LIMIT 1", (name,))
    if busy:
        raise Conflict(f"Export déjà {'publié' if busy['status'] == 'published' else 'en attente de décision'} "
                       f"(vidéo n°{busy['id']})")
    snapshot = montage_snapshot(job, project, assets, title, description)
    settings = job["plan"]["settings"]
    fmt = "short" if settings.get("height", 0) > settings.get("width", 0) else "long"
    stamp = iso()
    vid = db.run("INSERT INTO videos(channel, slug, title, format, storyboard, storyboard_json, status, created_at, updated_at) "
                 "VALUES (?,?,?,?,?,?, 'rendering', ?, ?)",
                 (ch["id"], name, title, fmt, "", json.dumps(snapshot, ensure_ascii=False), stamp, stamp))
    folder = videos_dir(cfg) / str(vid)
    try:
        folder.mkdir(parents=True, exist_ok=False)
        final = folder / "video.mp4"
        with open(final, "xb") as f:                      # création exclusive : jamais un fichier existant
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        sha = hashlib.sha256(final.read_bytes()).hexdigest()
        if sha != job["result"]["sha256"]:
            raise Conflict("Copie de l'export altérée : réessayer")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        db.run("UPDATE videos SET status='failed', updated_at=? WHERE id=?", (iso(), vid))
        raise
    lang = str(ch.get("language", "fr"))[:2]
    full = description
    if ch.get("description_footer"):
        full = (full + "\n\n" + str(ch["description_footer"]).strip()).strip()
    payload = {"video_id": vid, "channel": ch["id"], "file": str(final), "sha256": sha,
               "size_mb": round(len(data) / 1e6, 2), "duration": job["result"].get("duration"), "title": title,
               "description": full[:5000], "tags": tags, "category_id": str(ch.get("category_id", "27")),
               "language": lang, "privacy": body["privacy"], "token_env": ch.get("token_env", "YOUTUBE_REFRESH_TOKEN"),
               "storyboard": "", "storyboard_snapshot": snapshot, "narration": "", "publish_at": "",
               "montage_export": job["id"], "montage_project": job["project_id"], "montage_revision": job["revision"]}
    reason = f"Montage « {project['document']['name']} » (révision {job['revision']}, export {job['id'][:8]})"
    aid = db.add_approval("proprietaire", None, "youtube_upload", payload, reason)
    db.run("UPDATE videos SET status='proposed', file=?, sha256=?, duration=?, approval_id=?, updated_at=? WHERE id=?",
           (str(final), sha, job["result"].get("duration"), aid, iso(), vid))
    db.log("proprietaire", "approval", f"Montage proposé à la publication : vidéo n°{vid} « {title} » (demande #{aid})")
    return {"approval_id": aid, "video_id": vid, "status": "proposed"}


def status(db, export_ids) -> dict:
    """État de publication des exports affichés dans l'éditeur (dernière vidéo de chaque export)."""
    out = {}
    for eid in export_ids:
        if isinstance(eid, str) and re.fullmatch(r"[0-9a-f]{32}", eid):
            r = db.one("SELECT id, status, approval_id, url FROM videos WHERE slug=? ORDER BY id DESC LIMIT 1", (slug(eid),))
            if r:
                out[eid] = {"video_id": r["id"], "status": r["status"], "approval_id": r["approval_id"], "url": r["url"]}
    return out


def handle(cfg, db, body: dict) -> dict:
    """Route /api/studio/publication : `propose` ou `status` (liste d'exports)."""
    if isinstance(body, dict) and body.get("action") == "status" and set(body) == {"action", "exports"}:
        if not isinstance(body["exports"], list) or len(body["exports"]) > 200:
            raise ValueError("Liste d'exports invalide")
        return status(db, body["exports"])
    if isinstance(body, dict) and body.get("action") == "propose":
        return propose(cfg, db, {k: v for k, v in body.items() if k != "action"})
    raise ValueError("Action de publication inconnue")

