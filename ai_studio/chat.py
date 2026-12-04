"""Discussion en direct entre le propriétaire et le PDG, depuis le tableau de bord.

Le PDG répond tout de suite (appel synchrone au modèle fort). Il peut consulter l'état de l'entreprise et, si le
propriétaire le demande, lancer le travail : objectif pour une mission de fond, tâche pour une demande précise.
Il ne fait pas le travail lui-même dans la discussion : les agents s'en chargent au cycle suivant.
"""
from __future__ import annotations

from .log_privacy import tool_event

from .agents import ROLES, system_prompt
from .db import iso
from .llm import BudgetGuard, BudgetExceeded, LLMError, make_llm, models_for
from .tools import REGISTRY, ToolContext, run_tool

LLM_FACTORY = None          # remplacé par un faux modèle dans les tests
HISTORY = 16                # messages repris comme contexte (les plus récents)
MAX_STEPS = 6
TOOLS = ["launch_mission", "assign_project_manager", "mission_status", "company_stats", "budget_status", "list_tasks", "get_task_result",
         "list_orders", "list_offers", "list_sales", "recall", "search_library"]

CHAT_RULES = """
Tu es en DISCUSSION DIRECTE avec le propriétaire, dans le tableau de bord. Règles de la discussion :
- Réponds comme un dirigeant à son associé : court, clair, concret, en français, en le tutoyant. Pas de longs rapports.
- Pour répondre sur l'état de l'entreprise, consulte les outils (company_stats, list_tasks, list_orders…) plutôt que d'inventer.
- Tout travail demandé par le propriétaire devient une MISSION numérotée, suivie dans le tableau des missions : lance-la
  avec launch_mission (mission simple : agent + consigne ; plusieurs étapes ou agents : project_manager=true). Pour une
  mission existante, utilise assign_project_manager avec la consigne exacte du propriétaire comme brief (sans résumé ni ajout),
  uniquement si le propriétaire demande de poursuivre/corriger ; mission_status pour une consultation. Ne prétends jamais
  avoir transmis ou lancé un travail si l'outil refuse. Dis le résultat exact et ce qui va se passer. Ne confonds pas le numéro d'une mission avec celui d'une tâche.
- Si la demande est ambiguë au point de risquer du travail inutile, pose UNE question courte avant de lancer quoi que ce soit.
- Tu ne fais pas le travail toi-même dans la discussion : les agents s'en chargent au prochain cycle du moteur.
- Les règles permanentes restent valables : toute action externe passe par la validation du propriétaire."""


def threads(db, limit: int = 50) -> list[dict]:
    """Discussions, la plus récente en premier, avec leur nombre de messages et leur coût."""
    rows = db.q("SELECT t.*, COUNT(c.id) AS messages, COALESCE(SUM(c.cost_usd),0) AS cost_usd FROM chat_threads t "
                "LEFT JOIN chat c ON c.thread_id=t.id GROUP BY t.id "
                "ORDER BY t.updated_at DESC, COUNT(c.id)=0 DESC, MAX(c.id) DESC, t.id DESC LIMIT ?", (int(limit),))
    return [dict(r) for r in rows]


def new_thread(db, title: str = "Nouvelle discussion") -> int:
    return db.run("INSERT INTO chat_threads(title, created_at, updated_at) VALUES (?,?,?)", (title, iso(), iso()))


def latest_thread(db) -> int | None:
    t = threads(db, 1)
    return t[0]["id"] if t else None


def history(db, thread: int | None = None, limit: int = 200) -> list[dict]:
    thread = thread or latest_thread(db)
    if not thread:
        return []
    rows = db.q("SELECT id, role, text, cost_usd, created_at FROM chat WHERE thread_id=? ORDER BY id DESC LIMIT ?", (int(thread), int(limit)))
    return [dict(r) for r in reversed(rows)]


def _messages(db, thread: int) -> list[dict]:
    msgs = []
    for r in history(db, thread, HISTORY):
        role = "user" if r["role"] == "owner" else "assistant"
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += "\n\n" + r["text"]
        else:
            msgs.append({"role": role, "content": r["text"]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


class ChatBusy(RuntimeError):
    """Le fil est occupé ; aucune nouvelle consigne n'a été enregistrée."""


def send(cfg, db, text: str, thread: int | None = None) -> dict:
    """Enregistre le message du propriétaire, fait répondre le PDG et renvoie sa réponse."""
    text = " ".join(str(text or "").split()) if "\n" not in str(text or "") else str(text).strip()
    if not text:
        raise ValueError("Message vide.")
    if len(text) > 4000:
        raise ValueError("Message trop long (4 000 caractères au maximum).")
    if thread and not db.one("SELECT 1 FROM chat_threads WHERE id=?", (int(thread),)):
        raise ValueError("Discussion introuvable.")
    # La réservation R05 protège l'appel, mais pas les écritures de contexte
    # effectuées avant/après celui-ci. Sérialiser le fil entier avec la
    # primitive native, sans bloquer les autres discussions.
    from contextlib import ExitStack
    from .process_lock import acquire, execution_mode_gate, task_gate, MaintenanceBusy
    if cfg.get("runtime", "selected_text_enabled", default=False) is True:
        raise ChatBusy("Discussion générale indisponible en mode individuel.")
    with ExitStack() as stack:
        try:
            stack.enter_context(execution_mode_gate(cfg.db_path))
            stack.enter_context(task_gate(cfg.db_path))
            from .parallel_incident import KEY
            if db.kv_get(KEY) is not None:
                raise ChatBusy("Incident documentaire non résolu : discussion suspendue.")
            if not thread:
                thread = new_thread(db)
            thread = int(thread)
            stack.enter_context(acquire(cfg.db_path, exclusive=True,
                                        lock_name=f"studio.chat.{thread}.lock"))
        except MaintenanceBusy:
            raise ChatBusy("Discussion occupée : consulte son historique avant de renvoyer un message.") from None
        return _send_locked(cfg, db, text, thread)


def _send_locked(cfg, db, text, thread):
    if db.one("SELECT title FROM chat_threads WHERE id=?", (thread,))["title"] == "Nouvelle discussion":
        title = text.split("\n")[0]
        db.run("UPDATE chat_threads SET title=? WHERE id=?", (title[:60] + ("…" if len(title) > 60 else ""), thread))
    db.run("INSERT INTO chat(role, text, thread_id, created_at) VALUES ('owner', ?, ?, ?)", (text, thread, iso()))
    db.log("proprietaire", "chat", "Message au PDG reçu")
    role = ROLES["pdg"]
    guard = BudgetGuard(cfg, db)
    model = models_for(cfg)["strong"]
    ctx = ToolContext(cfg, db, "pdg", None, list(ROLES))
    ctx.allowed = frozenset(TOOLS)        # en discussion, le PDG n'a que les outils de consultation et de lancement
    from .audit import rules_text
    system = [{"type": "text", "text": system_prompt(role, cfg) + rules_text(db, "pdg") + "\n" + CHAT_RULES, "cache_control": {"type": "ephemeral"}}]
    tools = [REGISTRY[n].spec() for n in TOOLS if n in REGISTRY and REGISTRY[n].available()]
    messages, answer, cost, actions = _messages(db, thread), "", 0.0, []
    attempts, receipts = {}, []
    try:
        llm = (LLM_FACTORY or make_llm)(cfg)
        for step in range(MAX_STEPS):
            rid, max_out = guard.reserve("pdg", None, model, system, messages, tools, int(cfg["runtime"]["max_output_tokens"]),
                                         operation_key=f"chat:{thread}")
            try:
                resp = llm.complete(model, system, messages, tools, max_out)
            except BaseException as exc:
                guard.fail(rid, confirmed=isinstance(exc, LLMError) and not exc.uncertain)
                if isinstance(exc, Exception) and not isinstance(exc, LLMError):
                    raise LLMError("Appel interrompu : réconciliation financière requise.", uncertain=True) from None
                raise
            try:
                cost += guard.settle(rid, "pdg", None, model, resp.get("usage", {}))
            except LLMError:
                raise
            except Exception:
                guard.mark_uncertain(rid)
                raise LLMError("Règlement interrompu : réconciliation financière requise.", uncertain=True) from None
            content = resp.get("content", [])
            messages.append({"role": "assistant", "content": content})
            texts = [b.get("text", "") for b in content if b.get("type") == "text" and b.get("text")]
            if texts:
                answer = "\n".join(texts).strip()
            calls = [b for b in content if b.get("type") == "tool_use"]
            if not calls:
                break
            results = []
            for c in calls:
                import json
                name, args = c["name"], c.get("input") or {}
                mutation = name in ("launch_mission", "assign_project_manager")
                key = (name, json.dumps(args, ensure_ascii=False, sort_keys=True))
                if mutation and key in attempts:
                    out = "Appel identique déjà traité dans cette discussion : " + attempts[key]
                else:
                    # La consigne vient du message enregistré, non d'une paraphrase du modèle.
                    if name == "assign_project_manager" and args.get("brief"):
                        args = dict(args, brief=text)
                    out = run_tool(name, ctx, args)
                    if mutation:
                        attempts[key] = out
                        receipts.append(out)
                        if (out.startswith(("Mission #", "Chef de projet nommé", "Consigne enregistrée", "Cette mission avait déjà"))
                                and "nomination non effectuée" not in out):
                            actions.append(out)
                db.log("pdg", "tool", tool_event(name, out, known_names=REGISTRY, discussion=True))
                results.append({"type": "tool_result", "tool_use_id": c["id"], "content": out})
            messages.append({"role": "user", "content": results})
        else:
            answer = "\n".join(receipts) if receipts else (answer or "Je n’ai pas pu terminer ma réponse dans la limite d’étapes.")
    except BudgetExceeded as e:
        answer = f"Je ne peux pas répondre : budget atteint ({e})."
    except LLMError as e:
        answer = f"Je ne peux pas répondre pour l'instant (erreur du modèle : {e})."
    answer = answer or ("\n".join(receipts) if receipts else "(pas de réponse)")
    if receipts and not actions:
        answer = "\n".join(receipts)
    mid = db.run("INSERT INTO chat(role, text, cost_usd, thread_id, created_at) VALUES ('pdg', ?, ?, ?, ?)", (answer, round(cost, 6), thread, iso()))
    db.run("UPDATE chat_threads SET updated_at=? WHERE id=?", (iso(), thread))
    return {"id": mid, "role": "pdg", "text": answer, "cost_usd": round(cost, 6), "actions": actions, "thread": thread}
