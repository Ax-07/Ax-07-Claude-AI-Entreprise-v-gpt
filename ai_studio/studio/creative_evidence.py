"""Candidat local de conservation Creative, dans le coffre commun existant.

Pas de port HTTP/CLI, pas de clé persistée, pas de droit. Recettes fictives
uniquement avant validation du cycle de clés, de rétention et des effets.
Les ciphertexts orphelins sont conservés et bloquent, jamais effacés d'office.
"""
import base64
import hashlib
import json
import os
import stat
import tempfile
import uuid
from pathlib import Path

from .models import require, StudioError
from .security import checked, sync_dir
from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path
from ..multimedia.source_authorization import _json

DIRECTORY = "creative-review-v1"
MAGIC = b"CHQCR1"
WRAPPED_MAGIC = b"CHQCR2"
WRAP_BYTES = 40
MAX_CIPHER = 100000
MAX_TOTAL = 64 * 1024 * 1024


def _key(key, session, cfg=None):
    require(type(key) is bytes and len(key) == 32, "Clé distincte de conservation requise")
    try:
        session_bytes = base64.urlsafe_b64decode(session + "=" * (-len(session) % 4))
    except (ValueError, TypeError):
        raise StudioError("Session de conservation invalide") from None
    require(key != session_bytes, "Réutilisation de la session interdite")
    if cfg is not None:
        from ..auth import credential_bytes
        require(not credential_bytes(cfg, key), "Réutilisation d'une preuve propriétaire interdite")
    return key


def _private(path, *, directory=False, create=False):
    path = checked(path, "dir" if directory else "file")
    if create and not path.exists():
        if os.name == "nt":
            from ..distribution_acl import create_private_root
            create_private_root(path)
        else:
            path.mkdir(mode=0o700)
    checked(path, "dir" if directory else "file")
    info = path.lstat()
    if os.name == "nt":
        from ..distribution_acl import current_sid, verify_private
        verify_private(path, current_sid(), root=directory)
    else:
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                "Permissions privées de conservation requises")
    return path


def _root(cfg, *, create=False):
    from ..backup import _vault
    vault = _vault(cfg)
    root = vault / DIRECTORY
    if not create and not (root.exists() or root.is_symlink()):
        return None
    # Aucune chaîne de chemins fournie par le propriétaire ou une pièce.
    for p in (Path(cfg.root), Path(cfg.data_dir)):
        checked(p, "dir")
        st = p.lstat()
        if os.name != "nt":
            require(st.st_uid == os.getuid() and not st.st_mode & 0o022,
                    "Parent de conservation non privé en écriture")
    checked(vault, "dir")
    if create and not vault.exists():
        _private(vault, directory=True, create=True)
        sync_dir(vault.parent)
    require(vault.is_dir(), "Coffre commun absent")
    if os.name == "nt":
        from ..distribution_acl import current_sid, verify_private
        # Aucun changement d'ACL d'un coffre historique : s'il est ouvert,
        # refuser la nouvelle conservation plutôt que modifier les pièces.
        verify_private(vault, current_sid())
    else:
        st = vault.lstat()
        require(st.st_uid == os.getuid() and not st.st_mode & 0o022,
                "Coffre commun non privé en écriture")
    root = _private(root, directory=True, create=create)
    if create:
        sync_dir(vault)
    return root


def _relative(record):
    return DIRECTORY + "/" + record["id"] + ".enc"


def _envelope_format(raw):
    """Identification structurelle, jamais preuve d'authenticité ou de licence."""
    if raw.startswith(MAGIC) and len(raw)>=len(MAGIC)+12+16:
        return "aes256gcm-v1"
    if raw.startswith(WRAPPED_MAGIC) and len(raw)>=len(WRAPPED_MAGIC)+2*WRAP_BYTES+12+16:
        return "aes256gcm-kw-v2"
    raise StudioError("Enveloppe chiffrée invalide")


def _read(path):
    try:
        path = _private(path)
        with os.fdopen(os.open(path, OPEN_FLAGS), "rb") as stream:
            identity = descriptor_identity(stream.fileno())
            data = stream.read(MAX_CIPHER + 1)
            require(len(data) <= MAX_CIPHER and len(data) == identity[2]
                    and descriptor_identity(stream.fileno()) == identity,
                    "Pièce chiffrée modifiée")
            verify_path(path, identity)
        _private(path)
        _envelope_format(data)
        return data
    except (OSError, ImportError, ValueError) as exc:
        raise StudioError("Pièce chiffrée indisponible ou divergente") from None


def _aad(dossier, version, record):
    return b"CommandHQ:creative-evidence:v1\0" + _json({
        "dossier": dossier, "version": version, "id": record["id"],
        "retain_until": record["retain_until"], "format": record["format"]
    }).encode("utf-8")


def _aes(key):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(key)
    except (ImportError, OSError, ValueError) as exc:
        raise StudioError("Chiffrement authentifié indisponible") from None


def _keywrap():
    try:
        from cryptography.hazmat.primitives.keywrap import aes_key_wrap, aes_key_unwrap, InvalidUnwrap
        return aes_key_wrap, aes_key_unwrap, InvalidUnwrap
    except (ImportError, OSError):
        raise StudioError("Protection de clé indisponible") from None


def _header(record):
    return MAGIC if record["format"] == "aes256gcm-v1" else WRAPPED_MAGIC


def _cipher_matches(raw, record):
    return (raw.startswith(_header(record)) and len(raw) == record["size"]
            and hashlib.sha256(raw).hexdigest() == record["sha256"])


def _record_bytes(cfg, record):
    root = _root(cfg)
    require(root is not None, "Coffre de conservation absent")
    raw = _read(root / (record["id"] + ".enc"))
    require(_cipher_matches(raw, record), "Empreinte de pièce chiffrée divergente")
    return raw


def _unwrap(raw, key, *, use_recovery):
    _, unwrap, invalid = _keywrap()
    start = len(WRAPPED_MAGIC) + (WRAP_BYTES if use_recovery else 0)
    try:
        return unwrap(key, raw[start:start+WRAP_BYTES])
    except (invalid, ValueError):
        raise StudioError("Clé de protection divergente") from None


def require_fresh_keys(cfg, entries, *, old_key, new_key, new_recovery_key, session):
    """Refuser les anciennes clés, y compris dans les autres dossiers."""
    old_key = _key(old_key, session, cfg)
    new_key = _key(new_key, session, cfg)
    new_recovery_key = _key(new_recovery_key, session, cfg)
    require(len({old_key, new_key, new_recovery_key}) == 3, "Clés de rotation non distinctes")
    require_unused_keys(cfg,entries,keys=(new_key,new_recovery_key),session=session)


def require_unused_keys(cfg,entries,*,keys,session):
    """Aucune empreinte de secret persistée ; primitives réelles sur le coffre.
    Ce contrôle vise toutes les enveloppes du profil commun, pas des clés
    inconnues ou détenues sur un autre dispositif.
    """
    require(type(keys) is tuple and 1<=len(keys)<=2,"Clés de conservation invalides")
    keys=tuple(_key(key,session,cfg) for key in keys)
    require(len(set(keys))==len(keys),"Clés principale et de récupération distinctes requises")
    from cryptography.exceptions import InvalidTag
    _, unwrap, invalid = _keywrap()
    for entry in entries:
        if "retention" not in entry:
            continue
        record = entry["retention"]
        raw = _record_bytes(cfg, record)
        for candidate in keys:
            if record["format"] == "aes256gcm-kw-v2":
                for start in (len(WRAPPED_MAGIC), len(WRAPPED_MAGIC)+WRAP_BYTES):
                    try:
                        unwrap(candidate, raw[start:start+WRAP_BYTES])
                    except invalid:
                        continue
                    raise StudioError("Ancienne clé de protection réutilisée")
            else:
                start = len(MAGIC)
                # CHQCR1 ne comporte aucun identifiant de clé : seul un
                # véritable contrôle GCM permet de reconnaître une ancienne clé.
                try:
                    _aes(candidate).decrypt(raw[start:start+12], raw[start+12:],
                                            _aad(entry["dossier"], entry["version"], record))
                except InvalidTag:
                    continue
                raise StudioError("Ancienne clé de conservation réutilisée")


def publish(cfg, dossier, version, evidence, *, key, session, retain_until, used_bytes, recovery_key=None):
    """Appel interne sous réservation B8 ; publication sans écrasement."""
    key = _key(key, session, cfg)
    # Les originaux ont déjà passé _review_locked (limites, hash, identité).
    record = {"format": "aes256gcm-v1" if recovery_key is None else "aes256gcm-kw-v2",
              "id": uuid.uuid4().hex, "retain_until": retain_until}
    header = MAGIC
    data_key = key
    aad = _aad(dossier, version, record)
    if recovery_key is not None:
        recovery_key = _key(recovery_key, session, cfg)
        require(key != recovery_key, "Clés principale et de récupération distinctes requises")
        wrap, _, _ = _keywrap()
        # Une DEK indépendante par enveloppe, deux encapsulations AES-KW.
        data_key = os.urandom(32)
        header = WRAPPED_MAGIC + wrap(key, data_key) + wrap(recovery_key, data_key)
        aad += header
    clear = _json({aid: base64.b64encode(data).decode("ascii")
                   for aid, data in evidence.items()}).encode("ascii")
    nonce = os.urandom(12)
    cipher = header + nonce + _aes(data_key).encrypt(nonce, clear, aad)
    require(len(cipher) <= MAX_CIPHER and used_bytes + len(cipher) <= MAX_TOTAL,
            "Quota de conservation atteint")
    record.update(size=len(cipher), sha256=hashlib.sha256(cipher).hexdigest())
    try:
        root = _root(cfg, create=True)
        dest = root / (record["id"] + ".enc")
        fd, temp = tempfile.mkstemp(prefix=".creative-evidence-", dir=root)
        staged = Path(temp)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(cipher)
                stream.flush()
                os.fsync(stream.fileno())
            _private(staged)
            # Même publication sans remplacement que R07 et copie du témoin.
            os.link(staged, dest)
        finally:
            staged.unlink(missing_ok=True)
        sync_dir(root)
        require(_read(dest) == cipher, "Publication chiffrée divergente")
        return record
    except (OSError, ImportError, ValueError):
        # Un ciphertext déjà publié reste une preuve orpheline ; ne pas
        # l'effacer silencieusement et ne pas inscrire de reçu de succès.
        raise StudioError("Conservation chiffrée refusée") from None


def load(cfg, dossier, version, record, *, key, session, use_recovery=False):
    raw = _record_bytes(cfg, record)
    return _decrypt_verified(raw,dossier,version,record,key=key,session=session,use_recovery=use_recovery,cfg=cfg)


def _decrypt_verified(raw,dossier,version,record,*,key,session,use_recovery=False,cfg=None):
    """Primitives identiques pour le coffre et le diagnostic d'un bundle vérifié."""
    key = _key(key, session, cfg)
    require(type(use_recovery) is bool, "Choix de récupération invalide")
    require(_cipher_matches(raw,record),"Empreinte de pièce chiffrée divergente")
    aad = _aad(dossier, version, record)
    start = len(MAGIC)
    if record["format"] == "aes256gcm-kw-v2":
        key = _unwrap(raw, key, use_recovery=use_recovery)
        start = len(WRAPPED_MAGIC) + 2*WRAP_BYTES
        aad += raw[:start]
    else:
        require(not use_recovery, "Cette enveloppe historique n'a pas de clé de récupération")
    try:
        from cryptography.exceptions import InvalidTag
    except (ImportError, OSError):
        raise StudioError("Chiffrement authentifié indisponible") from None
    try:
        clear = _aes(key).decrypt(raw[start:start+12], raw[start+12:], aad)
        obj = json.loads(clear.decode("ascii"))
        require(type(obj) is dict and _json(obj).encode("ascii") == clear,
                "Enveloppe de pièces invalide")
        return {aid: base64.b64decode(value, validate=True) for aid, value in obj.items()}
    except (InvalidTag, ValueError, TypeError, UnicodeError, OSError):
        raise StudioError("Clé ou pièce chiffrée divergente") from None


def verify_live(cfg, expected):
    """Vérification structurelle et octets, sans déchiffrement ni autorité."""
    try:
        root = _root(cfg)
        if root is None:
            require(not expected, "Pièces chiffrées manquantes")
            return
        names = {p.name for p in root.iterdir()}
        require(names == {name.split("/", 1)[1] for name in expected},
                "Pièce chiffrée manquante ou orpheline")
        for name, record in expected.items():
            raw = _read(root / name.split("/", 1)[1])
            require(_cipher_matches(raw, record), "Pièce chiffrée divergente")
    except (OSError, ImportError):
        raise StudioError("Coffre chiffré indisponible") from None


def verify_inventory(inventory, expected):
    """Contrôle des ciphertexts du ZIP commun, pas des clés ni des licences."""
    actual = {name: digest for name, digest in inventory.items()
              if name == DIRECTORY or name.startswith(DIRECTORY + "/")}
    require(actual == {name: record["sha256"] for name, record in expected.items()},
            "Coffre chiffré du bundle divergent")


def packaged_crypto_self_test():
    """Pure recette de l'exécutable existant, aucun store, secret ou effet."""
    import cryptography
    from cryptography.hazmat.backends.openssl.backend import backend
    wrap, unwrap, invalid = _keywrap()
    primary, recovery, dek = (os.urandom(32) for _ in range(3))
    header = WRAPPED_MAGIC + wrap(primary, dek) + wrap(recovery, dek)
    nonce = os.urandom(12)
    clear = b"CommandHQ fictional crypto smoke"
    cipher = _aes(dek).encrypt(nonce, clear, header)
    for key, start in ((primary, len(WRAPPED_MAGIC)), (recovery, len(WRAPPED_MAGIC)+WRAP_BYTES)):
        require(_aes(unwrap(key, header[start:start+WRAP_BYTES])).decrypt(nonce, cipher, header) == clear,
                "Recette crypto empaquetée divergente")
    try:
        unwrap(primary, header[-WRAP_BYTES:])
    except invalid:
        pass
    else:
        raise StudioError("Clé de récupération non distincte")
    return {"creative_crypto": cryptography.__version__,
            "creative_openssl": backend.openssl_version_text()}
