"""Lecture locale de PDF via pdftotext (Poppler), sans OCR, réseau ni modèle.

L'analyse géométrique porte sur le texte extrait, pas sur les pixels ou les images.
Elle ne certifie pas l'absence de chevauchements ni le rendu visuel.
"""
from __future__ import annotations

import collections
import math
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path


class PdfReadError(RuntimeError):
    pass


def available():
    return bool(shutil.which("pdftotext"))


def _extract(path, first, last, mode):
    path = Path(path).resolve()
    exe = shutil.which("pdftotext")
    if not exe:
        raise PdfReadError("Lecture PDF indisponible : pdftotext (Poppler) introuvable dans PATH.")
    if not path.is_file() or path.suffix.lower() != ".pdf" or not 0 < path.stat().st_size <= 20 * 1024 * 1024:
        raise PdfReadError("PDF absent, format incorrect, vide ou supérieur à 20 Mo.")
    if not 1 <= first <= last <= 1000 or last - first >= 30:
        raise PdfReadError("Plage PDF invalide (30 pages au maximum par extraction).")
    # Arguments fixes, chemin validé par le port _safe_path, pas de shell.
    try:
        proc = subprocess.run([exe, "-f", str(first), "-l", str(last), "-enc", "UTF-8", mode, str(path), "-"],
                              capture_output=True, timeout=30, check=False,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PdfReadError("Extraction PDF locale impossible ou délai dépassé.") from exc
    if proc.returncode:
        raise PdfReadError("Extraction PDF refusée : PDF illisible, chiffré ou page inexistante.")
    if len(proc.stdout) > 2_000_000:
        raise PdfReadError("Résultat PDF trop volumineux : réduire la plage de pages.")
    return proc.stdout


def text_pages(path, first=1, last=30):
    raw = _extract(path, first, last, "-layout").decode("utf-8", "replace")
    pages = raw.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


def read_text(path, offset=0):
    pages = text_pages(path)
    text = "\n\n".join(f"--- Page {i} ---\n{p.strip()}" for i, p in enumerate(pages, 1))
    if not any(p.strip() for p in pages):
        raise PdfReadError("Aucun texte extrait : PDF image ou texte non extractible (pas d'OCR).")
    offset = max(0, int(offset or 0))
    part = text[offset:offset+10800]
    if offset + 10800 < len(text):
        part += f"\n[Suite : read_file avec offset={offset+10800}]"
    return "PDF : texte extrait localement, 30 premières pages au maximum. Pour une page précise : inspect_pdf.\n" + part


def inspect(path, first=1, last=1):
    if not 1 <= first <= last <= 1000 or last - first >= 5:
        raise PdfReadError("Choisis 1 à 5 pages consécutives.")
    pages = text_pages(path, first, last)
    try:
        raw = _extract(path, first, last, "-bbox-layout")
    except PdfReadError:
        # Certaines versions Windows de pdftotext ne proposent que -bbox.
        # Même format page/word pour les coordonnées, sans blocs de mise en page.
        raw = _extract(path, first, last, "-bbox")
    if b"<!ENTITY" in raw.upper():
        raise PdfReadError("Sortie géométrique PDF inattendue.")
    try:
        root = ET.fromstring(raw)
        geometries = root.findall(".//{*}page")
        result = []
        for i, pg in enumerate(geometries, first):
            width, height = float(pg.attrib["width"]), float(pg.attrib["height"])
            if not all(math.isfinite(v) and v > 0 for v in (width, height)):
                raise ValueError("dimensions invalides")
            words = pg.findall(".//{*}word")
            edge = outside = 0
            for w in words:
                x0, y0, x1, y1 = [float(w.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax")]
                if not all(math.isfinite(v) for v in (x0,y0,x1,y1)):
                    raise ValueError("coordonnées invalides")
                if min(x0, y0) < -1 or x1 > width + 1 or y1 > height + 1:
                    outside += 1
                elif min(x0, y0, width - x1, height - y1) < 12:
                    edge += 1
            result.append(f"Page {i} : {width:.0f} × {height:.0f} pt ; {len(words)} mots repérés ; "
                          f"{outside} hors page ; {edge} près du bord (<12 pt)."
                          + (" Aucun texte repéré." if not words else ""))
    except (ET.ParseError, KeyError, ValueError, OverflowError) as exc:
        raise PdfReadError("Coordonnées de page indisponibles ou invalides.") from exc
    if not result:
        raise PdfReadError("Aucune page repérée.")
    text = "\n".join(result) + "\nContrôle géométrique indicatif du texte, pas une revue visuelle des pixels.\n\n"
    text += "\n\n".join(f"--- Page {i} ---\n{p.strip()}" for i, p in enumerate(pages, first))
    if len(text) > 11000:
        text = text[:10800] + "\n[Extrait tronqué : demander moins de pages.]"
    return text


def _tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u00ad", "")
    return collections.Counter(re.findall(r"\w+", text))


def compare_source(path, html_text, page_count):
    """Couverture approximative du texte HTML par le PDF, hors ordre et présentation."""
    if not available():
        return None, "Comparaison texte HTML/PDF indisponible : installer Poppler (pdftotext)."
    if not 1 <= page_count <= 30:
        return None, "Comparaison intégrale non réalisée : nombre de pages hors limite 1–30."
    from .quality import _parse
    source = _tokens(" ".join(_parse(html_text).text))
    try:
        pages = text_pages(path, 1, page_count)
    except PdfReadError as exc:
        return False, str(exc)
    if len(pages) != page_count or any(not p.strip() for p in pages):
        return False, "Extraction PDF incomplète ou page sans texte repéré (document image possible)."
    actual = _tokens(" ".join(pages))
    if not source or not actual:
        return False, "Texte HTML ou PDF non exploitable."
    ratio = sum((source & actual).values()) / sum(source.values())
    msg = f"Couverture approximative du texte HTML dans le PDF : {ratio:.1%} (mots, sans ordre ; titre, coupures et ligatures peuvent différer)."
    # Écart massif seulement : les titres, le CSS et les césures peuvent introduire
    # de petites différences légitimes. Jamais une preuve d'identité intégrale.
    return ratio >= .80, msg
