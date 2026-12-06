"""Chiffrement des copies externes de sauvegarde (ADR-018, 06/12/2026).

Une copie externe (OneDrive, clé USB, disque réseau) contient les emails, devis et factures des clients :
elle part chiffrée. Le dossier de sauvegarde est d'abord archivé en zip dans le dossier local des
sauvegardes (jamais en clair sur la destination externe), puis chiffré par blocs.

Format `.aesbak` (version 1) :
- en-tête : MAGIC (8 octets) | sel (16) | log2 N scrypt (1) | r (1) | p (1) | préfixe de nonce (7) ;
- puis des blocs : longueur chiffrée (4 octets, gros-boutiste) | AES-256-GCM(bloc clair ≤ 1 Mio).
  Nonce = préfixe (7) | numéro de bloc (4) | drapeau de dernier bloc (1) ; données associées = en-tête.
  Un fichier tronqué, réordonné ou modifié est refusé (pas de dernier bloc, ou étiquette invalide).
- Clé : scrypt(phrase secrète, sel, N=2^15, r=8, p=1), 32 octets.

La phrase secrète vient de BACKUP_PASSPHRASE dans `.env` (12 caractères au moins). Sans elle, une copie
externe ne peut pas être relue : le propriétaire la garde aussi hors du PC (gestionnaire de mots de passe).
AES-GCM vient de `cryptography`, déjà requis par Creative ; la bibliothèque standard n'a pas de chiffrement.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import struct
import zipfile
from pathlib import Path, PurePosixPath

MAGIC = b"AIESBK1\n"
SUFFIX = ".aesbak"
CHUNK = 1024 * 1024
LOG_N, R, P = 15, 8, 1
HEADER = len(MAGIC) + 16 + 3 + 7
MIN_PASSPHRASE = 12


class CryptoError(Exception):
    pass


def passphrase() -> str:
    value = os.environ.get("BACKUP_PASSPHRASE", "")
    if not value:
        raise CryptoError("Phrase secrète absente : ajoute BACKUP_PASSPHRASE=… dans le fichier .env "
                          "(et garde-la aussi hors du PC).")
    if len(value) < MIN_PASSPHRASE:
        raise CryptoError(f"Phrase secrète trop courte : {MIN_PASSPHRASE} caractères au moins.")
    return value


def problem() -> str | None:
    """Raison pour laquelle une copie chiffrée est impossible, ou None."""
    try:
        import cryptography.hazmat.primitives.ciphers.aead  # noqa: F401
    except ImportError:
        return "Module cryptography absent : installe-le (pip install cryptography) pour chiffrer la copie externe."
    try:
        passphrase()
    except CryptoError as exc:
        return str(exc)
    return None


def _key(secret: str, salt: bytes, log_n: int, r: int, p: int) -> bytes:
    if not (10 <= log_n <= 20 and 1 <= r <= 32 and 1 <= p <= 4):
        raise CryptoError("Paramètres de dérivation invalides.")
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=1 << log_n, r=r, p=p,
                          maxmem=256 * 1024 * 1024, dklen=32)


def _nonce(prefix: bytes, index: int, last: bool) -> bytes:
    return prefix + struct.pack(">I", index) + (b"\x01" if last else b"\x00")


def encrypt_file(src: Path, dst: Path, secret: str) -> str:
    """Chiffre src vers dst. Rend le SHA-256 du clair, pour la vérification."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(7)
    header = MAGIC + salt + bytes([LOG_N, R, P]) + prefix
    aead = AESGCM(_key(secret, salt, LOG_N, R, P))
    digest = hashlib.sha256()
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(header)
        index, block = 0, fin.read(CHUNK)
        while True:
            following = fin.read(CHUNK)
            last = not following
            digest.update(block)
            sealed = aead.encrypt(_nonce(prefix, index, last), block, header)
            fout.write(struct.pack(">I", len(sealed)) + sealed)
            if last:
                break
            if index == 0xFFFFFFFF:
                raise CryptoError("Archive trop volumineuse.")
            index, block = index + 1, following
        fout.flush()
        os.fsync(fout.fileno())
    return digest.hexdigest()


def decrypt_file(src: Path, dst: Path | None, secret: str) -> str:
    """Déchiffre src (vers dst si donné) en vérifiant chaque bloc. Rend le SHA-256 du clair."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    digest = hashlib.sha256()
    with open(src, "rb") as fin:
        header = fin.read(HEADER)
        if len(header) != HEADER or not header.startswith(MAGIC):
            raise CryptoError("Ce fichier n'est pas une sauvegarde chiffrée reconnue.")
        salt = header[len(MAGIC):len(MAGIC) + 16]
        log_n, r, p = header[len(MAGIC) + 16:len(MAGIC) + 19]
        prefix = header[len(MAGIC) + 19:]
        aead = AESGCM(_key(secret, salt, log_n, r, p))
        out = open(dst, "wb") if dst else None
        try:
            index, done = 0, False
            while not done:
                size = fin.read(4)
                if len(size) != 4:
                    raise CryptoError("Sauvegarde chiffrée tronquée.")
                (length,) = struct.unpack(">I", size)
                if not 16 <= length <= CHUNK + 16:
                    raise CryptoError("Sauvegarde chiffrée corrompue.")
                sealed = fin.read(length)
                if len(sealed) != length:
                    raise CryptoError("Sauvegarde chiffrée tronquée.")
                for last in (False, True):
                    try:
                        block = aead.decrypt(_nonce(prefix, index, last), sealed, header)
                        done = last
                        break
                    except InvalidTag:
                        continue
                else:
                    raise CryptoError("Phrase secrète incorrecte ou sauvegarde modifiée.")
                digest.update(block)
                if out:
                    out.write(block)
                index += 1
            if fin.read(1):
                raise CryptoError("Données en trop après la fin de la sauvegarde chiffrée.")
        finally:
            if out:
                out.close()
    return digest.hexdigest()


def _zip_tree(folder: Path, zpath: Path) -> None:
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for path in sorted(folder.rglob("*")):
            if path.is_symlink():
                raise CryptoError(f"Lien dans la sauvegarde, refusé : {path.name}")
            rel = path.relative_to(folder).as_posix()
            if path.is_dir():
                z.writestr(rel + "/", b"")
            else:
                z.write(path, rel)


def encrypt_tree(folder: Path, target: Path, workdir: Path, secret: str) -> Path:
    """Archive et chiffre folder vers target (écriture puis renommage ; relu et vérifié avant publication).
    L'archive en clair temporaire reste dans workdir (disque local)."""
    workdir.mkdir(parents=True, exist_ok=True)
    zpath = workdir / (target.name + ".zip.en-cours")
    tmp = target.with_name(target.name + ".en-cours")
    try:
        _zip_tree(folder, zpath)
        target.parent.mkdir(parents=True, exist_ok=True)
        plain = encrypt_file(zpath, tmp, secret)
        if decrypt_file(tmp, None, secret) != plain:
            raise CryptoError("Copie chiffrée illisible après écriture.")
        os.replace(tmp, target)
    finally:
        zpath.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    return target


def decrypt_tree(src: Path, dest: Path, workdir: Path, secret: str) -> Path:
    """Déchiffre une copie `.aesbak` et l'extrait dans dest (qui ne doit pas exister)."""
    if dest.exists():
        raise CryptoError(f"{dest.name} existe déjà dans les sauvegardes locales.")
    workdir.mkdir(parents=True, exist_ok=True)
    zpath = workdir / (src.name + ".zip.en-cours")
    staging = dest.with_name(dest.name + ".dechiffrement.en-cours")   # ignoré des listes et de la rétention
    try:
        if staging.exists():
            raise CryptoError(f"Extraction précédente inachevée : supprime {staging}.")
        decrypt_file(src, zpath, secret)
        with zipfile.ZipFile(zpath) as z:
            for info in z.infolist():
                rel = PurePosixPath(info.filename)
                if rel.is_absolute() or ".." in rel.parts or (rel.parts and ":" in rel.parts[0]):
                    raise CryptoError("Chemin interdit dans l'archive.")
            try:
                z.extractall(staging)
            except BaseException:
                import shutil
                shutil.rmtree(staging, ignore_errors=True)
                raise
        os.replace(staging, dest)
    finally:
        zpath.unlink(missing_ok=True)
    return dest


def prune(root: Path, keep: int, pattern: str = "*" + SUFFIX) -> list[str]:
    """Garde les keep copies chiffrées les plus récentes (par nom, qui commence par la date)."""
    files = sorted(p for p in root.glob(pattern) if p.is_file() and not p.is_symlink())
    removed = []
    for p in files[:-keep]:
        p.unlink()
        removed.append(p.name)
    return removed
