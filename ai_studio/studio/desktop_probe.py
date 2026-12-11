"""08F.1 : diagnostic des moteurs web et règles du prototype desktop."""
import importlib.util
import re
from urllib.parse import urlsplit


def module_available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, OSError):
        return False


def capabilities():
    modules={name:module_available(name) for name in (
        "PySide6.QtWidgets","PySide6.QtQuick","PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineCore","PySide6.QtWebView","mlt7")}
    return {"schema":1,"modules":modules,
            "webengine_candidate":modules["PySide6.QtWebEngineWidgets"] and modules["PySide6.QtWebEngineCore"],
            "native_candidate":modules["PySide6.QtWidgets"],
            "scope":"import specs only; rendering and plugins not verified"}


def origin(port):
    if type(port) is not int or not 1<=port<=65535:
        raise ValueError("Port local invalide")
    return f"http://127.0.0.1:{port}"


def local_url(url,port):
    """Pas de domaine externe, alias localhost, port différent ou identifiants URL."""
    try:
        u=urlsplit(url)
        return (u.scheme=="http" and u.netloc==f"127.0.0.1:{port}" and
                bool(u.path.startswith("/")) and not any(ord(c)<32 for c in url))
    except (TypeError,ValueError):
        return False


def cookie_parts(session):
    """Réutilise exclusivement le cookie déjà validé par le transport propriétaire."""
    host=origin(session.port)
    name,sep,value=session._cookie.partition("=")
    if sep!="=" or name!=f"studio_session_{session.port}" or not re.fullmatch(r"[A-Za-z0-9_-]{43}",value):
        raise ValueError("Session locale invalide")
    return host,name,value
