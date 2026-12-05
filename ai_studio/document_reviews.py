"""Avis de mission documentaire, distincts des autorisations juridiques d'actions externes.

Les avis sont des décisions d'agents, non une certification juridique. Ils sont liés
au dossier, au fichier exact et à son empreinte ; ils ne changent aucune offre ni approval.
"""
from __future__ import annotations

import hashlib
import json

from .missions import mission_of, task_mission_archived
from .db import iso

VERDICTS = ("favorable", "favorable_reserves", "corrections", "owner_decision")


def _key(mission, path):
    return f"document_review:{mission[0]}:{mission[1]}:" + hashlib.sha256(path.encode("utf-8")).hexdigest()


def _material(ctx, path):
    from .tools.core import _safe_path
    p = _safe_path(ctx, path)
    if p.suffix.lower() not in (".html", ".htm", ".pdf", ".md", ".txt") or not p.is_file():
        raise ValueError("Document absent ou format non pris en charge.")
    if not 0 < p.stat().st_size <= 50 * 1024 * 1024:
        raise ValueError("Document vide ou trop volumineux.")
    return p.relative_to(ctx.cfg.workspace.resolve()).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest()


def record(ctx, path, verdict, notes, before_sale, required_corrections):
    current = ctx.db.task(ctx.task["id"]) if ctx.task is not None else None
    mission = mission_of(current)
    attempt = ctx.claimed_attempt if ctx.claimed_attempt is not None else (ctx.task["attempts"] if ctx.task is not None else None)
    if (ctx.agent != "juridique" or current is None or current["agent"] != "juridique"
            or current["status"] != "running" or current["attempts"] != attempt
            or not mission or task_mission_archived(ctx.db, current)):
        return "Refusé : avis réservé à la tâche juridique en cours dans cette mission."
    if verdict not in VERDICTS:
        return "Verdict invalide."
    fields = (notes, before_sale, required_corrections)
    if any(not isinstance(s, str) or len(s) > 3000 for s in fields) or not notes.strip():
        return "Justifie l'avis et limite chaque champ à 3 000 caractères."
    if verdict in ("favorable", "favorable_reserves") and required_corrections.strip():
        return "Verdict incohérent : les corrections indispensables au livrable exigent corrections ou owner_decision."
    if verdict == "favorable_reserves" and not before_sale.strip():
        return "Indique les réserves non bloquantes dans before_sale."
    if verdict in ("corrections", "owner_decision") and not required_corrections.strip():
        return "Précise les corrections indispensables ou la décision exacte attendue."
    rel, sha = _material(ctx, path)
    data = {"path": rel, "sha256": sha, "verdict": verdict, "notes": notes.strip(),
            "before_sale": before_sale.strip(), "required_corrections": required_corrections.strip(),
            "task_id": current["id"], "attempt": current["attempts"], "at": iso()}
    ctx.db.kv_set(_key(mission, rel), json.dumps(data, ensure_ascii=False))
    ctx.db.log("juridique", "juridique", f"Avis documentaire {verdict} : {rel}", current["id"])
    return "Avis documentaire enregistré : " + verdict + ". Aucune vente, publication ni action externe autorisée."


def read(ctx, mission, path):
    rel, sha = _material(ctx, path)
    raw = ctx.db.kv_get(_key(mission, rel))
    if not raw:
        return None, "Aucun avis structuré pour ce document dans cette mission."
    data = json.loads(raw)
    if data["sha256"] != sha:
        return None, "Avis périmé : le document a changé depuis la relecture."
    task = ctx.db.task(data["task_id"])
    if (task is None or mission_of(task) != mission or task["agent"] != "juridique"
            or task["status"] != "done" or task["attempts"] != data["attempt"]):
        return None, "Avis non finalisé par la tâche juridique correspondante."
    return data, ""


def get(ctx, path):
    mission = mission_of(ctx.task)
    if ctx.agent not in ("pdg", "chef_projet") or not mission:
        return "Refusé : avis lisible par la direction dans sa mission."
    data, error = read(ctx, mission, path)
    if error:
        return error
    return json.dumps(data, ensure_ascii=False) + "\nCet avis documentaire n'autorise aucune vente ni action externe."
