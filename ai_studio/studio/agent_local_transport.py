"""Transport local du Studio 07G.4.2 : connexion et découverte en lecture seule.

Le propriétaire fournit le lien de bootstrap existant, non une clé API ni la
clé maîtresse. Aucun accès au profil, à SQLite, au fournisseur ou au réseau
externe. Pas de redirection automatique, proxy, tâche, ni réservation.
"""
from dataclasses import dataclass, field
import http.client
from http.cookies import SimpleCookie, CookieError
import json
import re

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


def connect(link):
    port, token = parse_link(link)
    status, headers, _ = _get(port, "/?cle=" + token)
    if status != 303 or headers.get_all("Location") != ["/"]:
        raise TransportError("Lien refusé, expiré ou déjà utilisé.")
    cookie = _cookie(port, headers)
    return LocalSession(port, cookie, _agents(port, cookie))
