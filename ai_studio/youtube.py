"""Publication sur YouTube (API YouTube Data v3), exécutée seulement après la validation du propriétaire.

Garanties :
- ce qui est envoyé est exactement la vidéo contrôlée et validée : empreinte SHA-256 revérifiée juste avant l'envoi ;
- coupure pendant l'envoi du fichier → état « incertain » (la vidéo existe peut-être déjà sur la chaîne) : jamais de
  renvoi automatique, le propriétaire vérifie dans YouTube Studio (même principe que les emails, audit FIN-03) ;
- la vidéo est déclarée « contenu synthétique » (voix de synthèse) et « non destinée aux enfants ».

Limite connue de Google : tant que le projet Google Cloud n'a pas passé l'audit de conformité de l'API YouTube, les
vidéos envoyées par l'API restent PRIVÉES. Le propriétaire les passe en public d'un clic dans YouTube Studio.

Connexion (une seule fois) : `python -m ai_studio youtube-connexion` ouvre la page d'autorisation de Google et enregistre
le jeton d'accès dans .env (YOUTUBE_REFRESH_TOKEN). Il faut auparavant YOUTUBE_CLIENT_ID et YOUTUBE_CLIENT_SECRET
(identifiants OAuth de type « Application de bureau » créés dans Google Cloud Console).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
ENV_KEYS = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")


class Uploader:
    """Petit client HTTP remplaçable dans les tests (aucun appel réseau dans la suite de tests)."""

    def request(self, method: str, url: str, data=None, headers: dict | None = None, timeout: int = 60):
        req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers.items()), r.read()


def access_token(http: Uploader, refresh_env: str = "YOUTUBE_REFRESH_TOKEN") -> str:
    form = urllib.parse.urlencode({"client_id": os.environ.get("YOUTUBE_CLIENT_ID", ""),
                                   "client_secret": os.environ.get("YOUTUBE_CLIENT_SECRET", ""),
                                   "refresh_token": os.environ.get(refresh_env, ""),
                                   "grant_type": "refresh_token"}).encode()
    try:
        _, _, body = http.request("POST", TOKEN_URL, form, {"content-type": "application/x-www-form-urlencoded"}, 30)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"connexion YouTube refusée ({e.code}) : relance `python -m ai_studio youtube-connexion`") from None
    tok = json.loads(body.decode("utf-8")).get("access_token")
    if not tok:
        raise RuntimeError("connexion YouTube : pas de jeton d'accès dans la réponse de Google")
    return tok


def metadata(payload: dict) -> dict:
    status = {"privacyStatus": payload.get("privacy", "private"), "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": True, "embeddable": True}
    if payload.get("publish_at") and status["privacyStatus"] == "private":
        status["publishAt"] = payload["publish_at"]           # publication programmée (exige une vidéo privée)
    snippet = {"title": payload["title"][:100], "description": payload.get("description", "")[:5000],
               "tags": payload.get("tags", [])[:30], "categoryId": str(payload.get("category_id") or "27")}
    if payload.get("language"):
        snippet["defaultLanguage"] = snippet["defaultAudioLanguage"] = payload["language"]
    return {"snippet": snippet, "status": status}


def upload(cfg, payload: dict, http: Uploader | None = None) -> str:
    from .approvals import Uncertain
    http = http or Uploader()
    p = Path(payload["file"])
    if not p.is_file():
        raise RuntimeError(f"vidéo introuvable : {p}. Rien n'a été envoyé.")
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != payload["sha256"]:          # relu en mémoire : c'est ce qui part
        raise RuntimeError("la vidéo a été modifiée depuis la validation. Rien n'a été envoyé.")
    token = access_token(http, payload.get("token_env") or "YOUTUBE_REFRESH_TOKEN")
    meta = json.dumps(metadata(payload)).encode("utf-8")
    # 1) ouverture de la session d'envoi : n'enregistre encore aucune vidéo (échec = rien n'a été fait)
    try:
        _, headers, _ = http.request("POST", UPLOAD_URL, meta, {
            "authorization": f"Bearer {token}", "content-type": "application/json; charset=UTF-8",
            "x-upload-content-length": str(len(data)), "x-upload-content-type": "video/mp4"}, 60)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"YouTube a refusé l'envoi ({e.code}) : {detail}") from None
    location = {k.lower(): v for k, v in headers.items()}.get("location")
    if not location:
        raise RuntimeError("YouTube n'a pas ouvert de session d'envoi. Rien n'a été envoyé.")
    # 2) envoi du fichier : à partir d'ici, une coupure laisse un doute (la vidéo existe peut-être)
    try:
        status, _, body = http.request("PUT", location, data, {"content-type": "video/mp4",
                                                                "content-length": str(len(data))}, 1800)
    except urllib.error.HTTPError as e:
        if e.code >= 500:
            raise Uncertain(f"YouTube {e.code} pendant l'envoi du fichier") from e
        raise RuntimeError(f"YouTube a refusé la vidéo ({e.code}) : {e.read().decode('utf-8', 'replace')[:400]}") from None
    except (urllib.error.URLError, OSError) as e:
        raise Uncertain(f"connexion perdue pendant l'envoi de la vidéo ({e})") from e
    try:
        vid = json.loads(body.decode("utf-8"))["id"]
    except (ValueError, KeyError):
        raise Uncertain("réponse de YouTube illisible après l'envoi") from None
    url = f"https://youtu.be/{vid}"
    payload["_result"] = {"id": vid, "url": url}
    privacy = {"private": "privée", "unlisted": "non répertoriée", "public": "publique"}.get(payload.get("privacy"), "privée")
    return (f"Vidéo envoyée sur YouTube : {url} (visibilité demandée : {privacy}). Si le projet Google n'a pas encore passé "
            "l'audit de l'API, YouTube la garde privée : passe-la en public dans YouTube Studio.")


# ---------------------------------------------------------------- connexion (une fois, par le propriétaire)
def authorization_url(client_id: str, redirect: str, state: str, challenge: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


def set_env_value(env_path: Path, key: str, value: str) -> None:
    """Écrit (ou remplace) CLE=valeur dans .env sans toucher aux autres lignes."""
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    out, done = [], False
    for ln in lines:
        if ln.split("=", 1)[0].strip() == key:
            out.append(f"{key}={value}"); done = True
        else:
            out.append(ln)
    if not done:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def connect(env_path: Path, token_env: str = "YOUTUBE_REFRESH_TOKEN", open_browser=None, echo=print) -> str:
    """Autorisation OAuth « application de bureau » avec retour sur 127.0.0.1 (PKCE). Enregistre le jeton dans .env."""
    import http.server
    import webbrowser
    cid, secret = os.environ.get("YOUTUBE_CLIENT_ID", ""), os.environ.get("YOUTUBE_CLIENT_SECRET", "")
    if not (cid and secret):
        return ("Il manque YOUTUBE_CLIENT_ID et YOUTUBE_CLIENT_SECRET dans .env (identifiants OAuth « Application de "
                "bureau » de Google Cloud Console, API YouTube Data v3 activée). Voir docs/VIDEO.md.")
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                got.update({k: v[0] for k, v in q.items()})
            ok = "code" in got
            self.send_response(200); self.send_header("content-type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(("<h2>Connexion YouTube " + ("réussie" if ok else "refusée") +
                              "</h2><p>Tu peux fermer cet onglet.</p>").encode("utf-8"))

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = authorization_url(cid, redirect, state, challenge)
    echo("Autorise l'application dans la page qui s'ouvre (choisis la chaîne YouTube de l'entreprise) :\n" + url)
    (open_browser or webbrowser.open)(url)
    import time
    deadline = time.time() + 300                   # 5 minutes pour autoriser
    srv.timeout = 5
    while "code" not in got and "error" not in got and time.time() < deadline:
        srv.handle_request()                       # ignore les requêtes étrangères (favicon…) : seul notre « state » compte
    srv.server_close()
    if "code" not in got:
        return f"Connexion annulée ou expirée ({got.get('error', 'aucune réponse')})."
    form = urllib.parse.urlencode({"code": got["code"], "client_id": cid, "client_secret": secret,
                                   "redirect_uri": redirect, "grant_type": "authorization_code",
                                   "code_verifier": verifier}).encode()
    _, _, body = Uploader().request("POST", TOKEN_URL, form, {"content-type": "application/x-www-form-urlencoded"}, 30)
    tok = json.loads(body.decode("utf-8")).get("refresh_token")
    if not tok:
        return "Google n'a pas renvoyé de jeton durable : retire l'accès de l'application dans ton compte Google et recommence."
    set_env_value(env_path, token_env, tok)
    os.environ[token_env] = tok
    return f"Chaîne connectée : jeton enregistré dans .env ({token_env}). Redémarre le moteur."
