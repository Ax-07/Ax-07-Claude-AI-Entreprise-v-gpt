"""API locale + tableau de bord Command HQ.

Lancement : python -m ai_studio serveur   →   http://127.0.0.1:8765

Sécurité :
- écoute uniquement sur 127.0.0.1 (jamais sur le réseau) ;
- l'en-tête Host doit être 127.0.0.1 ou localhost (protection contre le « DNS rebinding ») ;
- toute requête qui modifie quelque chose (POST) doit porter l'en-tête X-AI-Studio: 1, qu'une page web
  d'un autre site ne peut pas envoyer sans autorisation CORS : un site malveillant ouvert dans ton
  navigateur ne peut donc pas valider une action à ta place.
"""
from __future__ import annotations

import hashlib
import base64
import json
import re
import sys
import mimetypes
import threading
import logging
import uuid
import io
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .db import DB

WEB_DIR = Path(__file__).resolve().parent / "web"
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

# Gestionnaires par domaine (lot 10, 06/12/2026) : réimportés ici pour la table des routes, le gestionnaire HTTP
# et la compatibilité des imports existants (from ai_studio.server import …).
from .api.common import (  # noqa: F401
    POLE_COLORS,
    ApiError,
    _query_int,
    _preview_file,
    _row,
)
from .api.pilotage import (  # noqa: F401
    engine_state,
    status,
    _backup_external_problem,
    _uncertain_spend_count,
    mission_history,
    maintenance,
    achievements,
    agents,
    tasks,
    queue,
    task_detail,
    activities,
    objectives,
    insights,
    MAP_POLES,
    map_settings,
    set_map,
    integrations,
    add_objective,
    set_objective,
    retry_task,
    _get_report,
    _get_agent_rules,
    _get_missions,
    _get_mission,
    _post_mission_verify,
    _post_agent_rule_remove,
)
from .api.ventes import (  # noqa: F401
    revenue,
    sales,
    order_detail,
    inbox,
    costs,
    _get_module_finance_list,
    _get_module_finance,
    _get_costs_uncertain,
    _get_finances_receipts,
    _get_prospects,
    _post_costs_reconcile,
    _post_module_finance,
)
from .api.business import (  # noqa: F401
    _get_settings_company,
    _get_business_crm,
    _post_settings_company,
    _post_business_commercial,
    _post_business_pipeline,
    SUPPORT_FIELDS,
    _post_business_support,
    MARKETING_FIELDS,
    _post_business_marketing,
    _post_business_crm,
)
from .api.fichiers import (  # noqa: F401
    studio,
    page_preview,
    PREVIEW_TYPES,
    video_preview,
    media_preview,
    deliverable_preview,
    _workspace_path,
    files,
    file_download,
    file_content,
    library,
)
from .api.journal import (  # noqa: F401
    EVENT_ALERT_KINDS,
    EVENT_IMPORTANT_KINDS,
    event_importance,
    _event_labels,
    events,
    journal_catalog,
    journal_events,
    _get_events,
)
from .api.decisions import (  # noqa: F401
    approvals,
    decide_approval,
    resolve_approval,
    _post_approval,
)
from .api.video import (  # noqa: F401
    _video_settings_errors,
    _get_video_settings,
    _get_video_voices,
    _get_video_sample,
    _video_errors,
    _post_video_sample,
    _post_video_channel,
    _post_video_captures,
    _post_studio_publication,
)
from .api.chat import (  # noqa: F401
    _post_chat_thread,
    _chat_history,
    _chat_threads,
    _create_selected_text,
    _execute_selected_text,
    _chat_send,
)


def _incident(exc: Exception, stage: str) -> str:
    """Diagnostic borné : ni message d'exception, ni données HTTP, ni chemins."""
    incident = uuid.uuid4().hex
    frames = []
    tb = exc.__traceback__
    while tb is not None:
        frames.append(f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}")
        tb = tb.tb_next
    logging.getLogger(__name__).error(
        "Incident HTTP %s étape=%s type=%s frames=%s",
        incident, stage, type(exc).__name__, ">".join(frames[-12:]))
    return incident


def _dashboard_csp(data: bytes) -> str:
    """Empreinte générée à la construction du cockpit, LF canonique."""
    scripts = re.findall(rb"<script>(.*?)</script>", data.replace(b"\r\n", b"\n"), re.S)
    if len(scripts) != 1:
        raise ApiError(503, "Cockpit non qualifié : script divergent")
    digest = base64.b64encode(hashlib.sha256(scripts[0]).digest()).decode("ascii")
    try:
        expected = (WEB_DIR / "dashboard-csp.sha256").read_text(encoding="ascii").strip()
    except OSError:
        raise ApiError(503, "Empreinte du cockpit indisponible") from None
    if digest != expected:
        raise ApiError(503, "Cockpit non qualifié : empreinte divergente")
    return ("default-src 'self'; script-src 'self' 'sha256-" + digest + "'; "
            "script-src-attr 'none'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


# ====================================================================== lecture des données


# ====================================================================== actions


# ====================================================================== serveur HTTP
class _DeadlineInput(io.RawIOBase):
    """Échéance monotone sous le tampon HTTP, appliquée uniquement aux lectures."""

    def __init__(self, raw, connection):
        super().__init__()
        self.raw = raw
        self.connection = connection
        self.deadline = None
        self.timed_out = False

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.timed_out:
            raise TimeoutError("Délai de réception HTTP dépassé")
        previous = self.connection.gettimeout()
        if self.deadline is None:
            return self.raw.readinto(buffer)
        left = self.deadline - time.monotonic()
        if left <= 0:
            self.timed_out = True
            raise TimeoutError("Délai de réception HTTP dépassé")
        # Respecter les délais natifs plus courts (P4, rejet Automation, Studio).
        self.connection.settimeout(left if previous is None else min(left, previous))
        try:
            count = self.raw.readinto(buffer)
            if time.monotonic() >= self.deadline:
                raise TimeoutError("Délai de réception HTTP dépassé")
            return count
        except TimeoutError:
            self.timed_out = True
            raise
        finally:
            # Aucun délai de réception ne fuit vers le traitement ou wfile.
            self.connection.settimeout(previous)

    def close(self):
        try:
            self.raw.close()
        finally:
            super().close()


# ============================================================================ Routes GET propriétaire
# Table déclarative (plan d'audit, étape 3) : motif, gestionnaire (cfg, db, q, *arguments) et forme de la
# réponse : "json" (corps JSON, statut 200), "preview" ((octets, type) servis par _preview, isolés) ou
# "download" ((octets, nom) en pièce jointe). Un gestionnaire lève ApiError pour tout autre statut.
# <id> : entier ; <nom> : un segment ; <reste> (dernier) : les segments restants, éventuellement aucun.
def _match_route(pattern, parts):
    """Arguments extraits d'un chemin découpé (<id> entier, <nom> texte), ou None."""
    if len(parts) != len(pattern):
        return None
    args = []
    for want, got in zip(pattern, parts):
        if want == "<id>":
            if not got.isdigit():
                return None
            args.append(int(got))
        elif want == "<nom>":
            args.append(got)
        elif want != got:
            return None
    return args


class GetRoute:
    __slots__ = ("pattern", "handler", "kind")

    def __init__(self, pattern: str, handler, kind: str = "json"):
        if kind not in ("json", "preview", "download"):
            raise ValueError(kind)
        self.pattern = tuple(pattern.split("/"))
        self.handler = handler
        self.kind = kind

    def match(self, parts):
        if self.pattern[-1] == "<reste>":
            fixed = len(self.pattern) - 1
            args = _match_route(self.pattern[:fixed], parts[:fixed]) if len(parts) >= fixed else None
            return None if args is None else [*args, "/".join(parts[fixed:])]
        return _match_route(self.pattern, parts)


GET_ROUTES = (
    GetRoute("status", lambda cfg, db, q: status(cfg, db)),
    GetRoute("agents", lambda cfg, db, q: agents(cfg, db)),
    GetRoute("approvals", lambda cfg, db, q: approvals(cfg, db)),
    GetRoute("approvals/<id>/livrable/<reste>", lambda cfg, db, q, aid, sub: deliverable_preview(cfg, db, aid, sub), "preview"),
    GetRoute("approvals/<id>/media", lambda cfg, db, q, aid: media_preview(cfg, db, aid), "preview"),
    GetRoute("approvals/<id>/video", lambda cfg, db, q, aid: (video_preview(cfg, db, aid), "video/mp4"), "preview"),
    GetRoute("approvals/<id>/preview", lambda cfg, db, q, aid: (page_preview(cfg, db, aid),), "preview"),
    GetRoute("costs", lambda cfg, db, q: costs(cfg, db)),
    GetRoute("costs/uncertain", _get_costs_uncertain),
    GetRoute("finances/receipts", _get_finances_receipts),
    GetRoute("report", _get_report),
    GetRoute("objectives", lambda cfg, db, q: objectives(cfg, db)),
    GetRoute("files", lambda cfg, db, q: files(cfg, db)),
    GetRoute("file", lambda cfg, db, q: file_content(cfg, db, q("path"))),
    GetRoute("download", lambda cfg, db, q: file_download(cfg, q("path")), "download"),
    GetRoute("map", lambda cfg, db, q: map_settings(cfg, db)),
    GetRoute("integrations", lambda cfg, db, q: integrations(cfg, db)),
    GetRoute("sales", lambda cfg, db, q: sales(cfg, db)),
    GetRoute("sales/<id>", lambda cfg, db, q, oid: order_detail(cfg, db, oid)),
    GetRoute("inbox", lambda cfg, db, q: inbox(cfg, db)),
    GetRoute("activities", lambda cfg, db, q: activities(cfg, db)),
    GetRoute("studio", lambda cfg, db, q: studio(cfg, db)),
    GetRoute("maintenance", lambda cfg, db, q: maintenance(cfg, db)),
    GetRoute("queue", lambda cfg, db, q: queue(cfg, db)),
    GetRoute("tasks", lambda cfg, db, q: tasks(cfg, db, q("status"), q("agent"), _query_int(q("limit"), 50))),
    GetRoute("tasks/<id>", lambda cfg, db, q, tid: task_detail(cfg, db, tid)),
    GetRoute("chat", lambda cfg, db, q: _chat_history(db, _query_int(q("thread"), 0))),
    GetRoute("chat/threads", lambda cfg, db, q: _chat_threads(db)),
    GetRoute("missions", _get_missions),
    GetRoute("missions/<nom>/<nom>", _get_mission),
    GetRoute("library", lambda cfg, db, q: library(db, q("q"), _query_int(q("id"), 0))),
    GetRoute("insights", lambda cfg, db, q: insights(cfg, db, _query_int(q("days"), 7))),
    GetRoute("events", _get_events),
    GetRoute("agent-rules", _get_agent_rules),
    GetRoute("prospects", _get_prospects),
    GetRoute("settings/company", _get_settings_company),
    GetRoute("business/crm", _get_business_crm),
    GetRoute("module-finance", _get_module_finance_list),
    GetRoute("module-finance/<id>", _get_module_finance),
    GetRoute("video/settings", _get_video_settings),
    GetRoute("video/voices", _get_video_voices),
    GetRoute("video/sample/<nom>", _get_video_sample, "preview"),
)


# ============================================================================ Routes POST propriétaire
# Table déclarative (plan d'audit, étape 3) : chaque route exige par défaut l'en-tête Origin exact, en plus
# des contrôles communs (session, X-AI-Studio, Origin éventuelle identique, Sec-Fetch-Site). Les routes
# historiques sans Origin exacte sont nommées une à une (exact_origin=False) ; une nouvelle route ne peut
# donc pas oublier ce contrôle. Un gestionnaire renvoie le corps JSON de la réponse 200 ou lève ApiError.
class PostRoute:
    __slots__ = ("pattern", "handler", "exact_origin", "flag")

    def __init__(self, pattern: str, handler, *, exact_origin: bool = True, flag: str | None = None):
        self.pattern = tuple(pattern.split("/"))
        self.handler = handler
        self.exact_origin = exact_origin
        self.flag = flag                    # option runtime.<flag> requise (route absente sinon : 404)

    def match(self, parts):
        """Arguments extraits (<id> entier, <nom> texte) ou None."""
        return _match_route(self.pattern, parts)

    def enabled(self, cfg) -> bool:
        return self.flag is None or cfg.get("runtime", self.flag, default=False) is True


POST_ROUTES = (
    PostRoute("settings/company", _post_settings_company),
    PostRoute("costs/reconcile", _post_costs_reconcile),
    PostRoute("business/commercial", _post_business_commercial),
    PostRoute("business/crm", _post_business_crm),
    PostRoute("business/pipeline", _post_business_pipeline),
    PostRoute("business/support", _post_business_support),
    PostRoute("business/marketing", _post_business_marketing),
    PostRoute("studio/publication", _post_studio_publication),
    PostRoute("tasks", lambda cfg, db, body, **_: _create_selected_text(cfg, db, body), flag="selected_text_enabled"),
    PostRoute("tasks/<id>/execute-text", lambda cfg, db, body, tid, **_: _execute_selected_text(cfg, db, tid, body),
              flag="selected_text_enabled"),
    PostRoute("module-finance/<id>", _post_module_finance),
    # Routes historiques : contrôles communs seulement (Origin vérifiée si présente).
    PostRoute("approvals/<id>", _post_approval, exact_origin=False),
    PostRoute("approvals/<id>/resolve", lambda cfg, db, body, aid, **_: resolve_approval(cfg, db, aid, body), exact_origin=False),
    PostRoute("objectives", lambda cfg, db, body, **_: add_objective(cfg, db, body), exact_origin=False),
    PostRoute("map", lambda cfg, db, body, **_: set_map(cfg, db, body), exact_origin=False),
    PostRoute("chat", lambda cfg, db, body, **_: _chat_send(cfg, db, body), exact_origin=False),
    PostRoute("missions/<nom>/<nom>", _post_mission_verify, exact_origin=False),
    PostRoute("video/sample", _post_video_sample, exact_origin=False),
    PostRoute("video/channel/<nom>", _post_video_channel, exact_origin=False),
    PostRoute("video/captures", _post_video_captures, exact_origin=False),
    PostRoute("agent-rules/<id>/remove", _post_agent_rule_remove, exact_origin=False),
    PostRoute("chat/threads", _post_chat_thread, exact_origin=False),
    PostRoute("objectives/<id>", lambda cfg, db, body, oid, **_: set_objective(cfg, db, oid, body), exact_origin=False),
    PostRoute("tasks/<id>/retry", lambda cfg, db, body, tid, **_: retry_task(cfg, db, tid), exact_origin=False),
)

def make_handler(cfg, demo_path=None, *, creative_demo=False):
    # Opt-in explicite de la démonstration ; jamais la base commune.
    demo_lock = threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        server_version = "AIStudio/0.2"
        timeout = 30  # délai d’inactivité historique par opération socket
        request_header_seconds = 15
        request_body_seconds = 60
        # Import binaire natif limité à 256 Mio : budget distinct, pas de
        # changement de taille/quota, d'autorisation ou de traitement média.
        media_upload_seconds = 600

        def setup(self):
            super().setup()
            self._request_input = _DeadlineInput(self.rfile.detach(), self.connection)
            self.rfile = io.BufferedReader(self._request_input)

        def handle_one_request(self):
            self._request_input.deadline = time.monotonic() + self.request_header_seconds
            try:
                super().handle_one_request()
            finally:
                self._request_input.deadline = None
                if self._request_input.timed_out:
                    self.close_connection = True

        def parse_request(self):
            if not super().parse_request():
                return False
            # Le budget d'en-têtes n'est pas réinitialisé entre les lignes.
            # Le budget du corps est indépendant, jamais renouvelé par chunk.
            path = self.path.partition("?")[0].rstrip("/")
            budget = (self.media_upload_seconds
                      if self.command == "POST" and path == "/api/studio-edit/assets/upload"
                      else self.request_body_seconds)
            self._request_input.deadline = time.monotonic() + budget
            return True

        def log_message(self, fmt, *args):  # silencieux
            pass

        # -- utilitaires
        def _host_ok(self) -> bool:
            hosts = self.headers.get_all("Host") or []
            return (len(hosts) == 1 and hosts[0].lower() in
                    {f"{name}:{self.server.server_port}" for name in ALLOWED_HOSTS})

        def _send(self, status: int, data, ctype="application/json; charset=utf-8", gzipped: bool = False, etag: str = "", csp=None):
            auto_rejection = (status in (401, 403) and self.command == "POST"
                              and (urlparse(self.path).path.rstrip("/") == "/api/automation"
                                   or urlparse(self.path).path.startswith("/api/automation/")))
            if auto_rejection:
                from .automation.http_api import discard_rejected_body
                discard_rejected_body(self)
                self.close_connection = True
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            if auto_rejection:
                self.send_header("Connection", "close")
            if etag:
                self.send_header("ETag", etag)
            self.send_header("Content-Type", ctype)
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            # Fichiers statiques : le navigateur garde une copie mais revérifie à chaque chargement (réponse 304 si
            # rien n'a changé). Ainsi une mise à jour (git pull) est visible immédiatement, sans vider le cache.
            self.send_header("Cache-Control", "no-cache" if etag else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", csp or
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                             "font-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _download(self, data: bytes, name: str):
            """Fichier de l'espace de travail en pièce jointe : jamais interprété par le navigateur."""
            from urllib.parse import quote
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe=""))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _preview(self, body: bytes, ctype: str = "text/html; charset=utf-8"):
            """Aperçu d'une page ou d'un livrable avant validation : aucun script, isolé (sandbox)."""
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if ctype in ("application/pdf", "video/mp4", "image/png", "image/jpeg", "audio/mpeg"):   # visionneuses : pas de « sandbox »
                self.send_header("Content-Disposition", "inline")
            else:
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self' 'unsafe-inline'; "
                                 "img-src 'self' data:; font-src 'self' data:; sandbox")
            self.end_headers()
            self.wfile.write(body)

        def _db(self):
            return DB(cfg.db_path)

        def _content_length(self) -> int:
            values = self.headers.get_all("Content-Length") or []
            if self.headers.get("Transfer-Encoding") is not None or len(values) > 1:
                raise ApiError(400, "Encadrement HTTP invalide")
            if not values:
                return 0
            raw = values[0].strip()
            if not re.fullmatch(r"[0-9]{1,19}", raw):
                raise ApiError(400, "Content-Length invalide")
            return int(raw)

        def _body(self) -> dict:
            n = self._content_length()
            if n > 100_000:
                raise ApiError(413, "Requête trop grande")
            raw = self.rfile.read(n) if n else b"{}"
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise ApiError(400, "JSON invalide")
            if not isinstance(data, dict):
                raise ApiError(400, "Objet JSON attendu")
            return data

        def _dispatch(self, method: str):
            if not self._host_ok():
                return self._send(403, {"error": "Hôte non autorisé"})
            url = urlparse(self.path)
            path, qs = url.path.rstrip("/") or "/", parse_qs(url.query)
            q = lambda k, d="": (qs.get(k) or [d])[0]
            from . import auth
            owner_session = self.server.owner_session
            port = self.server.server_port
            candidate = auth.cookie_value(self.headers, port)
            session_ok = auth.browser_valid(cfg, candidate, port)
            if path in ("/session/challenge", "/session/bootstrap"):
                # CLI d'un autre processus : challenge HMAC, jamais le maître.
                # Aucune autorisation CORS, aucun cookie ou contexte navigateur.
                if (url.query or not owner_session.master_matches(cfg)
                        or self.headers.get("Origin") is not None
                        or self.headers.get("Sec-Fetch-Site") is not None
                        or self.headers.get("Cookie") is not None):
                    return self._send(403, {"error": "Lien propriétaire refusé"})
                try:
                    if self._content_length() != 0:
                        raise ApiError(400, "Corps de connexion interdit")
                except ApiError as e:
                    return self._send(e.status, {"error": str(e)})
                if method == "GET" and path == "/session/challenge":
                    return self._send(200, {"challenge": owner_session.new_challenge()})
                authorization = self.headers.get_all("Authorization") or []
                match = (re.fullmatch(r"CommandHQ ([A-Za-z0-9_-]{43})\.([0-9a-f]{64})", authorization[0])
                         if len(authorization) == 1 else None)
                token = None
                if method == "POST" and path == "/session/bootstrap" and match:
                    try:
                        token = owner_session.issue_with_proof(cfg, *match.groups())
                    except (OSError, ValueError):
                        token = None
                if token is None:
                    return self._send(403, {"error": "Lien propriétaire refusé"})
                return self._send(200, {"token": token})
            if method == "GET" and path == "/" and "cle" in qs:
                # Bootstrap à usage unique ; la clé maîtresse n'est jamais acceptée ici.
                token = (owner_session.exchange_token(q("cle"))
                         if len(qs["cle"]) == 1 and owner_session.master_matches(cfg) else None)
                if token is None:
                    return self._send(403, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                self.send_response(303)
                vue = q("vue")                                             # vue à ouvrir (captures automatiques)
                self.send_header("Location", "/?vue=" + vue if vue in ("missions", "analyses", "prospects", "agents", "reglages-video") else "/")
                self.send_header("Set-Cookie", auth.set_cookie_header(port, token))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if method == "GET" and path in ("/", "/index.html") and not session_ok:
                return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
            if (method == "GET" and not path.startswith("/api")
                    and cfg.get("runtime", "selected_text_enabled", default=False) is True):
                if not session_ok:
                    return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                assets = {
                    "/": ("selected-text.html", "text/html"),
                    "/index.html": ("selected-text.html", "text/html"),
                    "/selected-text.js": ("selected-text.js", "application/javascript"),
                    "/selected-text.css": ("selected-text.css", "text/css"),
                }
                if path not in assets:
                    return self._send(403, {"error": "Page indisponible en mode individuel"})
                name, mime = assets[path]
                return self._send(200, (WEB_DIR / name).read_bytes(), mime + "; charset=utf-8",
                                  csp="default-src 'none'; script-src 'self'; style-src 'self'; "
                                      "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if method == "GET" and path in ("/module-finance", "/module-finance.html"):
                if not session_ok:
                    return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                return self._static("/module-finance.html")
            scoped_editor=path=="/studio/montage.html" and q("creative")=="1"
            if method == "GET" and (path in ("/studio-creative","/studio-creative.html") or scoped_editor):
                if not session_ok:
                    return self._send(401,auth.LOGIN_PAGE.encode(),"text/html; charset=utf-8")
                data=(WEB_DIR/("studio/montage.html" if scoped_editor else "studio-creative.html")).read_bytes()
                self.send_response(200)
                for k,v in (("Content-Type","text/html; charset=utf-8"),("Content-Length",str(len(data))),
                    ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
                    ("X-Frame-Options","DENY"),("Referrer-Policy","no-referrer"),
                    ("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; media-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")):
                    self.send_header(k,v)
                self.end_headers()
                self.wfile.write(data)
                return
            if method == "GET" and not path.startswith("/api"):
                # Contrôle de session à la frontière du serveur commun.
                # Le runtime P4 appelle _static après SON contrôle natif.
                # Refuser aussi les alias du fichier cockpit (segments . / ..).
                target = (WEB_DIR / (path.lstrip("/") or "index.html")).resolve()
                preview = WEB_DIR.resolve() / "react-preview"
                if (target == WEB_DIR.resolve() / "index.html" or target == preview
                        or preview in target.parents) and not session_ok:
                    return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                return self._static(path)
            if not session_ok:                                            # audit SEC-04 : clé secrète obligatoire
                return self._send(401, {"error": "Session absente ou expirée : rouvre le tableau de bord avec ton lien "
                                                 "d'accès (commande : python -m ai_studio lien)."})
            if method == "POST":
                origin = self.headers.get("Origin")
                if self.headers.get("X-AI-Studio") != "1":
                    return self._send(403, {"error": "En-tête X-AI-Studio manquant"})
                if origin is not None and origin != f"http://{self.headers.get('Host')}":
                    return self._send(403, {"error": "Origine refusée"})
                if (self.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
                    return self._send(403, {"error": "Requête d'un autre site refusée"})
                try:
                    self._content_length()  # avant les ports natifs, sans imposer leur limite de taille
                except ApiError as e:
                    self.close_connection = True
                    return self._send(e.status, {"error": str(e)})
            if method == "POST" and path == "/session/revoke":
                if self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                    return self._send(403, {"error": "Origine explicite requise"})
                if url.query or self._content_length() != 0:
                    return self._send(400, {"error": "Révocation sans corps requise"})
                if not owner_session.revoke(candidate):
                    return self._send(401, {"error": "Session expirée"})
                self.send_response(204)
                self.send_header("Set-Cookie", auth.set_cookie_header(port, "", expired=True))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            # Découverte minimale du transport Studio, après authentification.
            # Aucun accès DB, fournisseur, tâche ou réservation.
            if path == "/api/selected-text/transport":
                if cfg.get("runtime", "selected_text_enabled", default=False) is not True:
                    return self._send(404, {"error": "Mode individuel requis"})
                if (method != "GET" or url.query or self.headers.get("Transfer-Encoding") is not None
                        or (self.headers.get_all("Content-Length") or []) not in ([], ["0"])):
                    return self._send(400, {"error": "Découverte en lecture seule"})
                from .agents import ROLES
                return self._send(200, {"schema": 1, "mode": "selected_text",
                                        "agents": [{"id": role.name, "title": role.title}
                                                   for role in ROLES.values()]})
            # Mode de première utilisation : frontières locales explicites.
            # Placer le refus avant les ports natifs susceptibles d'avoir des effets.
            if cfg.get("runtime", "selected_text_enabled", default=False) is True:
                allowed_read = (path in ("/api/status", "/api/agents", "/api/tasks",
                                         "/api/queue", "/api/events", "/api/costs")
                                or re.fullmatch(r"/api/tasks/[0-9]+", path))
                allowed_write = (path == "/api/tasks"
                                 or re.fullmatch(r"/api/tasks/[0-9]+/execute-text", path))
                if not ((method == "GET" and allowed_read) or (method == "POST" and allowed_write)):
                    self.close_connection = True
                    return self._send(403, {"error": "Route indisponible en mode individuel"})
            from .module_witness import WitnessError
            from .multimedia.recovery_guard import assert_before_db_open
            from .multimedia.contracts import Conflict as CreativeConflict
            try:
                assert_before_db_open(cfg)
                if path == "/api/automation" or path.startswith("/api/automation/"):
                    # Adoption du port natif, pas du serveur autonome Automation.
                    from .automation.native_entry import http_hook
                    code, payload = http_hook(cfg, self, method, path, qs)
                    return self._send(code, payload)
                db = self._db()
            except CreativeConflict:
                return self._send(409, {"error":"creative_financial_recovery_required"})
            except WitnessError:
                return self._send(503, {"error": "Historique P2 incohérent : intervention propriétaire requise."})
            try:
                parts = path.split("/")[2:]          # /api/<a>/<b>
                # En démonstration isolée, le CRM du tableau de bord (/api/business/crm) reste la démo fictive.
                if path == "/api/business/demo" or (path in ("/api/business/crm", "/api/business/commercial", "/api/business/pipeline", "/api/business/support", "/api/business/marketing") and demo_path is not None):
                    if demo_path is None:
                        return self._send(503, {"error":"Démonstration indisponible : utiliser le lanceur local isolé."})
                    from .business.demo_api import dispatch
                    try:
                        self.connection.settimeout(30)
                        body = self._body() if method == "POST" else {}
                        action = body.get("action")
                        if isinstance(action,str) and action.startswith(("support_","marketing_")) and self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                            return self._send(403, {"error":"Origine exacte obligatoire pour les opérations commerciales sensibles fictives"})
                        with demo_lock:
                            return self._send(200, dispatch(demo_path,method,q("q"),body,cfg))
                    except ApiError as e:
                        return self._send(e.status, {"error":str(e)})
                    except (ValueError,TypeError):
                        return self._send(400, {"error":"Paramètres de démonstration refusés"})
                    except Exception as e:
                        incident = _incident(e, "business-demo")
                        return self._send(500, {"error":"Échec de la démonstration", "incident":incident})
                if parts[:1] == ["creative-demo"]:
                    if demo_path is None or creative_demo is not True:
                        return self._send(403, {"error":"Creative simulation réservée au lanceur local isolé"})
                    from .multimedia.demo_http import handle
                    with demo_lock:
                        return handle(self,cfg,db,method,parts[1:],qs)
                if parts[:1] == ["studio-edit"]:
                    # Ouvert sur la vraie base (décision du 05/12/2026) : store natif studio-arrangement,
                    # sauvegardé par la fenêtre de maintenance quotidienne (maintenance_native).
                    if method == "POST" and self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                        return self._send(403, {"error":"Origine exacte obligatoire"})
                    from .studio.api import handle
                    return handle(self,cfg,db,method,parts[1:],q)
                # Dans le profil fictif, les routes historiques capables de
                # contacter un fournisseur, lancer un moteur ou restaurer une
                # base ne sont pas activées. Les ports Creative restent soumis
                # à tous leurs contrôles et au veto de rendu.
                if demo_path is not None and method == "POST":
                    allowed = (parts in (["objectives"],["map"],["chat","threads"])
                        or parts[:1] == ["studio-creative"]
                        or (len(parts)==2 and parts[0] in ("objectives","approvals") and parts[1].isdigit())
                        or (len(parts)==3 and parts[0]=="missions" and parts[1] in ("objectif","commande") and parts[2].isdigit()))
                    if not allowed:
                        return self._send(403, {"error":"Effet non disponible en démonstration isolée"})
                if demo_path is not None and method=="GET" and parts==["video","voices"]:
                    return self._send(403, {"error":"Consultation fournisseur désactivée en démonstration"})
                if method == "GET":
                    for route in GET_ROUTES:
                        args = route.match(parts)
                        if args is None:
                            continue
                        out = route.handler(cfg, db, q, *args)
                        if route.kind == "preview":
                            return self._preview(*out)
                        if route.kind == "download":
                            return self._download(*out)
                        return self._send(200, out)
                elif method == "POST":
                    if parts[:1] == ["creative"]:
                        from .multimedia.owner_http import handle
                        return handle(self,cfg,db,parts)
                    if path == "/api/studio-creative/draft":
                        from .studio.creative_api import save
                        return save(self,cfg,db)
                    if len(parts)==2 and parts[0]=="studio-creative" and parts[1] in (
                            "inspect","authorize","transfer","revoke","reconcile","preview","preview-range","recover-consent","history","editor-context"):
                        from .studio.creative_api import owner
                        return owner(self,cfg,db,parts[1])
                    body = self._body()
                    for route in POST_ROUTES:
                        args = route.match(parts)
                        if args is None or not route.enabled(cfg):
                            continue
                        if route.exact_origin and self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                            raise ApiError(403, "Origine explicite requise")
                        return self._send(200, route.handler(cfg, db, body, *args, demo_path=demo_path))
                return self._send(404, {"error": "Route inconnue"})
            except ApiError as e:
                return self._send(e.status, {"error": str(e)})
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True
                return
            except Exception as e:  # ne jamais faire tomber le serveur
                # N'utiliser que des familles connues ; ni ID, ni paramètres,
                # ni segments arbitraires issus d'une URL dans les journaux.
                family = parts[0] if parts and parts[0] in {
                    "status", "agents", "tasks", "events", "approvals", "studio",
                    "studio-edit", "studio-creative", "creative", "creative-demo",
                    "objectives", "chat", "business", "settings", "files",
                    "download", "file", "module-finance", "video", "map",
                    "sales", "missions", "library", "insights", "report",
                    "costs", "inbox", "integrations", "maintenance", "prospects",
                    "activities", "agent-rules", "queue"
                } else "autre"
                incident = _incident(e, "dispatch:" + family)
                return self._send(500, {"error": "Erreur interne du serveur.", "incident": incident})
            finally:
                db.conn.close()

        def _static(self, path: str):
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            p = (WEB_DIR / name).resolve()
            if WEB_DIR.resolve() not in p.parents or not p.is_file():
                return self._send(404, {"error": "Introuvable"})
            ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml", "application/json"):
                ctype += "; charset=utf-8"
            data = p.read_bytes()
            csp = None
            if p == WEB_DIR.resolve() / "index.html":
                try:
                    csp = _dashboard_csp(data)
                except ApiError as e:
                    return self._send(e.status, {"error": str(e)})
            elif WEB_DIR.resolve() / "react-preview" in p.parents:
                # Aperçu React : ressources compilées locales uniquement, aucun script inline.
                csp = ("default-src 'none'; script-src 'self'; style-src 'self'; "
                       "connect-src 'self'; img-src 'self'; media-src 'self'; font-src 'self'; "
                       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            # Revalidation de la politique même lors d'une réponse 304.
            etag = '"%s"' % hashlib.sha1(data + (csp or "").encode("ascii")).hexdigest()[:20]
            if etag in (self.headers.get("If-None-Match") or ""):
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                if csp:
                    self.send_header("Content-Security-Policy", csp)
                self.end_headers()
                return
            if len(data) > 20_000 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
                data, gz = _gzip_cached(p, data), True       # la carte (≈ 740 Ko) tombe à ≈ 120 Ko
            else:
                gz = False
            return self._send(200, data, ctype, gzipped=gz, etag=etag, csp=csp)

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

    return Handler


_GZ: dict = {}


def _gzip_cached(path: Path, data: bytes) -> bytes:
    import gzip
    key = (str(path), path.stat().st_mtime)
    if key not in _GZ:
        _GZ[key] = gzip.compress(data, 6)
    return _GZ[key]


class _GuardedServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, Exception):
            _incident(exc, "connexion")

    _maintenance_handle = None
    _execution_mode_handle = None
    _business_demo = None
    owner_session = None
    owner_cfg = None

    def server_close(self):
        try:
            from .studio.native_monitor import close_server
            close_server(self)
        finally:
            self._close_guarded_server()

    def _close_guarded_server(self):
        try:
            if self.owner_session is not None:
                from .auth import stop_session
                stop_session(self.owner_cfg, self.owner_session)
                self.owner_session = None
            super().server_close()
        finally:
            try:
                if self._maintenance_handle is not None:
                    self._maintenance_handle.close()
                    self._maintenance_handle = None
            finally:
                try:
                    if self._business_demo is not None:
                        self._business_demo.cleanup()
                        self._business_demo = None
                finally:
                    if self._execution_mode_handle is not None:
                        self._execution_mode_handle.close()
                        self._execution_mode_handle = None


def make_server(cfg, port: int = 8765, *, demo_mode=False, creative_demo=False) -> ThreadingHTTPServer:
    from .process_lock import acquire, execution_mode_gate
    individual = cfg.get("runtime", "selected_text_enabled", default=False) is True
    if type(demo_mode) is not bool or type(creative_demo) is not bool or (creative_demo and not demo_mode):
        raise ValueError("Mode de démonstration explicite requis")
    if individual and demo_mode:
        raise ValueError("Mode individuel incompatible avec la démonstration")
    handle = acquire(cfg.db_path)
    mode_handle = None
    temporary = None
    try:
        mode_handle = execution_mode_gate(cfg.db_path, individual=individual)
        if demo_mode:
            from tempfile import TemporaryDirectory
            # Full local recipe owns a fresh private root (native DACL on Windows).
            # Keep its disposable business store inside that boundary, outside data/.
            temporary = TemporaryDirectory(prefix="command-hq-sales-demo-",
                                           dir=cfg.root if creative_demo else None)
        demo_path = Path(temporary.name)/"demo.sqlite" if temporary is not None else None
        if demo_path is not None:
            # La branche Business installe le registre d'opposition lors de
            # DB.__init__. Ici, R09/P2 restent inchangés sur la base commune :
            # appliquer la même installation native uniquement au store neuf
            # et temporaire du serveur de démonstration.
            from .business.suppression import install
            demo_db = DB(demo_path)
            try:
                demo_db.conn.execute("BEGIN IMMEDIATE")
                install(demo_db.conn)
                demo_db.conn.commit()
            except BaseException:
                demo_db.conn.rollback()
                raise
            finally:
                demo_db.conn.close()
            if creative_demo:
                # Opt-in du véritable lanceur, uniquement le store temporaire.
                from .business.demo_api import seed_local_legacy_pipeline, seed_local_marketing
                seed_local_legacy_pipeline(demo_path)
                seed_local_marketing(demo_path)
        srv = _GuardedServer(("127.0.0.1", port), make_handler(cfg, demo_path, creative_demo=creative_demo))
        try:
            from .auth import start_session
            srv.owner_cfg = cfg
            srv.owner_session = start_session(cfg, srv.server_port)
            if individual:
                from .orchestrator import Studio
                recovery_db = DB(cfg.db_path)
                try:
                    Studio(cfg, recovery_db, None).recover()
                finally:
                    recovery_db.conn.close()
        except BaseException:
            srv.server_close()
            raise
    except BaseException:
        handle.close()
        if mode_handle is not None:
            mode_handle.close()
        if temporary is not None:
            temporary.cleanup()
        raise
    srv._maintenance_handle = handle
    srv._execution_mode_handle = mode_handle
    srv._business_demo = temporary
    # Garder les verrous jusqu'à la fin des requêtes individuelles acceptées.
    srv.daemon_threads = not individual
    return srv


def serve_in_thread(cfg, port: int = 8765, *, demo_mode=False) -> ThreadingHTTPServer:
    srv = make_server(cfg, port, demo_mode=demo_mode)
    threading.Thread(target=srv.serve_forever, name="ai-studio-http", daemon=True).start()
    return srv
