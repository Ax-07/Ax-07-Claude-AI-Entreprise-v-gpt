"""Contrôles mécaniques des versions de PDF et des catalogues commerciaux."""
from __future__ import annotations
import hashlib
import json
import re
import unicodedata
from decimal import Decimal
from pathlib import Path
from .quality import _parse, check_document


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def record_pdf(db, base, source, source_bytes, dest):
    base, source, dest = base.resolve(), source.resolve(), dest.resolve()
    db.kv_set("pdf_origin:" + dest.relative_to(base).as_posix(),
              json.dumps({"source": source.relative_to(base).as_posix(),
                          "html_sha256": digest(source_bytes), "pdf_sha256": digest(dest.read_bytes())}))


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


INTERNAL = re.compile(r"strictement interne|non commercialisables?|ne pas transmettre à un prospect|"
                      r"prix estimatifs? soumis à validation|offres? restent? (?:en attente|non validées?)|"
                      r"catalogue préparatoire|version de travail destinée", re.I)


def pdf_evidence(ctx, path, commercial=False):
    from .tools.core import _safe_path
    base = ctx.cfg.workspace.resolve()
    p = _safe_path(ctx, path)
    result = {"errors": [], "warnings": ["Rendu visuel, contenu, pagination réelle et conformité juridique non certifiés."], "info": []}
    if not p.is_file():
        result["errors"].append("PDF introuvable")
        return result
    if not 1000 <= p.stat().st_size <= 50 * 1024 * 1024:
        result["errors"].append("Taille du PDF hors limites (1 Ko à 50 Mo)")
        return result
    raw_pdf = p.read_bytes()
    if not raw_pdf.startswith(b"%PDF-") or b"%%EOF" not in raw_pdf[-4096:]:
        result["errors"].append("En-tête ou fin PDF invalide")
    pages = len(re.findall(rb"/Type\s*/Page\b", raw_pdf))
    if not pages:
        result["errors"].append("Aucune page PDF repérée (contrôle structurel limité)")
    else:
        result["info"].append(f"PDF : {pages} page(s) repérée(s), {len(raw_pdf)} octets")
    if result["errors"]:
        return result
    raw = ctx.db.kv_get("pdf_origin:" + p.relative_to(base).as_posix())
    if not raw:
        result["warnings"].append("Origine HTML non attestée : ancien PDF ou import.")
        if commercial:
            result["errors"].append("Version PDF non attestée : régénérer sous un nouveau nom.")
        return result
    try:
        proof = json.loads(raw)
        source = _safe_path(ctx, proof["source"])
        if source.suffix.lower() not in (".html", ".htm") or source.stat().st_size > 200_000:
            raise ValueError("Source HTML invalide")
        html_bytes = source.read_bytes()
        if digest(html_bytes) != proof["html_sha256"] or digest(raw_pdf) != proof["pdf_sha256"]:
            result["errors"].append("HTML ou PDF modifié depuis la conversion : régénérer la version finale.")
            return result
        html = html_bytes.decode("utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        result["errors"].append("Source ou preuve de conversion inaccessible ou invalide.")
        return result
    result["info"].append("Empreintes du HTML source et du PDF conformes à la conversion enregistrée.")
    if commercial:
        body = normalize(" ".join(_parse(html).text))
        marker = INTERNAL.search(body)
        if marker:
            result["errors"].append("Catalogue encore marqué comme brouillon interne : " + marker[0])
        result["errors"].extend(check_document(source.name, html)["errors"])
        if not result["errors"]:
            from .pdf_reader import compare_source
            ok, msg = compare_source(p, html, pages)
            if ok is False:
                result["errors"].append(msg)
            else:
                result["warnings"].append(msg)
    return result


def catalogue_closure_errors(ctx, mission, paths):
    from .tools.core import _safe_path
    text = normalize(mission["text"])
    if not all(word in text for word in ("catalogue", "commercial", "pdf")):
        return []
    if not isinstance(paths, list) or not paths or len(paths) > 20 or not all(isinstance(p, str) for p in paths):
        return ["Indique le chemin du PDF final dans deliverables."]
    pdfs = [p for p in paths if Path(p).suffix.lower() == ".pdf"]
    if not pdfs:
        return ["Catalogue PDF final absent de deliverables."]
    errors, offers = [], {}
    for a in ctx.db.q("SELECT a.payload FROM approvals a JOIN tasks t ON t.id=a.task_id "
                      "WHERE t.objective_id=? AND a.action='offer' AND a.status='approved' ORDER BY a.id",
                      (mission["id"],)):
        data = json.loads(a[0])
        if isinstance(data.get("offer_id"), int):
            oid = data["offer_id"]
            offers[oid] = ctx.db.one("SELECT name,price_eur,status FROM offers WHERE id=?", (oid,))
    if "offre" in text and not offers:
        errors.append("Aucune offre approuvée rattachée à cette mission.")
    for p in pdfs:
        result = pdf_evidence(ctx, p, commercial=True)
        errors.extend(f"{p} : {e}" for e in result["errors"])
        if result["errors"]:
            continue
        pdf = _safe_path(ctx, p)
        proof = json.loads(ctx.db.kv_get("pdf_origin:" + pdf.relative_to(ctx.cfg.workspace.resolve()).as_posix()))
        if "juridique" in text or "juridiquement" in text:
            from .document_reviews import read
            review, error = read(ctx, ("objectif", mission["id"]), proof["source"])
            if error:
                errors.append(f"{p} : {error}")
            elif review["verdict"] not in ("favorable", "favorable_reserves"):
                errors.append(f"{p} : avis {review['verdict']} : {review['required_corrections']}")
        html = _safe_path(ctx, proof["source"]).read_text(encoding="utf-8")
        body = normalize(" ".join(_parse(html).text))
        prices = {Decimal(v.replace(",", ".")) for v in re.findall(r"(?<![\d.,])(\d+(?:[.,]\d{1,2})?)\s*€", body)}
        for oid, offer in offers.items():
            if not offer or offer["status"] != "active":
                errors.append(f"Offre #{oid} non active.")
            elif normalize(offer["name"]) not in body or Decimal(str(offer["price_eur"])) not in prices:
                errors.append(f"Offre #{oid} : nom ou prix actif absent du catalogue.")
    return errors
