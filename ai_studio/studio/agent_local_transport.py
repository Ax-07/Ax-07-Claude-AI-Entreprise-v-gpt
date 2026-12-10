"""Transport local du Studio 07G.4.2 : connexion, tâche individuelle et consentement.

Le propriétaire fournit le lien de bootstrap existant, non une clé API ni la
clé maîtresse. Aucun accès au profil, à SQLite, au fournisseur ou au réseau
externe. Pas de redirection automatique ni proxy. Le serveur seul exécute
la tâche et gère les réservations après confirmation explicite.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import http.client
from http.cookies import SimpleCookie, CookieError
import json
import math
import re

from .automation_agent_bridge import Request, MAX_REQUEST, MAX_REPLY

TOKEN = r"[A-Za-z0-9_-]{43}"
LINK = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/\?cle=(" + TOKEN + r")")
CAPABILITY = "/api/selected-text/transport"
MAX_RESPONSE = 16384
TIMEOUT = 4


class TransportError(ValueError):
    """Diagnostic utilisateur fixe, sans données reçues ni secret."""


def parse_link(link):
    match = LINK.fullmatch(link.strip()) if isinstance(link, str) and len(link) <= 256 else None
    if not match or not 1 <= int(match[1]) <= 65535:
        raise TransportError("Lien local invalide : utilise python -m ai_studio lien.")
    return int(match[1]), match[2]


def _get(port, path, cookie=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
    try:
        headers = {"Accept": "application/json", "Connection": "close"}
        if cookie is not None:
            headers["Cookie"] = cookie
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise TransportError("Réponse locale trop volumineuse.")
        return response.status, response.headers, data
    except (OSError, http.client.HTTPException, UnicodeError):
        raise TransportError("Serveur local indisponible ou réponse interrompue.") from None
    finally:
        connection.close()


def _cookie(port, headers):
    values = headers.get_all("Set-Cookie") or []
    name = f"studio_session_{port}"
    try:
        cookies = SimpleCookie()
        if len(values) != 1:
            raise ValueError()
        cookies.load(values[0])
        if set(cookies) != {name}:
            raise ValueError()
        c = cookies[name]
        if (not re.fullmatch(TOKEN, c.value) or c["path"] != "/" or c["domain"]
                or not c["httponly"] or c["samesite"].lower() != "strict"):
            raise ValueError()
        return name + "=" + c.value
    except (CookieError, ValueError, TypeError):
        raise TransportError("Session locale invalide.") from None


def _agents(port, cookie):
    status, headers, raw = _get(port, CAPABILITY, cookie)
    if status in (401, 403):
        raise TransportError("Session refusée ou expirée : demande un nouveau lien.")
    if status == 404:
        raise TransportError("Mode individuel requis ou serveur à mettre à jour.")
    if status != 200 or not (headers.get("Content-Type") or "").startswith("application/json"):
        raise TransportError("Découverte du serveur refusée.")
    try:
        data = json.loads(raw)
        if (not isinstance(data, dict) or set(data) != {"schema", "mode", "agents"}
                or type(data["schema"]) is not int or data["schema"] != 1
                or data["mode"] != "selected_text" or not isinstance(data["agents"], list)
                or not 1 <= len(data["agents"]) <= 64):
            raise ValueError()
        result = []
        seen = set()
        for row in data["agents"]:
            if (not isinstance(row, dict) or set(row) != {"id", "title"}
                    or not isinstance(row["id"], str)
                    or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", row["id"])
                    or row["id"] in seen or not isinstance(row["title"], str)
                    or not 1 <= len(row["title"]) <= 200 or not row["title"].isprintable()):
                raise ValueError()
            seen.add(row["id"])
            result.append((row["id"], row["title"]))
        return tuple(result)
    except (ValueError, TypeError, RecursionError):
        raise TransportError("Contrat de découverte incompatible.") from None


@dataclass(frozen=True)
class LocalSession:
    port: int
    _cookie: str = field(repr=False)
    agents: tuple

    def check(self):
        return LocalSession(self.port, self._cookie, _agents(self.port, self._cookie))

    def create_task(self, intent):
        if not isinstance(intent, TaskIntent) or intent.agent not in {a[0] for a in self.agents}:
            raise TransportError("Agent ou demande non disponible.")
        row = _task_http(self, "POST", "/api/tasks", intent.body())
        return _record(intent, row)

    def read_task(self, record):
        if not isinstance(record, TaskRecord):
            raise TransportError("Tâche inconnue.")
        row = _task_http(self, "GET", f"/api/tasks/{record.id}")
        return _record(record.intent, row, record.id)

    def execute_task(self, record, max_micros, *, confirmed=False):
        if (not isinstance(record, TaskRecord) or not record.can_execute
                or confirmed is not True or type(max_micros) is not int
                or not 1 <= max_micros <= 1_000_000_000):
            raise TransportError("Confirmation financière explicite requise.")
        result = _task_http(self, "POST", f"/api/tasks/{record.id}/execute-text",
                            {"confirm": True, "digest": record.digest, "max_micros": max_micros},
                            timeout=180)
        if not isinstance(result, dict) or set(result) != {"status", "task"}:
            raise TransportError("Réponse d'exécution incompatible.")
        updated = _record(record.intent, result["task"], record.id)
        if result["status"] != updated.status or updated.status not in ("done", "blocked", "failed"):
            raise TransportError("État d'exécution divergent.")
        return updated


def open_owner_session(link):
    """Bootstrap commun, sans découverte spécifique à un module."""
    port, token = parse_link(link)
    status, headers, _ = _get(port, "/?cle=" + token)
    if status != 303 or headers.get_all("Location") != ["/"]:
        raise TransportError("Lien refusé, expiré ou déjà utilisé.")
    return port, _cookie(port, headers)


def connect(link):
    port, cookie = open_owner_session(link)
    return LocalSession(port, cookie, _agents(port, cookie))


# 07G.4.3 : le titre contient l'identifiant local pour retrouver une création
# dont la réponse HTTP serait perdue. Aucune relance ni récupération implicite.
MAX_TASK_RESPONSE = 512 * 1024


def budget_micros(text):
    if not isinstance(text, str) or len(text) > 24:
        raise TransportError("Plafond USD invalide.")
    raw = text.strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,6})?", raw):
        raise TransportError("Plafond USD invalide (6 décimales maximum).")
    whole, _, fraction = raw.partition(".")
    micros = int(whole) * 1_000_000 + int(fraction.ljust(6, "0"))
    if not 1 <= micros <= 1_000_000_000:
        raise TransportError("Plafond USD hors limites.")
    return micros


@dataclass(frozen=True)
class TaskIntent:
    request_id: str
    agent: str
    prompt: str = field(repr=False)

    def __post_init__(self):
        if (not isinstance(self.request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", self.request_id)
                or not isinstance(self.agent, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", self.agent)
                or not isinstance(self.prompt, str) or not 1 <= len(self.prompt) <= MAX_REQUEST
                or self.prompt.strip() != self.prompt):
            raise TransportError("Demande de tâche invalide.")

    @classmethod
    def from_request(cls, request, agent):
        if not isinstance(request, Request):
            raise TransportError("Prépare d'abord la demande.")
        return cls(request.request_id, agent, request.prompt)

    @property
    def title(self):
        return "Studio automation " + self.request_id

    def body(self):
        return {"agent": self.agent, "title": self.title, "description": self.prompt}


@dataclass(frozen=True)
class TaskRecord:
    intent: TaskIntent
    id: int
    status: str
    outcome: str
    cost_usd: float
    provider: str
    model: str
    estimated_usd: float | None
    task_cap_usd: float | None
    credential_present: bool
    digest: str = field(repr=False)
    result: str = field(repr=False)

    @property
    def can_execute(self):
        return self.status == "pending" and bool(self.digest)

    @property
    def result_ready(self):
        return self.status == "done" and self.outcome == "answered" and 0 < len(self.result) <= MAX_REPLY


def _number(value):
    if type(value) not in (int, float) or not 0 <= value <= 1e9 or not math.isfinite(value):
        raise TransportError("Montant retourné invalide.")
    return float(value)


def _short_text(value):
    if not isinstance(value, str) or len(value) > 200 or (value and not value.isprintable()):
        raise TransportError("Métadonnée retournée invalide.")
    return value


def _record(intent, row, expected_id=None):
    if (not isinstance(row, dict) or type(row.get("id")) is not int
            or not 1 <= row["id"] < 2**63 or (expected_id is not None and row["id"] != expected_id)
            or any(row.get(k) != v for k,v in intent.body().items())
            or type(row.get("selected_text_only")) is not int or row["selected_text_only"] != 1
            or row.get("created_by") != "owner" or row.get("execution_scope") != "legacy"
            or row.get("status") not in ("pending", "running", "done", "blocked", "failed", "cancelled")):
        raise TransportError("Tâche retournée différente de la demande.")
    preview = row.get("selected_text_preview")
    if not isinstance(preview, dict):
        raise TransportError("Estimation locale absente.")
    status = row["status"]
    enabled = preview.get("execution_enabled") is True
    provider = _short_text(preview.get("provider", ""))
    model = _short_text(preview.get("model", ""))
    estimate = _number(preview["estimated_usd"]) if "estimated_usd" in preview else None
    cap = _number(preview["task_cap_usd"]) if "task_cap_usd" in preview else None
    credential = preview.get("credential_present") is True
    digest = preview.get("confirmation_digest", "") if enabled else ""
    if enabled and (status != "pending" or not isinstance(digest,str)
                    or not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or not provider or not model or estimate is None or cap is None or cap <= 0
                    or not credential or preview.get("eligible") is not True
                    or preview.get("configuration_ready") is not True
                    or preview.get("budget_not_exhausted") is not True):
        raise TransportError("Autorisation retournée incompatible.")
    result = row.get("result")
    if result is None:
        result = ""
    if not isinstance(result, str):
        raise TransportError("Résultat textuel invalide.")
    return TaskRecord(intent, row["id"], status, _short_text(row.get("outcome") or ""),
                      _number(row.get("cost_usd")), provider, model, estimate, cap,
                      credential, digest, result)


def _task_http(session, method, path, body=None, *, timeout=10):
    # Chemins internes construits à partir d'identifiants entiers vérifiés.
    if not ((method == "GET" and body is None and re.fullmatch(r"/api/tasks/[1-9][0-9]*", path))
            or (method == "POST" and isinstance(body, dict)
                and (path == "/api/tasks" or re.fullmatch(r"/api/tasks/[1-9][0-9]*/execute-text", path)))):
        raise TransportError("Route de tâche interdite.")
    connection = http.client.HTTPConnection("127.0.0.1", session.port, timeout=timeout)
    try:
        headers = {"Accept":"application/json", "Connection":"close", "Cookie":session._cookie}
        payload = None
        if method == "POST":
            headers.update({"Content-Type":"application/json", "X-AI-Studio":"1",
                            "Origin":f"http://127.0.0.1:{session.port}"})
            payload = json.dumps(body, ensure_ascii=True, allow_nan=False).encode("ascii")
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read(MAX_TASK_RESPONSE+1)
        if response.status in (401,403):
            raise TransportError("Session refusée ou expirée.")
        if response.status == 409:
            raise TransportError("Tâche ou confirmation refusée par le serveur.")
        if (response.status != 200 or len(raw)>MAX_TASK_RESPONSE
                or not (response.getheader("Content-Type") or "").startswith("application/json")):
            raise TransportError("Réponse locale refusée ou incompatible.")
        return json.loads(raw)
    except TransportError:
        raise
    except (OSError, http.client.HTTPException, ValueError, UnicodeError, RecursionError):
        raise TransportError("Échange local non confirmé.") from None
    finally:
        connection.close()
