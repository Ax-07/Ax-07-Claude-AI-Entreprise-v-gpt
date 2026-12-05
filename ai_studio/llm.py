"""Clients LLM (Anthropic et OpenAI, sans dépendance externe) + calcul des coûts + plafonds budgétaires.

Le moteur parle en interne le format « Messages » d'Anthropic (blocs text / tool_use / tool_result).
Le client OpenAI traduit ce format vers l'API Chat Completions et retraduit la réponse : le reste du
moteur (runner, outils, tests) n'a donc pas à savoir quel fournisseur est utilisé.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import os
import time
import urllib.error
import urllib.request

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"


class LLMError(Exception):
    def __init__(self, message: str, status: int | None = None, *, uncertain: bool = False):
        super().__init__(message)
        self.status = status
        self.uncertain = uncertain

    @property
    def fatal(self) -> bool:
        """Erreur de configuration (requête refusée, clé, modèle) : réessayer ne sert à rien."""
        return self.status in (400, 401, 403, 404)


class BudgetExceeded(Exception):
    """Levée quand un plafond (jour, mois, tâche, recherches) est atteint : le travail s'arrête proprement."""


def _http_post_json(url: str, body: dict, headers: dict, timeout: int) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"content-type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


OVERLOAD_RETRY_SECONDS = (3, 10)   # 529 « overloaded » : requête refusée avant traitement, relancée deux fois
_sleep = time.sleep                # remplacé dans les tests


def _post_with_retries(url: str, body: dict, headers: dict, timeout: int, transport=None) -> dict:
    """Jamais de rejeu automatique après issue ambiguë. Seule exception : la surcharge explicite (HTTP 529),
    refus du fournisseur avant tout traitement, relancée au plus deux fois puis classée comme refus certain."""
    for delay in (*OVERLOAD_RETRY_SECONDS, None):
        try:
            return _post_once(url, body, headers, timeout, transport)
        except LLMError as e:
            if e.status != 529 or delay is None:
                raise
            _sleep(delay)
    raise AssertionError("inaccessible")


def _post_once(url: str, body: dict, headers: dict, timeout: int, transport=None) -> dict:
    send = transport or _http_post_json
    try:
        return send(url, body, headers, timeout)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:800]
        msg = detail.lower()
        reason = ("reasoning_effort unsupported" if e.code == 400 and "reasoning_effort" in msg
                  and any(x in msg for x in ("unsupported", "not supported", "unrecognized"))
                  and "function tools" not in msg else "requête refusée")
        # Seuls les refus explicites ci-dessous sont traités comme non facturés.
        uncertain = e.code not in (400, 401, 403, 404, 422, 429, 529)
        if e.code == 529:
            reason = "fournisseur surchargé (requête non traitée)"
        if uncertain:
            reason = "issue financière incertaine ; réconciliation requise"
        raise LLMError(f"API {e.code} : {reason}", status=e.code, uncertain=uncertain) from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise LLMError("Réseau ou réponse illisible : issue financière incertaine ; réconciliation requise",
                       uncertain=True) from None


# ====================================================================== Anthropic
class AnthropicClient:
    provider = "anthropic"

    def __init__(self, api_key: str | None = None, timeout: int = 120, transport=None):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.timeout, self.transport = timeout, transport
        if not self.api_key:
            raise LLMError("ANTHROPIC_API_KEY manquante : ajoute-la dans le fichier .env")

    def complete(self, model: str, system: list | str, messages: list, tools: list | None = None,
                 max_tokens: int = 2000) -> dict:
        body = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages}
        if tools:
            body["tools"] = tools
        headers = {"x-api-key": self.api_key, "anthropic-version": ANTHROPIC_VERSION}
        return _post_with_retries(ANTHROPIC_URL, body, headers, self.timeout, self.transport)


# ====================================================================== OpenAI
def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if b.get("type") == "text")


def to_openai_messages(system, messages: list) -> list:
    """Format Anthropic → messages Chat Completions."""
    out = []
    sys_text = _text_of(system) if not isinstance(system, str) else system
    if sys_text:
        out.append({"role": "system", "content": sys_text})
    for m in messages:
        content = m["content"]
        if m["role"] == "user":
            if isinstance(content, str):
                out.append({"role": "user", "content": content}); continue
            texts = []
            for b in content:
                if b.get("type") == "tool_result":
                    c = b.get("content", "")
                    out.append({"role": "tool", "tool_call_id": b["tool_use_id"],
                                "content": c if isinstance(c, str) else _text_of(c)})
                elif b.get("type") == "text":
                    texts.append(b.get("text", ""))
            if texts:
                out.append({"role": "user", "content": "\n".join(texts)})
        else:  # assistant
            if isinstance(content, str):
                out.append({"role": "assistant", "content": content}); continue
            text = _text_of(content)
            calls = [{"id": b["id"], "type": "function",
                      "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)}}
                     for b in content if b.get("type") == "tool_use"]
            msg = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
    return out


def to_openai_tools(tools: list | None) -> list:
    """Outils locaux uniquement : les outils serveur d'Anthropic (web_search…) n'existent pas chez OpenAI."""
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                              "parameters": t["input_schema"]}}
            for t in tools or [] if "input_schema" in t]


def from_openai_response(resp: dict) -> dict:
    """Réponse Chat Completions → format Anthropic attendu par le runner."""
    choice = (resp.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content = []
    if msg.get("content"):
        content.append({"type": "text", "text": msg["content"]})
    for c in msg.get("tool_calls") or []:
        fn = c.get("function", {})
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {"_arguments_invalides": fn.get("arguments", "")}
        content.append({"type": "tool_use", "id": c["id"], "name": fn.get("name", ""), "input": args})
    finish = choice.get("finish_reason")
    stop = {"tool_calls": "tool_use", "stop": "end_turn", "length": "max_tokens"}.get(finish, "end_turn")
    if any(b["type"] == "tool_use" for b in content):
        stop = "tool_use"
    u = resp.get("usage") or {}
    usage = {}
    if {"prompt_tokens", "completion_tokens"} <= u.keys():
        cached = int((u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0)
        usage = {"input_tokens": max(0, int(u["prompt_tokens"]) - cached),
                 "cache_read_input_tokens": cached,
                 "output_tokens": int(u["completion_tokens"])}
    return {"content": content, "stop_reason": stop, "usage": usage}


class OpenAIClient:
    provider = "openai"

    def __init__(self, api_key: str | None = None, timeout: int = 120, transport=None, base_url: str | None = None,
                 reasoning_effort: str | None = "none"):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        # Les modèles à raisonnement refusent les outils dans Chat Completions si le raisonnement est actif :
        # on envoie "none" par défaut ; si le modèle ne connaît pas ce paramètre, on le retire automatiquement.
        self.reasoning_effort = reasoning_effort or None
        self.url = (base_url or os.environ.get("OPENAI_BASE_URL") or "").rstrip("/")
        self.url = f"{self.url}/chat/completions" if self.url else OPENAI_URL
        self.timeout, self.transport = timeout, transport
        if not self.api_key:
            raise LLMError("OPENAI_API_KEY manquante : ajoute-la dans le fichier .env")

    def complete(self, model: str, system: list | str, messages: list, tools: list | None = None,
                 max_tokens: int = 2000) -> dict:
        body = {"model": model, "messages": to_openai_messages(system, messages),
                "max_completion_tokens": max_tokens}
        oa_tools = to_openai_tools(tools)
        if oa_tools:
            body["tools"] = oa_tools
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        headers = {"authorization": f"Bearer {self.api_key}"}
        try:
            resp = _post_with_retries(self.url, body, headers, self.timeout, self.transport)
        except LLMError as e:
            msg = str(e).lower()
            if e.status == 400 and "reasoning_effort" in msg and ("unsupported" in msg or "not supported" in msg or "unrecognized" in msg) \
                    and "function tools" not in msg and "reasoning_effort" in body:
                self.reasoning_effort = None          # modèle sans raisonnement : on retire le paramètre
                body.pop("reasoning_effort")
                resp = _post_with_retries(self.url, body, headers, self.timeout, self.transport)
            else:
                raise
        return from_openai_response(resp)


# ====================================================================== choix du fournisseur
def resolve_provider(cfg) -> str:
    """'anthropic' | 'openai'. En mode 'auto', choisit selon la clé présente dans l'environnement (.env)."""
    from .provider_registry import resolve_llm_provider
    return resolve_llm_provider(cfg)


def models_for(cfg) -> dict:
    """{'default': …, 'strong': …} pour le fournisseur actif.

    Compatible avec l'ancien format de config.json (models = {"default", "strong"} = modèles Anthropic).
    """
    models = cfg["models"]
    provider = resolve_provider(cfg)
    if provider == "anthropic" and "default" in models:      # ancien format, prioritaire s'il est présent
        return {"default": models["default"], "strong": models.get("strong", models["default"])}
    if provider in models and isinstance(models[provider], dict):
        return models[provider]
    from .config import DEFAULTS
    return DEFAULTS["models"][provider]


def make_llm(cfg):
    from .provider_registry import create_llm
    return create_llm(cfg)


# ====================================================================== coûts et budget
def compute_cost(prices: dict, model: str, usage: dict) -> tuple[float, int, int, int]:
    """Retourne (usd, tokens_entrée, tokens_sortie, recherches_web) pour une réponse (format Anthropic)."""
    p = prices.get(model) or prices.get("claude-sonnet-5-5") or {"input": 3.0, "output": 15.0}
    inp = int(usage.get("input_tokens", 0))
    cache_w = int(usage.get("cache_creation_input_tokens", 0) or 0)
    cache_r = int(usage.get("cache_read_input_tokens", 0) or 0)
    out = int(usage.get("output_tokens", 0))
    total_in = inp + cache_w + cache_r
    pin, pout = p["input"], p["output"]
    if "long_threshold" in p and total_in > p["long_threshold"]:
        pin, pout = p.get("long_input", pin), p.get("long_output", pout)
    pcache = p.get("cached_input", pin * 0.1)
    usd = (inp * pin + cache_w * pin * 1.25 + cache_r * pcache + out * pout) / 1_000_000
    searches = int((usage.get("server_tool_use") or {}).get("web_search_requests", 0) or 0)
    usd += searches * float(prices.get("web_search_per_call", 0.01))
    return round(usd, 6), total_in, out, searches


CHARS_PER_TOKEN = 3.0          # estimation prudente (le français compte plutôt 3,5 à 4 caractères par token)
MIN_OUTPUT_TOKENS = 1024       # en dessous, la réponse serait inutilisable : l'appel est refusé
RESERVATION_TTL_MIN = 15       # seuil d'incertitude pour anciens appels sans clé de discussion (jamais une expiration)


def estimate_input_tokens(system, messages, tools) -> int:
    import json
    raw = json.dumps([system, messages, tools or []], ensure_ascii=False, default=str)
    return int(len(raw) / CHARS_PER_TOKEN) + 200


def _micros(value, rounding=ROUND_CEILING):
    """Montants entiers en millionièmes de dollar ; aucun arrondi favorable au dépassement."""
    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError("Montant budgétaire invalide.")
    return int((number * 1_000_000).to_integral_value(rounding=rounding))


def _booked_micros(value):
    # Neutralise uniquement le bruit de SUM sur les REAL SQLite (précision historique).
    return _micros(round(float(value), 12))


class BudgetGuard:
    """Réservation transactionnelle du coût ESTIMÉ avant appel, tous plafonds compris.

    Les appels R05 restent réservés jusqu'à règlement, refus confirmé ou réconciliation explicite.
    Le registre ne constitue pas une facture fournisseur.
    """

    def __init__(self, cfg, db, *, batch_marker=None, repair_token=None):
        self.cfg, self.db = cfg, db
        self._handles = {}
        # Interne au worker documentaire, jamais une autorisation fournie par HTTP.
        self._batch_marker = batch_marker
        self._repair_token = repair_token

    def _check_incident(self, agent, task_id, *, allow_batch=False):
        """Sous BEGIN IMMEDIATE : seules les tentatives du lot peuvent réserver un LLM."""
        from .parallel_incident import KEY, repair_budget_record, check_repair_admission
        task = self.db.task(task_id) if task_id is not None else None
        try:
            repair = repair_budget_record(self.db, task)
        except ValueError as exc:
            raise BudgetExceeded(str(exc)) from exc
        if repair is not None:
            if not allow_batch or task["agent"] != agent:
                raise BudgetExceeded("Correction non admise à l'exécution.")
            try:
                check_repair_admission(self.cfg,self.db,task,repair,self._batch_marker,
                                       self._repair_token,running=True)
            except ValueError as exc:
                raise BudgetExceeded(str(exc)) from exc
        marker = self.db.kv_get(KEY)
        if marker is None and self._batch_marker is None:
            return
        if marker is not None and allow_batch and marker == self._batch_marker:
            row = self.db.task(task_id) if task_id is not None else None
            if (row is not None and row["agent"] == agent and row["status"] == "running"
                    and row["execution_scope"] == "isolated_document" and row["order_ref"] is None):
                try:
                    record = json.loads(marker)
                    version = record["version"]
                    tasks = record["tasks"]
                    identity = {"id": row["id"], "attempt": row["attempts"],
                                "objective_id": row["objective_id"]}
                    if (type(version) is int and version in (1, 2)
                            and type(tasks) is list and len(tasks) == (2 if version == 1 else 1)
                            and identity in tasks):
                        return
                except (ValueError, KeyError, TypeError):
                    pass
        raise BudgetExceeded("Incident documentaire non résolu ou admission de lot périmée.")

    def _held(self, where: str = "", params: tuple = ()) -> float:
        return float(self.db.one(f"SELECT COALESCE(SUM(usd),0) FROM budget_reservations WHERE 1=1 {where}",
                                 params)[0])

    def _held_searches(self):
        # Une ancienne réserve sans nombre connu bloque les nouvelles recherches,
        # sans empêcher un appel sans recherche qui respecte les plafonds monétaires.
        limit = max(0, int(self.cfg["budget"]["web_searches_per_day"]))
        return int(self.db.one(
            "SELECT COALESCE(SUM(COALESCE(q.units,?)),0) FROM budget_reservations r "
            "LEFT JOIN budget_search_reservations q ON q.reservation_id=r.id", (limit,))[0])

    def _check_searches(self, searches):
        if type(searches) is not int or searches < 0:
            raise ValueError("Nombre de recherches invalide.")
        if searches and searches > self.searches_left():
            raise BudgetExceeded("Quota de recherches web atteint (réservations incluses).")

    def _task_cap(self, task_id) -> float:
        cap = self.cfg["budget"]["per_task_usd"]
        row = self.db.one("SELECT agent FROM tasks WHERE id=?", (task_id,))
        if row:
            from .agents import ROLES
            role = ROLES.get(row[0])
            cap = (role.task_budget_usd if role and role.task_budget_usd else cap)
        return cap

    def _limits(self, task_id):
        """(solde en micro-USD, motif) ; même calcul pour tous les types d'appels."""
        b = self.cfg["budget"]
        held = _booked_micros(self._held())
        limits = [
            (_micros(b["monthly_usd"], ROUND_FLOOR) - _booked_micros(self.db.spent("month")) - held,
             f"Budget mensuel atteint ({b['monthly_usd']} $)"),
            (_micros(b["daily_usd"], ROUND_FLOOR) - _booked_micros(self.db.spent("day")) - held,
             f"Budget du jour atteint ({b['daily_usd']} $)"),
        ]
        if task_id is not None:
            task = self.db.task(task_id)
            if task is None:
                raise BudgetExceeded("Tâche inconnue : réservation refusée")
            cap = self._task_cap(task_id)
            limits.append((_micros(cap, ROUND_FLOOR) - _booked_micros(self.db.task_cost(task_id))
                           - _booked_micros(self._held("AND task_id=?", (task_id,))),
                           f"Plafond par tâche atteint ({cap} $)"))
            from .parallel_incident import repair_budget_record
            try:
                repair = repair_budget_record(self.db, task)
            except ValueError as exc:
                raise BudgetExceeded(str(exc)) from exc
            if repair is not None:
                authorized = repair.get("authorized_limit_micros",0)
                if self.cfg.get("runtime","isolated_repair_enabled",default=False) is not True:
                    authorized = 0
                original = self.db.task(repair["original_task_id"])
                original_spent = max(_booked_micros(original["cost_usd"]),
                                     _booked_micros(self.db.task_cost(original["id"])))
                original_left = (_micros(self._task_cap(original["id"]), ROUND_FLOOR)
                                 - original_spent - _booked_micros(self._held("AND task_id=?", (original["id"],))))
                corrective_spent = max(_booked_micros(task["cost_usd"]),
                                       _booked_micros(self.db.task_cost(task_id)))
                limits.append((min(authorized, original_left) - corrective_spent
                               - _booked_micros(self._held("AND task_id=?", (task_id,))),
                               "Plafond correctif estimé atteint"))
            from .missions import mission_of, mission_cost
            mission = mission_of(task)
            mission_cap = self.cfg.get("missions", "max_usd_per_mission", default=3.0)
            if mission and mission_cap:
                kind, mid = mission
                col = "order_ref" if kind == "commande" else "objective_id"
                where = f"AND task_id IN (SELECT id FROM tasks WHERE {col}=?)"
                limits.append((_micros(mission_cap, ROUND_FLOOR)
                               - _booked_micros(mission_cost(self.db, kind, mid))
                               - _booked_micros(self._held(where, (mid,))),
                               f"Plafond de la mission atteint ({mission_cap} $)"))
        return limits

    def check(self, task_id: int | None = None) -> None:
        for left, reason in self._limits(task_id):
            if left <= 0:
                raise BudgetExceeded(reason)

    @contextmanager
    def _reservation(self):
        from .process_lock import finance_gate, MaintenanceBusy
        try:
            handle = finance_gate(self.cfg.db_path)
        except MaintenanceBusy as exc:
            raise BudgetExceeded("Réconciliation financière en cours") from exc
        try:
            conn = self._begin_reservation()
            try:
                yield conn, handle
            except BaseException:
                conn.rollback()
                raise
        except BaseException:
            handle.close()
            raise

    def _close_handle(self, rid):
        handle = self._handles.pop(rid, None)
        if handle is not None:
            handle.close()

    def _begin_reservation(self):
        conn = self.db.conn
        if conn.in_transaction:
            raise RuntimeError("Réservation dans une transaction ouverte refusée.")
        conn.execute("BEGIN IMMEDIATE")
        try:
            from .module_witness import check
            check(self.db.path, conn)
            self.db.adopt_budget_reservations()
        except BaseException:
            conn.rollback()
            raise
        return conn

    def _insert_reservation(self, conn, handle, agent, task_id, model, micros, operation_key=None, searches=0,
                            expected_attempts=None, authorization_id=None, authorization_payload=None):
        from .db import iso, now
        from datetime import timedelta
        cutoff = iso(now() - timedelta(minutes=RESERVATION_TTL_MIN))
        # Namespace P2 : clé non réutilisable même après règlement/libération.
        # Contrôle dans la transaction R05, pas dans un registre financier parallèle.
        if isinstance(operation_key, str) and operation_key.startswith("module:p2:"):
            if type(expected_attempts) is not int or task_id is None:
                raise ValueError("Acquisition de tâche P2 requise.")
            task = self.db.task(task_id)
            if (task is None or task["agent"] != agent or task["status"] != "running"
                    or task["attempts"] != expected_attempts):
                raise ValueError("Acquisition de tâche P2 périmée.")
            if conn.execute("SELECT 1 FROM budget_operations WHERE operation_key=?", (operation_key,)).fetchone():
                raise BudgetExceeded("Clé d'opération P2 déjà consommée : relire le reçu.")
        elif expected_attempts is not None:
            raise ValueError("Clé d'opération P2 requise.")
        # Le mode sélectionné propriétaire est à usage unique après toute
        # réservation, même réglée ou libérée. Vérifier dans BEGIN IMMEDIATE.
        if isinstance(operation_key, str) and operation_key.startswith("selected-text:"):
            task = self.db.task(task_id) if task_id is not None else None
            if (task is None or operation_key != f"selected-text:v1:{task_id}"
                    or task["agent"] != agent or task["status"] != "running"
                    or task["attempts"] != 1 or searches != 0):
                raise BudgetExceeded("Acquisition de tâche sélectionnée périmée.")
            if conn.execute("SELECT 1 FROM budget_operations WHERE task_id=? OR operation_key=?",
                            (task_id, operation_key)).fetchone():
                raise BudgetExceeded("Tâche sélectionnée déjà réservée : nouvelle tâche requise.")
        # Une dépense incertaine (ou ancienne réservation active) ne doit pas être rejouée
        # implicitement pour la même tâche ou le même canal de discussion.
        scope = "task_id=?" if task_id is not None else "task_id IS NULL AND agent=? AND model=?"
        params = (task_id,) if task_id is not None else (agent, model)
        # Le moteur ne doit jamais rouvrir une tâche avec une opération active,
        # même juste après un crash. Les discussions distinctes restent concurrentes.
        if task_id is not None:
            predicate, extra = "state IN ('active','uncertain')", ()
        else:
            predicate, extra = "(state='uncertain' OR (state='active' AND updated_at<?))", (cutoff,)
        if conn.execute(f"SELECT 1 FROM budget_operations WHERE ({scope}) AND {predicate}", (*params, *extra)).fetchone():
            raise LLMError("Dépense antérieure à réconcilier avant nouvel appel.", uncertain=True)
        if operation_key and conn.execute("SELECT 1 FROM budget_operations WHERE operation_key=? "
                                          "AND state IN ('active','uncertain')", (operation_key,)).fetchone():
            raise BudgetExceeded("Opération identique déjà en cours ou à réconcilier.")
        authorized = isinstance(operation_key, str) and operation_key.startswith("module:p2:authorized:")
        if authorized:
            from .module_authorization import consume_in_transaction
            consume_in_transaction(self.cfg, self.db, authorization_id, authorization_payload, agent=agent,
                                   task_id=task_id, model=model, micros=micros, searches=searches,
                                   op_key=operation_key, attempts=expected_attempts)
        elif authorization_id is not None or authorization_payload is not None or model == "p2-simulation":
            raise ValueError("Clé d'autorisation financière P2 requise.")
        stamp, usd = iso(), micros / 1_000_000
        cur = conn.execute("INSERT INTO budget_reservations(agent, task_id, model, usd, created_at) VALUES (?,?,?,?,?)",
                           (agent, task_id, model, usd, stamp))
        rid = cur.lastrowid
        conn.execute("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,operation_key,updated_at) "
                     "VALUES (?,?,?,?,?,'active',?,?)", (rid, agent, task_id, model, usd, operation_key, stamp))
        conn.execute("INSERT INTO budget_search_reservations(reservation_id,units) VALUES (?,?)", (rid, searches))
        if authorized:
            cur = conn.execute("UPDATE approvals SET result=? WHERE id=? AND status='consumed'",
                               (f"R05:{rid}", authorization_id))
            if cur.rowcount != 1:
                raise ValueError("Reçu d'autorisation financière incohérent.")
        if isinstance(operation_key, str) and operation_key.startswith("module:p2:"):
            from .module_witness import seal
            seal(self.db.path, conn)
        conn.commit()
        self._handles[rid] = handle
        return rid

    def reserve(self, agent: str, task_id, model: str, system, messages, tools, max_tokens: int, *, operation_key=None, owner_limit_micros=None) -> tuple[int, int]:
        """Réduit la sortie au solde le plus contraignant, ou refuse avant appel."""
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("Limite de sortie invalide.")
        if owner_limit_micros is not None and (type(owner_limit_micros) is not int or owner_limit_micros <= 0):
            raise ValueError("Plafond propriétaire invalide.")
        prices = self.cfg["prices"]
        if not isinstance(prices.get(model), dict):
            # Sans tarif, le coût serait estimé au prix d'un autre modèle et les plafonds pourraient être dépassés.
            raise LLMError(f"Prix inconnu pour le modèle « {model} » : ajoute-le dans « prices » de config.json.",
                           status=400)
        in_tokens = estimate_input_tokens(system, messages, tools)
        search_tools = [t for t in (tools or []) if isinstance(t, dict) and t.get("type", "").startswith("web_search")]
        if any(type(t.get("max_uses")) is not int or t["max_uses"] <= 0 for t in search_tools):
            raise BudgetExceeded("Quota de recherches : maximum d'utilisation obligatoire.")
        searches = sum(t["max_uses"] for t in search_tools)

        def cost(tokens):
            usd, *_ = compute_cost(prices, model, {"input_tokens": in_tokens, "output_tokens": tokens,
                                                    "server_tool_use": {"web_search_requests": searches}})
            return _micros(usd)

        with self._reservation() as (conn, handle):
            self._check_incident(agent, task_id, allow_batch=True)
            self._check_searches(searches)
            left, reason = min(self._limits(task_id), key=lambda item: item[0])
            if owner_limit_micros is not None and owner_limit_micros < left:
                left, reason = owner_limit_micros, "Plafond propriétaire atteint"
            allowed = max_tokens
            if left <= 0:
                raise BudgetExceeded(reason)
            if cost(allowed) > left:
                minimum = min(MIN_OUTPUT_TOKENS, max_tokens)
                if cost(minimum) > left:
                    raise BudgetExceeded(reason)
                # Recherche entière sur le coût arrondi réellement inscrit dans le registre.
                lo, hi = minimum, max_tokens
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if cost(mid) <= left:
                        lo = mid
                    else:
                        hi = mid - 1
                allowed = lo
            return self._insert_reservation(conn, handle, agent, task_id, model, cost(allowed), operation_key, searches), allowed

    def reserve_fixed(self, agent: str, task_id, model: str, usd: float, *, operation_key=None, searches=None,
                      expected_attempts=None, authorization_id=None, authorization_payload=None) -> int:
        """Réservation à coût fixe sous les mêmes quatre plafonds."""
        amount = _micros(usd)
        searches = int(model == "brave-search") if searches is None else searches
        if model == "brave-search" and searches != 1:
            raise ValueError("Une recherche Brave doit réserver exactement une unité.")
        with self._reservation() as (conn, handle):
            self._check_incident(agent, task_id)
            self._check_searches(searches)
            left, reason = min(self._limits(task_id), key=lambda item: item[0])
            if left < amount:
                raise BudgetExceeded(reason)
            return self._insert_reservation(conn, handle, agent, task_id, model, amount, operation_key, searches,
                                            expected_attempts=expected_attempts, authorization_id=authorization_id,
                                            authorization_payload=authorization_payload)

    def _operation(self, rid):
        return self.db.one("SELECT * FROM budget_operations WHERE reservation_id=?", (rid,))

    def _transaction(self):
        conn = self.db.conn
        if conn.in_transaction:
            raise RuntimeError("Transaction financière imbriquée refusée.")
        conn.execute("BEGIN IMMEDIATE")
        try:
            from .module_witness import check
            check(self.db.path, conn)
        except BaseException:
            conn.rollback()
            raise
        return conn

    def _seal_module_operation(self, conn, row):
        if (row["operation_key"] or "").startswith("module:p2:"):
            from .module_witness import seal
            seal(self.db.path, conn)

    def _settle(self, rid, agent, task_id, model, usd, inp, out, searches, *, manual=False):
        from .db import iso
        usd = _micros(usd) / 1_000_000
        if type(searches) is not int or searches < 0:
            raise ValueError("Usage de recherches invalide.")
        if rid is None:
            # Historique : enregistrement explicite sans réservation, non idempotent.
            self.db.add_cost(agent, task_id, model, inp, out, searches, usd)
            return usd
        conn = self._transaction()
        try:
            row = self._operation(rid)
            if row is None or (row["agent"], row["task_id"], row["model"]) != (agent, task_id, model):
                raise ValueError("Identité de réservation inconnue ou incohérente.")
            if row["state"] == "settled":
                previous = self.db.one("SELECT input_tokens, output_tokens, web_searches FROM costs WHERE id=?", (row["cost_id"],))
                if (row["actual_usd"] != usd or previous is None
                        or (manual and previous["web_searches"] != searches)
                        or (not manual and tuple(previous) != (inp, out, searches))):
                    raise ValueError("Règlement déjà enregistré avec des valeurs différentes.")
                conn.commit()
                self._close_handle(rid)
                return usd
            if row["state"] not in (("active", "uncertain") if manual else ("active",)):
                raise ValueError("État incompatible avec le règlement.")
            if not manual and rid not in self._handles:
                raise ValueError("Réservation sans appel actif local : réconciliation explicite requise.")
            cost_id = self.db.add_cost(agent, task_id, model, inp, out, searches, usd, commit=False)
            conn.execute("UPDATE budget_operations SET state='settled', actual_usd=?, cost_id=?, resolution=?, updated_at=? "
                         "WHERE reservation_id=?", (usd, cost_id, "manual" if manual else "response", iso(), rid))
            conn.execute("DELETE FROM budget_reservations WHERE id=?", (rid,))
            quota = self.db.one("SELECT units FROM budget_search_reservations WHERE reservation_id=?", (rid,))
            if quota is not None and searches > quota[0]:
                conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                             (iso(), "systeme", "budget", f"Réservation #{rid} : recherches supérieures au quota réservé", task_id))
            if _booked_micros(usd) > _booked_micros(row["reserved_usd"]):
                conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                             (iso(), "systeme", "budget", f"Réservation #{rid} : coût supérieur au montant réservé", task_id))
            self._seal_module_operation(conn, row)
            conn.commit()
            self._close_handle(rid)
            return usd
        except BaseException:
            conn.rollback()
            raise

    def settle_fixed(self, rid: int | None, agent: str, task_id, model: str, usd: float,
                     units_in: int = 0, searches: int = 0) -> float:
        try:
            return self._settle(rid, agent, task_id, model, usd, int(units_in), 0, searches)
        except Exception:
            self.mark_uncertain(rid)
            raise

    def release(self, rid: int | None) -> None:
        """Refus confirmé avant facturation ; ne libère jamais une dépense incertaine."""
        from .db import iso
        if rid is None:
            return
        conn = self._transaction()
        try:
            row = self._operation(rid)
            if row is None:
                raise ValueError("Réservation inconnue.")
            if row["state"] == "active":
                if rid not in self._handles:
                    raise ValueError("Réconciliation explicite requise.")
                conn.execute("DELETE FROM budget_reservations WHERE id=?", (rid,))
                conn.execute("UPDATE budget_operations SET state='released', actual_usd=0, resolution='confirmed_refusal', updated_at=? "
                             "WHERE reservation_id=?", (iso(), rid))
            elif row["state"] != "released":
                raise ValueError("Une réservation incertaine ou réglée ne peut pas être libérée.")
            self._seal_module_operation(conn, row)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            self._close_handle(rid)

    def mark_uncertain(self, rid):
        from .db import iso
        # Un autre processus ne peut ni régler, ni dégrader un appel actif.
        # Les orphelins ne sont traités que par la réconciliation exclusive.
        if rid not in self._handles:
            return
        try:
            conn = self._transaction()
            try:
                row = self._operation(rid)
                conn.execute("UPDATE budget_operations SET state='uncertain', resolution='unknown', updated_at=? "
                             "WHERE reservation_id=? AND state='active'", (iso(), rid))
                if row is not None:
                    self._seal_module_operation(conn, row)
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        finally:
            self._close_handle(rid)

    def fail(self, rid, *, confirmed=False):
        if confirmed:
            self.release(rid)
        else:
            self.mark_uncertain(rid)

    def settle(self, rid: int | None, agent: str, task_id, model: str, usage: dict) -> float:
        try:
            if not usage or not {"input_tokens", "output_tokens"} <= usage.keys():
                raise LLMError("Usage manquant : réconciliation financière requise.", uncertain=True)
            if any(type(usage[k]) is not int or usage[k] < 0 for k in ("input_tokens", "output_tokens")):
                raise LLMError("Usage invalide : réconciliation financière requise.", uncertain=True)
            raw_searches = (usage.get("server_tool_use") or {}).get("web_search_requests", 0)
            if type(raw_searches) is not int or raw_searches < 0:
                raise LLMError("Usage de recherches invalide : réconciliation requise.", uncertain=True)
            usd, inp, out, searches = compute_cost(self.cfg["prices"], model, usage)
            return self._settle(rid, agent, task_id, model, usd, inp, out, searches)
        except Exception:
            self.mark_uncertain(rid)
            raise

    def unresolved(self):
        with self.db.conn:
            self.db.adopt_budget_reservations()
        return self.db.q("SELECT o.reservation_id,o.agent,o.task_id,o.model,o.reserved_usd,o.state,o.updated_at,q.units AS reserved_searches "
                         "FROM budget_operations o LEFT JOIN budget_search_reservations q ON q.reservation_id=o.reservation_id "
                         "WHERE o.state IN ('active','uncertain') ORDER BY o.reservation_id")

    def reconcile(self, rid: int, usd: float, *, searches=None):
        """Le propriétaire déclare le montant vérifié (0 = non facturé) ; aucun appel externe."""
        from .process_lock import finance_gate
        from .db import iso
        usd = _micros(usd) / 1_000_000
        with finance_gate(self.cfg.db_path, exclusive=True):
            with self.db.conn:
                self.db.adopt_budget_reservations()
            row = self._operation(rid)
            if row is None:
                raise ValueError("Réservation inconnue.")
            if searches is None:
                if row["state"] == "settled":
                    previous = self.db.one("SELECT web_searches FROM costs WHERE id=?", (row["cost_id"],))
                    if previous is None:
                        raise ValueError("Reçu comptable absent.")
                    searches = previous[0]
                elif row["state"] == "released":
                    searches = 0
                else:
                    quota = self.db.one("SELECT units FROM budget_search_reservations WHERE reservation_id=?", (rid,))
                    if quota is None:
                        raise ValueError("Ancienne réservation : préciser le nombre vérifié de recherches.")
                    searches = quota[0]
            if type(searches) is not int or searches < 0:
                raise ValueError("Nombre de recherches invalide.")
            if usd or searches or row["state"] == "settled":
                return self._settle(rid, row["agent"], row["task_id"], row["model"], usd, 0, 0, searches, manual=True)
            conn = self._transaction()
            try:
                row = self._operation(rid)
                if row["state"] == "released":
                    conn.commit()
                    return 0.0
                if row["state"] not in ("active", "uncertain"):
                    raise ValueError("Règlement déjà enregistré.")
                conn.execute("DELETE FROM budget_reservations WHERE id=?", (rid,))
                conn.execute("UPDATE budget_operations SET state='released', actual_usd=0, resolution='manual', updated_at=? "
                             "WHERE reservation_id=?", (iso(), rid))
                self._seal_module_operation(conn, row)
                conn.commit()
                return 0.0
            except BaseException:
                conn.rollback()
                raise

    def searches_left(self) -> int:
        return max(0, int(self.cfg["budget"]["web_searches_per_day"]) - self.db.searches_today() - self._held_searches())

    def record(self, agent: str, task_id, model: str, usage: dict) -> float:
        usd, inp, out, searches = compute_cost(self.cfg["prices"], model, usage)
        self.db.add_cost(agent, task_id, model, inp, out, searches, usd)
        return usd
