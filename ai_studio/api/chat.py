"""API du tableau de bord : discussions avec l'équipe et mode texte sélectionné.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations


from ..agents import ROLES
from .common import ApiError
from .pilotage import task_detail


def _post_chat_thread(cfg, db, body, **_):
    from ..chat import new_thread
    return {"id": new_thread(db)}


def _chat_history(db, thread: int = 0) -> dict:
    from ..chat import history, latest_thread
    thread = thread or latest_thread(db)
    t = db.one("SELECT * FROM chat_threads WHERE id=?", (thread,)) if thread else None
    return {"thread": dict(t) if t else None, "messages": history(db, thread) if t else []}


def _chat_threads(db) -> list[dict]:
    from ..chat import threads
    return threads(db)


def _create_selected_text(cfg, db, body):
    """Création locale d'une tâche autonome, sans appel ni planification."""
    if (not isinstance(body, dict) or set(body) != {"agent", "title", "description"}
            or any(not isinstance(body[k], str) for k in ("agent", "title", "description"))):
        raise ApiError(400, "Tâche individuelle invalide")
    agent, title, description = body["agent"], body["title"].strip(), body["description"].strip()
    if agent not in ROLES or not 1 <= len(title) <= 200 or not 1 <= len(description) <= 20000:
        raise ApiError(400, "Agent, titre ou consigne invalide")
    tid = db.add_task(title, agent, description, created_by="owner", selected_text_only=True)
    db.log("proprietaire", "task", f"Tâche textuelle #{tid} créée", tid)
    return task_detail(cfg, db, tid)


def _execute_selected_text(cfg, db, task_id, body):
    """Port propriétaire opt-in. Aucun cycle général ni appel sans confirmation."""
    from ..runner import _confirmed_text_matches
    from ..orchestrator import Studio
    from copy import deepcopy
    from ..llm import make_llm, LLMError, resolve_provider, OPENAI_URL
    if (not isinstance(body, dict) or set(body) != {"confirm", "digest", "max_micros"}
            or body["confirm"] is not True):
        raise ApiError(400, "Confirmation explicite requise")
    if task_id <= 0:
        raise ApiError(400, "Identifiant invalide")
    confirmation = {"digest": body["digest"], "max_micros": body["max_micros"]}
    task = db.task(task_id)
    if not _confirmed_text_matches(cfg, db, task, confirmation):
        raise ApiError(409, "Tâche, configuration ou confirmation non éligible")
    # Même configuration figée pour le client, le modèle, la réservation et
    # le règlement. L'original reste partagé avec les autres routes.
    frozen = deepcopy(cfg)
    if not _confirmed_text_matches(frozen, db, task, confirmation):
        raise ApiError(409, "Configuration modifiée avant exécution")
    provider = resolve_provider(frozen)
    frozen.data["provider"] = provider
    if not _confirmed_text_matches(frozen, db, task, confirmation):
        raise ApiError(409, "Fournisseur modifié avant exécution")
    try:
        # Construction native uniquement, le runner refait le contrôle après claim.
        client = make_llm(frozen)
    except LLMError:
        raise ApiError(409, "Fournisseur indisponible") from None
    if (getattr(client, "provider", provider) != provider
            or (provider == "openai" and getattr(client, "url", OPENAI_URL) != OPENAI_URL)):
        raise ApiError(409, "Destination fournisseur divergente")
    outcome = Studio(frozen, db, client).run_selected_text(task_id, confirmation=confirmation)
    if outcome == "skipped":
        raise ApiError(409, "Tâche déjà acquise ou confirmation périmée")
    return {"status": outcome, "task": task_detail(cfg, db, task_id)}


def _chat_send(cfg, db, body: dict) -> dict:
    from ..chat import send, ChatBusy
    try:
        return send(cfg, db, body.get("text", ""), int(body.get("thread") or 0) or None)
    except ChatBusy as e:
        raise ApiError(409, str(e)) from None
    except ValueError as e:
        raise ApiError(400, str(e))
