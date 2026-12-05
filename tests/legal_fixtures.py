"""Relecture fictive via le vrai circuit, sans transport externe ni modèle payant."""
from ai_studio import legal
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool


def read_all(ctx, approval_id):
    """Lit tous les segments via le vrai outil ; les tests négatifs gardent le refus."""
    row = ctx.db.approval(approval_id)
    for part in range(legal.material_count(row)):
        result = run_tool("legal_read_material", ctx, {"approval_id": approval_id, "part": part})
        if result.startswith("Refusé"):
            return False
    return True


def review_ok(cfg, db, approval_id):
    legal.queue_reviews(cfg, db)
    row = db.approval(approval_id)
    if row["status"] != "review":
        raise AssertionError("Une tâche de relecture est attendue.")
    ctx = ToolContext(cfg, db, "juridique", db.task(row["review_task"]), list(ROLES))
    if not read_all(ctx, approval_id):
        raise AssertionError("Lecture du dossier figé refusée.")
    result = run_tool("legal_review", ctx, {"approval_id": approval_id, "verdict": "ok", "notes": "Avis fictif conforme."})
    final = db.approval(approval_id)
    if final["status"] != "pending" or not legal.ready_for_owner(cfg, final):
        raise AssertionError(result)
    return final
