"""Minimisation des journaux : ne jamais recopier les arguments/résultats d'outils."""
import os
import re

_SECRET_NAME = re.compile(r"(?:KEY|TOKEN|PASSWORD|SECRET|CREDENTIAL)(?:_|$)", re.I)
_PATTERNS = (
    re.compile(r"\b(?:sk[-_]|rk_(?:live|test)_|gh[pousr]_|github_pat_|AKIA|GOCSPX-)[A-Za-z0-9_-]{10,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/\-=]+", re.I),
    re.compile(r"(?i)(\b(?:api[_-]?key|password|token|secret|cle)\s*[=:]\s*)[^\s&,;]+"),
)
_EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")


def redact(message):
    """Filtre avant troncature ; protection complémentaire, non exhaustive."""
    text = str(message)
    values = {v for k, v in os.environ.items() if _SECRET_NAME.search(k) and v}
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, "[secret masqué]")
    for pattern in _PATTERNS:
        text = pattern.sub("[secret masqué]", text)
    return _EMAIL.sub("[email masqué]", text)


def tool_event(name, result, *, known_names, discussion=False):
    """Conserve les catégories historiques utilisées par audit.py, sans contenu libre."""
    name = name if isinstance(name, str) and name in known_names else "outil_inconnu"
    prefix = "[discussion] " if discussion else ""
    status = next((p for p in ("Refusé", "Erreur", "Livraison refusée", "Email non conforme")
                   if isinstance(result, str) and result.startswith(p)), "Résultat reçu")
    return f"{prefix}{name}() → {status}"
