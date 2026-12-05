"""Adaptation de Session Distribution (6af61d2a) au profil commun.
Bootstrap unique 120 s, jeton distinct 8 h, rotation, révocation, cookie par
port. La clé historique reste une preuve native locale et signe les reçus ;
elle ne constitue jamais une session HTTP.
"""
from __future__ import annotations

import hmac
import os
import secrets
import tempfile
import threading
import time
import base64
import hashlib
from pathlib import Path

COOKIE = "studio_session"
MAX_AGE = 8 * 3600
BOOTSTRAP_AGE = 120


def key_path(cfg) -> Path:
    return Path(cfg.data_dir) / "cle-tableau-de-bord.txt"


def _read_key(path: Path) -> str:
    key = path.read_text(encoding="utf-8").strip()
    if len(key) < 32 or not key.isascii() or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in key):
        # Preserve existing data; a damaged key requires explicit owner recovery.
        raise OSError("Clé locale invalide : récupération propriétaire requise.")
    return key


def get_key(cfg) -> str:
    """Publish a complete first key atomically, without ever replacing another."""
    p = key_path(cfg)
    try:
        return _read_key(p)
    except FileNotFoundError:
        pass
    p.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(32)
    fd, name = tempfile.mkstemp(prefix=".session-init-", dir=p.parent)
    staged = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key + "\n")
            f.flush()
            os.fsync(f.fileno())
        try:
            # Same directory: atomic no-replace publication on NTFS/POSIX.
            # No reader can observe an empty or partially written key.
            os.link(staged, p)
        except FileExistsError:
            pass  # Another process won; all callers read the winner.
        return _read_key(p)
    finally:
        staged.unlink(missing_ok=True)


def _matches(expected, candidate):
    return (isinstance(expected, str) and isinstance(candidate, str)
            and candidate.isascii() and hmac.compare_digest(expected, candidate))


class Session:
    """Contrat natif Distribution adapté au serveur du profil."""
    def __init__(self, port, master_digest):
        self.port = port
        self.master_digest = master_digest
        self.challenge = None
        self.challenge_until = 0
        self.bootstrap = None
        self.bootstrap_until = 0
        self.token = None
        self.expiry = 0
        self.closed = False
        self.lock = threading.Lock()

    def master_matches(self, cfg):
        try:
            current = hashlib.sha256(_read_key(key_path(cfg)).encode("ascii")).digest()
            return hmac.compare_digest(self.master_digest, current)
        except (OSError, UnicodeError):
            return False

    def _issue(self):
        self.challenge = None
        self.challenge_until = 0
        self.bootstrap = secrets.token_urlsafe(32)
        self.bootstrap_until = time.monotonic() + BOOTSTRAP_AGE
        return self.bootstrap

    def reissue(self):
        with self.lock:
            if self.closed:
                raise OSError("Serveur local arrêté")
            return self._issue()

    def new_challenge(self):
        with self.lock:
            if self.closed:
                raise OSError("Serveur local arrêté")
            self.challenge = secrets.token_urlsafe(32)
            self.challenge_until = time.monotonic() + BOOTSTRAP_AGE
            return self.challenge

    def issue_with_proof(self, cfg, nonce, proof):
        with self.lock:
            if (self.closed or not self.master_matches(cfg)
                    or time.monotonic() >= self.challenge_until
                    or not _matches(self.challenge, nonce)
                    or not _matches(bootstrap_proof(cfg, self.port, nonce), proof)):
                return None
            return self._issue()

    def exchange_token(self, candidate):
        with self.lock:
            if (self.closed or time.monotonic() >= self.bootstrap_until
                    or not _matches(self.bootstrap, candidate)):
                return None
            self.bootstrap = None
            self.bootstrap_until = 0
            self.token = secrets.token_urlsafe(32)
            self.expiry = time.monotonic() + MAX_AGE
            return self.token

    def _valid(self, candidate):
        return (not self.closed and time.monotonic() < self.expiry
                and _matches(self.token, candidate))

    def valid(self, candidate):
        with self.lock:
            return self._valid(candidate)

    def revoke(self, candidate):
        with self.lock:
            if not self._valid(candidate):
                return False
            self.challenge = self.bootstrap = self.token = None
            self.challenge_until = self.bootstrap_until = self.expiry = 0
            return True

    def close(self):
        with self.lock:
            self.closed = True
            self.challenge = self.bootstrap = self.token = None
            self.challenge_until = self.bootstrap_until = self.expiry = 0

    def matches_credential_bytes(self, key):
        encoded = base64.urlsafe_b64encode(key).decode("ascii").rstrip("=")
        with self.lock:
            return any(_matches(value, encoded) for value in (self.bootstrap, self.token))


_sessions = {}
_registry_lock = threading.Lock()


def _profile(cfg):
    return key_path(cfg).resolve()


def start_session(cfg, port):
    profile = _profile(cfg)
    with _registry_lock:
        if profile in _sessions:
            raise OSError("Session propriétaire déjà enregistrée")
        session = Session(port, hashlib.sha256(get_key(cfg).encode("ascii")).digest())
        _sessions[profile] = session
        return session


def stop_session(cfg, session):
    session.close()
    with _registry_lock:
        profile = _profile(cfg)
        if _sessions.get(profile) is session:
            del _sessions[profile]


def _session(cfg):
    with _registry_lock:
        return _sessions.get(_profile(cfg))


def local_valid(cfg, candidate):
    """Preuve native locale uniquement ; jamais l'entrée cookie."""
    if not isinstance(candidate, str) or not candidate:
        return False
    try:
        return _matches(get_key(cfg), candidate)
    except (OSError, UnicodeError):
        return False


def browser_valid(cfg, candidate, port=None):
    session = _session(cfg)
    return bool(session and (port is None or session.port == port)
                and session.valid(candidate) and session.master_matches(cfg))


def valid(cfg, candidate: str | None) -> bool:
    """Contrat des opérations natives et des ports déjà authentifiés.
    À la frontière HTTP, browser_valid est obligatoire sans fallback.
    """
    return browser_valid(cfg, candidate) or local_valid(cfg, candidate)


def credential_bytes(cfg, key):
    """Veto cryptographique sur la clé maîtresse et les secrets actifs."""
    master = get_key(cfg)
    master_bytes = base64.urlsafe_b64decode(master + "=" * (-len(master) % 4))
    session = _session(cfg)
    return hmac.compare_digest(master_bytes, key) or bool(
        session and session.matches_credential_bytes(key))


def cookie_name(port):
    return f"{COOKIE}_{int(port)}"


def cookie_value(headers, port=None) -> str | None:
    from http.cookies import CookieError, SimpleCookie
    if port is None:
        try:
            port = int((headers.get("Host") or "").rsplit(":", 1)[1])
        except (IndexError, ValueError):
            return None
    raw = headers.get("Cookie") or ""
    try:
        cookies = SimpleCookie(raw)
    except CookieError:
        return None
    name = cookie_name(port)
    return cookies[name].value if name in cookies else None


def set_cookie_header(port, token, *, expired=False):
    age = 0 if expired else MAX_AGE
    return f"{cookie_name(port)}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={age}"


def bootstrap_proof(cfg, port, nonce):
    # Le maître n'est transmis à aucun processus, même sur loopback.
    message = f"commandhq-bootstrap-v1:{int(port)}:{nonce}".encode("ascii")
    return hmac.new(_read_key(key_path(cfg)).encode("ascii"), message, "sha256").hexdigest()


def _token_shape(value):
    return (isinstance(value, str) and len(value) == 43 and value.isascii()
            and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in value))


def login_url(cfg, base: str) -> str:
    """Lien court, émis en mémoire ou par le CLI vers le serveur loopback.
    Le secret maître n'entre jamais dans l'URL ni dans le navigateur.
    """
    from urllib.parse import urlsplit
    import http.client
    import json
    url = urlsplit(base)
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost")
            or url.username is not None or url.password is not None
            or url.path not in ("", "/") or url.query or url.fragment or not url.port):
        raise ValueError("Adresse locale explicite requise")
    session = _session(cfg)
    if session is not None:
        if session.port != url.port or not session.master_matches(cfg):
            raise OSError("Port ou clé propriétaire divergent : redémarrage requis")
        token = session.reissue()
    else:
        conn = http.client.HTTPConnection("127.0.0.1", url.port, timeout=5)
        try:
            conn.request("GET", "/session/challenge")
            response = conn.getresponse()
            data = response.read(1024)
            if response.status != 200:
                raise OSError("Challenge refusé")
            nonce = json.loads(data)["challenge"]
            if not _token_shape(nonce):
                raise OSError("Challenge invalide")
            proof = bootstrap_proof(cfg, url.port, nonce)
            conn.request("POST", "/session/bootstrap", body=b"",
                         headers={"Authorization": f"CommandHQ {nonce}.{proof}"})
            response = conn.getresponse()
            data = response.read(1024)
            if response.status != 200:
                raise OSError("Lien propriétaire refusé")
            token = json.loads(data)["token"]
            if not _token_shape(token):
                raise OSError("Réponse de connexion invalide")
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            raise OSError("Démarre le serveur local du profil avant de demander un lien.") from None
        finally:
            conn.close()
    return f"{base.rstrip('/')}/?cle={token}"


LOGIN_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>AI Enterprise Studio — accès</title>
<style>body{font-family:system-ui,sans-serif;background:#0B1029;color:#EEF1FF;display:grid;place-items:center;min-height:100vh;margin:0}
main{max-width:560px;padding:28px;border:1px solid rgba(165,180,252,.35);border-radius:16px;background:rgba(255,255,255,.04)}
code{background:rgba(255,255,255,.08);padding:2px 6px;border-radius:6px}</style></head><body><main>
<h1>Accès protégé</h1>
<p>Le tableau de bord s'ouvre avec ton lien d'accès personnel, ouvert automatiquement au démarrage du moteur.</p>
<p>Pour obtenir un nouveau lien à usage unique (valable deux minutes) : <code>python -m ai_studio lien</code>, serveur local démarré.</p>
<p>La session expire après huit heures ; ouvrir un nouveau lien révoque la session précédente. L'arrêt du serveur invalide toute session.</p>
</main></body></html>"""
