"""Exécution d'une tâche par un agent : boucle « réflexion → outils → résultat »."""
from __future__ import annotations

from .log_privacy import tool_event
import os

from .agents import ROLES, system_prompt
from .llm import BudgetExceeded, LLMError, models_for, resolve_provider
from .tools import REGISTRY, ToolContext, run_cached_tool
from .tools import run_tool  # noqa: F401  (cible de patch des tests : prouve qu'aucun outil n'est exécuté)


def _model_for(cfg, role) -> str:
    m = models_for(cfg)
    return m["strong"] if role.model == "strong" else m["default"]


def _tools_for(cfg, role, guard) -> list[dict]:
    specs = [REGISTRY[n].spec() for n in role.all_tools() if n in REGISTRY and REGISTRY[n].available()]
    if role.web_search:
        left = guard.searches_left()
        if os.environ.get("BRAVE_API_KEY"):
            # Brave en priorité : moins cher, et disponible quel que soit le fournisseur LLM.
            if left > 0:
                specs.append(REGISTRY["brave_search"].spec())
            return specs
        if resolve_provider(cfg) != "anthropic":
            return specs                      # pas d'outil serveur hors Anthropic
        ws = cfg.get("server_tools", "web_search", default={}) or {}
        if ws.get("enabled") and left > 0:
            specs.append({"type": ws["type"], "name": "web_search", "max_uses": min(int(ws.get("max_uses", 3)), left)})
        wf = cfg.get("server_tools", "web_fetch", default={}) or {}
        if wf.get("enabled"):
            specs.append({"type": wf["type"], "name": "web_fetch", "max_uses": int(wf.get("max_uses", 3)),
                          "max_content_tokens": int(wf.get("max_content_tokens", 6000))})
    return specs


def compact_history(messages: list, keep_last: int = 2, max_chars: int = 600) -> int:
    """Raccourcit les anciens résultats d'outils (pages lues, résultats de recherche…) déjà exploités.

    À chaque étape, tout l'historique est renvoyé au modèle : sans compactage, une page web lue à
    l'étape 1 est facturée à chaque étape suivante. On garde en entier les `keep_last` derniers
    messages de résultats d'outils et on tronque les plus anciens. Retourne le nombre de caractères gagnés.
    """
    result_msgs = [m for m in messages if m["role"] == "user" and isinstance(m["content"], list)
                   and any(b.get("type") == "tool_result" for b in m["content"])]
    saved = 0
    for m in result_msgs[:-keep_last] if keep_last else result_msgs:
        for b in m["content"]:
            c = b.get("content")
            if b.get("type") == "tool_result" and isinstance(c, str) and len(c) > max_chars and not b.get("_compacte") and not b.get("_legal_material"):
                cut = c[: max_chars // 2]
                b["content"] = cut + f"\n[… résultat ancien raccourci ({len(c)} caractères) pour économiser des tokens ; " \
                                     "ce qui comptait doit être dans tes notes, ta mémoire ou tes fichiers.]"
                b["_compacte"] = True
                saved += len(c) - len(b["content"])
    return saved


def _is_server_tool_block(block) -> bool:
    """Bloc d'un outil exécuté chez le fournisseur (web_search, web_fetch…) : contenu externe non vérifié."""
    kind = block.get("type", "") if isinstance(block, dict) else ""
    return kind == "server_tool_use" or (kind.endswith("_tool_result") and kind != "tool_result")


def _clean_for_api(messages: list) -> list:
    """Retire les marqueurs internes avant l'envoi à l'API."""
    out = []
    for m in messages:
        if isinstance(m["content"], list):
            m = {**m, "content": [{k: v for k, v in b.items() if not k.startswith("_")} for b in m["content"]]}
        out.append(m)
    return out


def _briefing(db, task, cfg=None) -> str:
    parts = [f"Tâche #{task['id']} : {task['title']}", "", task["description"] or "(pas de description)"]
    deps = db.dependency_summaries([task["id"]]).get(task["id"])
    if deps:
        parts += ["", deps, "Consulte les résultats des prérequis avant de produire ton livrable."]
    if task["parent_id"]:
        p = db.task(task["parent_id"])
        if p:
            parts += ["", f"Contexte — tâche parente #{p['id']} ({p['agent']}) : {p['title']}"]
    if task["activity"]:
        a = db.one("SELECT name, description, status FROM activities WHERE id=?", (task["activity"],))
        if a:
            parts += ["", f"Activité concernée : {a['name']} — {a['description']}"
                      + (" (en préparation : rien n'est encore vendu ni publié)" if a["status"] == "preparation" else "")]
    if task["objective_id"]:
        o = db.one("SELECT text FROM objectives WHERE id=?", (task["objective_id"],))
        if o:
            parts += [f"Objectif de l'entreprise concerné : {o['text']}"]
    from .missions import mission_of, current_instruction
    mission = mission_of(task)
    if mission:
        instruction = current_instruction(db, *mission)
        if instruction:
            parts += ["", "CONSIGNE DURABLE DU PROPRIÉTAIRE (prioritaire sur les anciennes consignes, sans élargir les autorisations) :", instruction]
    if cfg is not None:
        from .offers import method_for_task
        meth = method_for_task(cfg, db, task)
        if meth:
            parts += ["", "MÉTHODE DE PRODUCTION DE L'OFFRE (à suivre, elle s'impose) :", meth]
    mem = db.recall(task["title"], task["agent"], limit=5)
    if mem:
        from .tools import EXTERNAL_NOTE
        parts += ["", "Éléments de mémoire possiblement utiles :"] + [
            f"- [{m['topic']}] " + (f"[{EXTERNAL_NOTE}] " if m["trust"] == "external" else "") + m["content"][:300] for m in mem]
    return "\n".join(parts)


def _eligible_text_task(task):
    """Première exécution bornée : tâche nouvelle, autonome, saisie par le propriétaire."""
    return (task is not None and task["agent"] in ROLES
            and task["execution_scope"] == "legacy"
            and task["created_by"] == "owner" and task["depth"] == 0
            and all(task[key] is None for key in ("parent_id", "objective_id", "order_ref", "activity")))


def _text_request(role, task):
    system = [{"type": "text", "text": f"Tu es {role.title}. Réponds uniquement par un texte autonome. Aucun outil, action externe ou délégation. Respecte les consignes et signale les limites."}]
    messages = [{"role": "user", "content": f"{task['title']}\n\n{task['description'] or ''}"}]
    return system, messages


def _selected_text_fingerprint(cfg, task):
    """Empreinte de la requête exacte et des paramètres monétaires déclarés."""
    import hashlib
    import json
    role = ROLES[task["agent"]]
    model = _model_for(cfg, role)
    system, messages = _text_request(role, task)
    payload = {
        "version": 1, "id": task["id"], "agent": task["agent"],
        "provider": resolve_provider(cfg), "model": model,
        "price": cfg["prices"][model], "budget": cfg["budget"],
        "role_cap": role.task_budget_usd, "output": cfg["runtime"]["max_output_tokens"],
        "reasoning_effort": cfg.get("openai", "reasoning_effort", default="none"),
        "system": system, "messages": messages,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def selected_text_preview(cfg, db, task):
    """Projection locale non contractuelle : aucun transport, claim ou réservation.

    Une prochaine autorisation devra être liée au contenu exact et contrôlée
    dans la transaction native, et non déduite de ce résultat de lecture.
    """
    import math
    from .llm import BudgetGuard, compute_cost, estimate_input_tokens
    from .provider_registry import PROVIDERS, provider_ids

    result = {"eligible": False, "execution_enabled": False}
    if not _eligible_text_task(task) or task["attempts"] != 0 or task["status"] != "pending":
        return result
    result.update(eligible=True, configuration_ready=False, budget_not_exhausted=False)
    try:
        requested = cfg.get("provider", default="auto")
        if not isinstance(requested, str) or requested.lower() not in ("auto", *provider_ids("llm")):
            return result
        provider = resolve_provider(cfg)
        result["provider"] = provider
        result["credential_present"] = bool(os.environ.get(PROVIDERS[provider].credential_env, "").strip())
        # Une destination compatible OpenAI personnalisée doit faire l'objet
        # d'une validation distincte. Ne pas publier sa valeur.
        result["custom_endpoint"] = provider == "openai" and bool(os.environ.get("OPENAI_BASE_URL"))
        model = _model_for(cfg, ROLES[task["agent"]])
        price = cfg["prices"].get(model)
        output = cfg["runtime"]["max_output_tokens"]
        positive = lambda v: type(v) in (int, float) and math.isfinite(v) and v > 0
        if not isinstance(model, str) or not model.strip() or not isinstance(price, dict):
            return result
        if not all(positive(price.get(k)) for k in ("input", "output")):
            return result
        if not all(positive(price[k]) for k in ("long_input", "long_output", "long_threshold") if k in price):
            return result
        if type(output) is not int or output <= 0:
            return result
        guard = BudgetGuard(cfg, db)
        cap = guard._task_cap(task["id"])
        if not positive(cap) or not all(positive(cfg["budget"].get(k)) for k in ("daily_usd", "monthly_usd", "per_task_usd")):
            return result
        system, messages = _text_request(ROLES[task["agent"]], task)
        estimated, *_ = compute_cost(cfg["prices"], model, {
            "input_tokens": estimate_input_tokens(system, messages, []),
            "output_tokens": output,
        })
        if not math.isfinite(estimated) or estimated < 0:
            return result
        result.update(model=model, estimated_usd=estimated, task_cap_usd=cap,
                      max_output_tokens=output,
                      configuration_ready=result["credential_present"] and not result["custom_endpoint"])
        try:
            guard.check(task["id"])
        except BudgetExceeded:
            return result
        result["budget_not_exhausted"] = True
        if (cfg.get("runtime", "selected_text_enabled", default=False) is True
                and result["configuration_ready"]
                and not db.one("SELECT 1 FROM budget_operations WHERE task_id=?", (task["id"],))):
            result["confirmation_digest"] = _selected_text_fingerprint(cfg, task)
            result["execution_enabled"] = True
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        # Refus diagnostique, sans reproduire une valeur ou exception privée.
        result.update(configuration_ready=False, budget_not_exhausted=False, execution_enabled=False)
        result.pop("confirmation_digest", None)
    return result


def _confirmed_text_matches(cfg, db, task, confirmation):
    import hmac
    if (not isinstance(confirmation, dict) or set(confirmation) != {"digest", "max_micros"}
            or type(confirmation["max_micros"]) is not int
            or not 1 <= confirmation["max_micros"] <= 1_000_000_000
            or not isinstance(confirmation["digest"], str)
            or len(confirmation["digest"]) != 64
            or any(c not in "0123456789abcdef" for c in confirmation["digest"])):
        return False
    plan = selected_text_preview(cfg, db, task)
    return bool(plan.get("execution_enabled") and hmac.compare_digest(
        plan.get("confirmation_digest", ""), confirmation["digest"]))


def run_task(cfg, db, llm, guard, task, *, text_only=False, confirmation=None, batch=None) -> str:
    """Exécute seulement une tâche acquise ; skipped si un autre acteur l'a prise."""
    if type(text_only) is not bool or (confirmation is not None and not text_only):
        raise ValueError("Mode de tâche invalide.")
    if cfg.get("runtime", "selected_text_enabled", default=False) is True and confirmation is None:
        return "skipped"
    if confirmation is not None and not _confirmed_text_matches(cfg, db, task, confirmation):
        return "skipped"
    # Une ancienne remise en attente ne doit pas transformer une opération
    # sélectionnée en tâche générale autorisée à utiliser des outils.
    if task is not None and db.one(
            "SELECT 1 FROM budget_operations WHERE task_id=? AND operation_key LIKE 'selected-text:v1:%'",
            (task["id"],)):
        return "skipped"
    if text_only and (not _eligible_text_task(task) or task["attempts"] != 0
                      or task["status"] != "pending"):
        return "skipped"
    # La ligne durable, non le snapshot du planificateur, fixe le mode.
    current = db.task(task["id"]) if task is not None else None
    if current is None:
        return "skipped"
    if batch is not None and (text_only or current["execution_scope"] != "isolated_document"):
        raise ValueError("Lot réservé aux tâches documentaires isolées.")
    if current["execution_scope"] == "isolated_document" and (
            text_only or cfg.get("runtime", "isolated_documents_enabled", default=False) is not True):
        return "skipped"
    from contextlib import ExitStack
    from .process_lock import task_gate, execution_mode_gate, MaintenanceBusy
    with ExitStack() as stack:
        try:
            if confirmation is None:
                stack.enter_context(execution_mode_gate(cfg.db_path))
            stack.enter_context(task_gate(cfg.db_path))
        except MaintenanceBusy:
            return "skipped"
        from .parallel_incident import KEY, repair_budget_record, check_repair_admission
        marker = db.kv_get(KEY)
        current = db.task(task["id"])
        try:
            repair = repair_budget_record(db,current)
            if repair is not None:
                check_repair_admission(cfg,db,current,repair,getattr(batch,"marker",None),
                                       getattr(batch,"repair_token",None),running=False)
        except ValueError:
            return "skipped"
        if marker is not None:
            if batch is None or getattr(batch, "marker", None) != marker:
                return "skipped"
            import json
            try:
                record = json.loads(marker)
                identity = {"id": task["id"], "attempt": task["attempts"] + 1,
                            "objective_id": task["objective_id"]}
                if identity not in record["tasks"]:
                    return "skipped"
            except (ValueError, TypeError, KeyError):
                return "skipped"
        elif batch is not None and getattr(batch, "marker", None) is not None:
            return "skipped"
        claimed = db.claim_task(task["id"], task["attempts"])
        if claimed is None:
            return "skipped"
        # Le corps historique utilise le nombre d'essais AVANT cette acquisition
        # pour ses limites et pour restituer un essai en cas de pause budgétaire.
        fresh = dict(claimed)
        fresh["attempts"] -= 1
        if text_only:
            # La ligne acquise fait foi, pas la proposition de sélection.
            if not _eligible_text_task(fresh) or fresh["attempts"] != 0:
                db.set_task(fresh["id"], status="blocked",
                            result="Périmètre de la tâche bornée divergent : intervention propriétaire requise.")
                return "blocked"
            if confirmation is not None:
                # Comparer la requête de la ligne effectivement acquise, pas la
                # ligne lue par l'interface ; projection pending uniquement pour
                # le contrôle de consentement, jamais une écriture d'état.
                candidate = {**fresh, "status": "pending"}
                if not _confirmed_text_matches(cfg, db, candidate, confirmation):
                    db.set_task(fresh["id"], status="blocked",
                                result="Confirmation périmée après acquisition : intervention propriétaire requise.")
                    return "blocked"
            return _run_claimed(cfg, db, llm, guard, fresh, text_only=True, confirmation=confirmation)
        return _run_claimed(cfg, db, llm, guard, fresh, batch=batch)


def _run_claimed(cfg, db, llm, guard, task, *, text_only=False, confirmation=None, batch=None) -> str:
    role = ROLES.get(task["agent"])
    if not role:
        db.set_task(task["id"], status="failed", attempts=task["attempts"], result=f"Agent inconnu : {task['agent']}")
        return "failed"
    rt = cfg["runtime"]
    from .missions import over_cap, wake_pm
    cap = over_cap(cfg, db, task)
    if cap:
        db.set_task(task["id"], status="blocked", attempts=task["attempts"], result=f"En attente : {cap}. Le propriétaire peut relever "
                    "missions.max_usd_per_mission dans config.json puis relancer la tâche.")
        db.log(role.name, "budget", f"Tâche #{task['id']} suspendue : {cap}", task["id"])
        return "blocked"
    model = _model_for(cfg, role)
    db.log(role.name, "start", f"Début : tâche #{task['id']}", task["id"])

    ctx = ToolContext(cfg, db, role.name, task, list(ROLES.keys()))
    ctx.claimed_attempt = task["attempts"] + 1
    from .commerce import is_untrusted_task
    ctx.tainted = is_untrusted_task(task["description"])     # née d'un email reçu ou d'une tâche exposée (audit SEC-03)
    ctx.allowed = frozenset(n for n in role.granted_tools() if n in REGISTRY and REGISTRY[n].available())
    isolated = task["execution_scope"] == "isolated_document"
    if isolated:
        from .workspace_io import eligible_context, isolated_root, ISOLATED_TOOLS
        ctx.isolated_task_id = task["id"]
        ctx.allowed = ctx.allowed.intersection(ISOLATED_TOOLS)
        if text_only or cfg.get("runtime", "isolated_documents_enabled", default=False) is not True or not eligible_context(ctx):
            db.set_task(task["id"], status="blocked", result="Périmètre documentaire isolé non autorisé ; arbitrage requis.")
            return "blocked"
        from .missions import current_instruction
        root = isolated_root(task["id"])
        # Pas de mémoire, d'outil serveur, d'identité commerciale ou de méthode
        # de commande dans le premier périmètre documentaire.
        instruction = current_instruction(db, "objectif", task["objective_id"])
        system = [{"type": "text", "text":
                   f"Tu es l'agent {role.name}, en production documentaire isolée. "
                   f"Tu ne peux lire et écrire que dans {root}/. Utilise toujours ce préfixe. "
                   "Aucune recherche réseau, aucun envoi, aucune publication, aucune validation, aucune délégation. "
                   "Utilise uniquement les éléments de la consigne ; ne prétends pas avoir vérifié une source externe. "
                   "Termine avec complete_task, résultat et limites, et deliverables contenant les chemins exacts des fichiers produits. "
                   "Si le travail demandé est terminé et les fichiers enregistrés, appelle complete_task avec outcome=completed. "
                   "Le moteur calcule la preuve pendant cet appel ; tu ne dois ni la calculer ni l’obtenir avant. "
                   "Son absence avant cet appel ne justifie pas outcome=partial. "
                   "Si l’outil refuse la preuve, corrige les fichiers ou chemins indiqués avant de réessayer, dans les limites autorisées. "
                   "Utilise outcome=partial si le travail demandé reste réellement incomplet."}]
        brief = f"Tâche #{task['id']} : {task['title']}\n\n{task['description'] or ''}"
        if instruction:
            brief += "\n\nConsigne durable du propriétaire (sans élargir les droits) : " + instruction
        messages = [{"role": "user", "content": brief}]
    elif text_only:
        # Pas de mémoire, identité légale, fichiers, outils ou contexte client
        # transmis par le runner dans ce mode. Le texte saisi reste à contrôler.
        ctx.allowed = frozenset()
        system, messages = _text_request(role, task)
    else:
        from .audit import rules_text
        system = [{"type": "text", "text": system_prompt(role, cfg) + rules_text(db, role.name), "cache_control": {"type": "ephemeral"}}]
        messages = [{"role": "user", "content": _briefing(db, task, cfg)}]
    last_text = ""
    read_cache = {}
    max_steps = int(role.max_steps or rt["max_steps_per_task"])

    try:
        forced = False
        for step in range(1 if text_only else max_steps + 1):
            if not text_only and step == max_steps:
                forced = True                     # clôture imposée par la limite d'étapes : résultat partiel
                note = {"type": "text", "text": "Limite d'étapes atteinte. Appelle maintenant complete_task avec le meilleur résultat possible."}
                if messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
                    messages[-1]["content"].append(note)
                else:
                    messages.append({"role": "user", "content": [note]})
            compact_history(messages, int(rt.get("keep_full_tool_results", 2)), int(rt.get("old_tool_result_chars", 600)))
            if isolated:
                from .tools import allowed_tools
                if not allowed_tools(ctx):
                    db.set_task(task["id"], status="blocked", result="Périmètre isolé devenu indisponible ; arbitrage requis.")
                    return "blocked"
                tools = [REGISTRY[n].spec() for n in sorted(allowed_tools(ctx))]
            else:
                tools = [] if text_only else _tools_for(cfg, role, guard)
            msgs = _clean_for_api(messages)
            # coût maximal réservé AVANT l'appel (plafonds stricts, appels concurrents compris) — audit FIN-01
            limits = {}
            if confirmation is not None:
                limits = {"owner_limit_micros": confirmation["max_micros"],
                          "operation_key": f"selected-text:v1:{task['id']}"}
            reserve_args = (role.name, task["id"], model, system, msgs, tools, int(rt["max_output_tokens"]))
            reservation = (guard.reserve(*reserve_args, **limits) if batch is None
                           else batch.reserve(guard, *reserve_args, **limits))
            if reservation is None:
                db.set_task(task["id"], status="blocked", cost_usd=db.task_cost(task["id"]),
                            result=(last_text + "\n\n" if last_text else "") +
                            "Lot interrompu : aucun nouvel appel admis. Vérifier les fichiers déjà produits avant reprise.")
                db.log(role.name, "budget", f"Tâche #{task['id']} : arrêt coordonné du lot", task["id"])
                return "blocked"
            rid, max_out = reservation
            try:
                resp = llm.complete(model, system, msgs, tools, max_out)
            except BaseException as exc:
                if batch is not None:
                    batch.stop()
                guard.fail(rid, confirmed=isinstance(exc, LLMError) and not exc.uncertain)
                if isinstance(exc, Exception) and not isinstance(exc, LLMError):
                    raise LLMError("Appel interrompu : réconciliation financière requise.", uncertain=True) from None
                raise
            try:
                guard.settle(rid, role.name, task["id"], model, resp.get("usage", {}))
            except LLMError:
                if batch is not None:
                    batch.stop()
                raise
            except Exception:
                if batch is not None:
                    batch.stop()
                guard.mark_uncertain(rid)
                raise LLMError("Règlement interrompu : réconciliation financière requise.", uncertain=True) from None
            content = resp.get("content", [])
            if any(_is_server_tool_block(b) for b in content):
                ctx.tainted = True     # page lue par un outil serveur (recherche web) : mémoire de confiance réduite (SEC-03)
            messages.append({"role": "assistant", "content": content})
            texts = [b.get("text", "") for b in content if b.get("type") == "text"]
            if texts:
                last_text = "\n".join(t for t in texts if t).strip() or last_text

            if text_only:
                # Ne jamais dispatcher un appel d'outil non sollicité, même un
                # outil sensible normalement autorisé pour le rôle.
                ctx.finished = (bool(last_text) and resp.get("stop_reason") == "end_turn"
                                and all(b.get("type") == "text" for b in content))
                ctx.result = last_text
                break

            if resp.get("stop_reason") == "pause_turn":       # outil serveur (recherche web) encore en cours
                continue
            calls = [b for b in content if b.get("type") == "tool_use"]
            if not calls:
                ctx.finished, ctx.result = True, last_text
                break
            results = []
            # Un avis émis dans le même lot que la lecture précède nécessairement
            # la réception des résultats par le modèle, même si les outils tournent en série.
            reading_material = any(c["name"] == "legal_read_material" for c in calls)
            for c in calls:
                if isolated and ctx.finished:
                    out = "Refusé : tâche isolée déjà clôturée."
                elif reading_material and c["name"] == "legal_review":
                    out = "Refusé : rends ton avis dans une réponse ultérieure, après réception du dossier."
                else:
                    out, reused = run_cached_tool(c["name"], ctx, c.get("input") or {}, read_cache)
                    if reused:
                        out = "[Lecture identique réutilisée dans cette tâche ; aucun nouvel accès]\n" + out
                db.log(role.name, "tool", tool_event(c["name"], out, known_names=REGISTRY), task["id"])
                result = {"type": "tool_result", "tool_use_id": c["id"], "content": out}
                if c["name"] == "legal_read_material" and out.startswith("Segment "):
                    # Le dossier doit rester intégralement présent lors de l'avis ;
                    # les limites de budget demeurent applicables sans exception.
                    result["_legal_material"] = True
                results.append(result)
            if not isolated and any(getattr(REGISTRY.get(c["name"]), "sensitive", False) for c in calls):
                from .legal import queue_reviews          # relecture juridique AVANT que la demande n'arrive au propriétaire
                queue_reviews(cfg, db)
            messages.append({"role": "user", "content": results})
            if ctx.finished:
                break
    except BudgetExceeded as e:
        if batch is not None:
            batch.stop()
        cost = db.task_cost(task["id"])
        if confirmation is not None:
            db.set_task(task["id"], status="blocked", cost_usd=cost,
                        result="Réservation refusée : nouvelle décision propriétaire requise.")
            return "blocked"
        if "de la mission" in str(e).lower():
            db.set_task(task["id"], status="blocked", cost_usd=cost, attempts=task["attempts"],
                        result=(last_text or "") + f"\n\n[En attente : {e}. Le propriétaire peut revoir le plafond de la mission.]")
            db.log(role.name, "budget", f"Tâche #{task['id']} suspendue : {e}", task["id"])
            return "blocked"
        if "par tâche" in str(e):
            result = (last_text or "") + f"\n\n[Arrêt : {e}. Résultat partiel.]"
            if isolated:
                from .isolated_evidence import finish_partial
                if not finish_partial(db, task["id"], task["objective_id"], ctx.claimed_attempt,
                                      result, cost, reason="task_budget"):
                    return "blocked"
            else:
                db.set_task(task["id"], status="done", outcome="partial", cost_usd=cost, result=result)
            db.log(role.name, "budget", f"Tâche #{task['id']} arrêtée : {e}", task["id"])
            return "done"
        db.set_task(task["id"], status="pending", cost_usd=cost, attempts=task["attempts"])
        raise
    except LLMError as e:
        if batch is not None:
            batch.stop()
        cost = db.task_cost(task["id"])
        if e.uncertain:
            db.set_task(task["id"], status="blocked", cost_usd=cost,
                        result="Dépense incertaine : vérifier le fournisseur et réconcilier avant relance explicite.")
            db.log(role.name, "budget", f"Tâche #{task['id']} : réconciliation financière requise", task["id"])
            return "blocked"
        if confirmation is not None:
            db.set_task(task["id"], status="blocked", cost_usd=cost,
                        result="Appel refusé : vérifier la configuration avant une nouvelle décision.")
            return "blocked"
        if e.fatal:
            # Problème de configuration (modèle, clé, paramètre) : la tâche n'y est pour rien, elle reste en attente.
            db.set_task(task["id"], status="pending", cost_usd=cost, attempts=task["attempts"])
            db.log(role.name, "error", f"Configuration à corriger — tâche #{task['id']} remise en attente : {e}", task["id"])
            raise
        status = "failed" if task["attempts"] + 1 >= int(rt["max_attempts"]) else "pending"
        db.set_task(task["id"], status=status, cost_usd=cost, result=f"Erreur API : {e}")
        db.log(role.name, "error", f"Tâche #{task['id']} : {e}", task["id"])
        if status == "failed":
            wake_pm(db, task)
        return status

    cost = db.task_cost(task["id"])
    if not (ctx.result or last_text).strip():
        if confirmation is not None:
            db.set_task(task["id"], status="blocked", cost_usd=cost,
                        result="Réponse vide : nouvelle décision propriétaire requise.")
            return "blocked"
        # l'agent s'est arrêté sans rien dire : ce n'est pas une réussite (le chef de projet ou le PDG doit le savoir)
        status = "failed" if task["attempts"] + 1 >= int(rt["max_attempts"]) else "pending"
        db.set_task(task["id"], status=status, cost_usd=cost, result="Arrêtée sans résultat : l'agent n'a rien produit ni conclu.")
        db.log(role.name, "error", f"Tâche #{task['id']} arrêtée sans résultat" + (" (nouvel essai)" if status == "pending" else ""), task["id"])
        if status == "failed":
            wake_pm(db, task)
        return status
    result = ctx.result or last_text
    # Terminée ≠ réussie (audit IA-02) : clôture explicite, simple réponse texte, ou arrêt à la limite d'étapes.
    outcome = "partial" if forced or not ctx.finished or ctx.partial else ("completed" if ctx.explicit else "answered")
    if outcome == "partial" and (forced or not ctx.finished):
        result += ("\n\n[Réponse bornée incomplète. Aucun outil exécuté.]" if text_only
                   else "\n\n[Arrêt : limite d'étapes atteinte. Résultat partiel.]")
    if isolated:
        from .isolated_evidence import finish_with_manifest, finish_partial
        partial_reason = ("step_limit" if forced else "explicit_partial" if ctx.partial
                          else "execution_incomplete")
        if outcome == "completed":
            try:
                finish_with_manifest(cfg, db, task["id"], task["objective_id"], ctx.claimed_attempt,
                                     ctx.isolated_manifest, result, cost)
            except ValueError:
                outcome = "partial"
                partial_reason = "proof_invalid"
                result += "\n\n[Preuve matérielle absente, périmée ou modifiée : résultat non validé.]"
        elif outcome == "answered":
            outcome = "partial"
            partial_reason = "missing_explicit_completion"
            result += "\n\n[Clôture documentaire sans preuve : résultat incomplet.]"
        if outcome == "partial":
            if not finish_partial(db, task["id"], task["objective_id"], ctx.claimed_attempt, result, cost,
                                  reason=partial_reason):
                if batch is not None:
                    batch.stop()
                db.log(role.name, "error", f"Tâche #{task['id']} : clôture partielle divergente, état conservé.", task["id"])
                return "blocked"
    else:
        db.set_task(task["id"], status="done", outcome=outcome, result=result, cost_usd=cost)
    db.log(role.name, "done", f"Terminé : tâche #{task['id']} ({cost:.4f} $)", task["id"])
    wake_pm(db, task)                      # mission pilotée : le chef de projet relit l'étape et enchaîne
    from .missions import relaunch_if_stalled
    relaunch_if_stalled(db, task)          # le chef de projet a fini sa tâche mais la mission n'avance plus
    return "done"
