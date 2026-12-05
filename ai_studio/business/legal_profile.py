"""Profil légal de la micro-entreprise : réglages modifiables et mentions des devis et factures.

Les réglages vivent dans config.json (`company.legal`, fichier local non versionné) et se modifient
depuis Paramètres. Ce module ne génère aucun document : il valide le profil, dit ce qui manque et
calcule les mentions à porter selon le régime de TVA et le type de client.

Références (vérifiées le 05/12/2026, entreprendre.service-public.gouv.fr F37370) :
- nom suivi ou précédé de « Entrepreneur individuel » ou « EI », adresse, SIREN/SIRET ;
- franchise en base : « TVA non applicable, art. L. 223 et s. du CIBS » (ancienne référence
  « art. 293 B du CGI » tolérée jusqu'au 31/12/2027) — modifiable, car les sources divergent ;
- client professionnel : pénalités de retard, indemnité forfaitaire de 40 €, escompte (« néant ») ;
- client particulier : possibilité de recourir à un médiateur de la consommation.
Ces mentions sont une aide, pas un conseil juridique : le propriétaire reste responsable de ses documents.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

VAT_MENTION = "TVA non applicable, art. L. 223 et s. du code des impositions sur les biens et services (CIBS)"
CLIENTELES = ("pro", "particuliers", "mixte")
DEFAULTS = {
    "name": "", "trade_name": "", "siret": "", "address": "", "email": "", "phone": "",
    "vat_exempt": True, "vat_mention": VAT_MENTION, "vat_number": "", "vat_rate_bps": 2000,
    "clientele": "", "payment_days": 30, "quote_validity_days": 30,
    "late_penalty": "Pénalités de retard : trois fois le taux d'intérêt légal.",
    "discount": "néant", "mediator": "", "mediator_url": "", "insurance": "", "cgv_url": "",
}
TEXT_LIMITS = {"name": 120, "trade_name": 120, "address": 300, "email": 254, "phone": 40,
               "vat_mention": 200, "vat_number": 20, "late_penalty": 300, "discount": 120,
               "mediator": 200, "mediator_url": 254, "insurance": 300, "cgv_url": 254}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}\Z")
URL = re.compile(r"https://[^\s]+\Z")
VAT_NUMBER = re.compile(r"FR[0-9A-Z]{2}[0-9]{9}\Z")


def current(cfg) -> dict:
    stored = cfg.get("company", "legal", default={}) or {}
    return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}


def _text(key, value):
    if not isinstance(value, str) or len(value) > TEXT_LIMITS[key] or any(ord(c) < 32 for c in value):
        raise ValueError(f"Champ « {key} » invalide")
    return value.strip()


def _integer(key, value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Champ « {key} » : nombre entre {low} et {high}")
    return value


def validate(changes) -> dict:
    """Valide des modifications partielles ; refuse tout champ inconnu."""
    if not isinstance(changes, dict) or not changes or set(changes) - set(DEFAULTS):
        raise ValueError("Champs du profil légal inconnus ou absents")
    out = {}
    for key, value in changes.items():
        if key == "vat_exempt":
            if type(value) is not bool:
                raise ValueError("Régime de TVA invalide")
            out[key] = value
        elif key == "clientele":
            if value not in ("",) + CLIENTELES:
                raise ValueError("Type de clientèle inconnu")
            out[key] = value
        elif key == "siret":
            digits = re.sub(r"[\s.]", "", value) if isinstance(value, str) else None
            if digits is None or (digits and not re.fullmatch(r"[0-9]{9}|[0-9]{14}", digits)):
                raise ValueError("SIREN (9 chiffres) ou SIRET (14 chiffres) attendu")
            out[key] = digits
        elif key == "vat_rate_bps":
            out[key] = _integer(key, value, 0, 10000)
        elif key in ("payment_days", "quote_validity_days"):
            out[key] = _integer(key, value, 0, 365)
        else:
            text = _text(key, value)
            if key == "email" and text and not EMAIL.fullmatch(text):
                raise ValueError("Email invalide")
            if key in ("mediator_url", "cgv_url") and text and not URL.fullmatch(text):
                raise ValueError("Adresse web en https:// attendue")
            if key == "vat_number" and text:
                text = text.replace(" ", "").upper()
                if not VAT_NUMBER.fullmatch(text):
                    raise ValueError("Numéro de TVA intracommunautaire français attendu (FR + 11 caractères)")
            out[key] = text
    if out.get("payment_days", 0) > 60:
        raise ValueError("Délai de paiement : 60 jours au plus")
    return out


def missing(legal: dict) -> list[str]:
    """Ce qui manque pour émettre des devis et factures conformes (liste vide = prêt)."""
    gaps = []
    for key, label in (("name", "nom et prénom"), ("siret", "SIREN ou SIRET"), ("address", "adresse"),
                       ("email", "email de contact")):
        if not legal.get(key):
            gaps.append(label)
    if legal.get("clientele") not in CLIENTELES:
        gaps.append("type de clientèle (professionnels, particuliers ou les deux)")
    if legal.get("vat_exempt") is True and not legal.get("vat_mention"):
        gaps.append("mention de franchise de TVA")
    if legal.get("vat_exempt") is False and not legal.get("vat_number"):
        gaps.append("numéro de TVA intracommunautaire")
    if legal.get("clientele") in ("particuliers", "mixte") and not legal.get("mediator"):
        gaps.append("médiateur de la consommation (obligatoire avec des particuliers)")
    if legal.get("clientele") in ("pro", "mixte") and not legal.get("late_penalty"):
        gaps.append("pénalités de retard (clients professionnels)")
    return gaps


def mentions(legal: dict, *, document: str, client: str) -> list[str]:
    """Mentions à porter sur un devis ou une facture, pour un client « pro » ou « particulier »."""
    if document not in ("devis", "facture") or client not in ("pro", "particulier"):
        raise ValueError("Document ou type de client inconnu")
    gaps = missing(legal)
    if gaps:
        raise ValueError("Profil légal incomplet : " + ", ".join(gaps))
    if legal["clientele"] == "pro" and client == "particulier" or legal["clientele"] == "particuliers" and client == "pro":
        raise ValueError("Type de client hors de la clientèle déclarée dans les Paramètres")
    seller = legal["name"] + " EI" + (f" — {legal['trade_name']}" if legal["trade_name"] else "")
    ident = ("SIRET" if len(legal["siret"]) == 14 else "SIREN") + " : " + legal["siret"]
    out = [seller, legal["address"], ident, legal["email"] + (" — " + legal["phone"] if legal["phone"] else "")]
    if legal["vat_exempt"]:
        out.append(legal["vat_mention"])
    else:
        out.append(f"N° de TVA intracommunautaire : {legal['vat_number']}")
    if document == "devis":
        out.append(f"Devis valable {legal['quote_validity_days']} jours à compter de sa date d'émission.")
    out.append(f"Paiement à {legal['payment_days']} jours" if legal["payment_days"] else "Paiement à réception")
    if client == "pro":
        out.append(legal["late_penalty"])
        out.append("Indemnité forfaitaire pour frais de recouvrement de 40 €, due par le client "
                   "professionnel en cas de retard de paiement.")
        if document == "facture":
            out.append("Escompte pour paiement anticipé : " + (legal["discount"] or "néant") + ".")
    else:
        out.append("Possibilité de recourir gratuitement au médiateur de la consommation : " + legal["mediator"]
                   + (f" ({legal['mediator_url']})" if legal["mediator_url"] else "") + ".")
    if legal["insurance"]:
        out.append("Assurance professionnelle : " + legal["insurance"])
    if legal["cgv_url"]:
        out.append("Conditions générales de vente : " + legal["cgv_url"])
    return out


def view(cfg) -> dict:
    legal = current(cfg)
    gaps = missing(legal)
    return {"legal": legal, "missing": gaps, "ready": not gaps, "clienteles": list(CLIENTELES),
            "default_vat_mention": VAT_MENTION}


def save(cfg, changes) -> dict:
    """Écrit company.legal dans config.json (fichier local, autres clés conservées) et met à jour
    la configuration en mémoire du serveur. Les agents la relisent à leur prochain démarrage."""
    clean = validate(changes)
    path = Path(cfg.root) / "config.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("config.json invalide : correction manuelle requise")
    company = data.setdefault("company", {})
    if not isinstance(company, dict):
        raise ValueError("config.json invalide : correction manuelle requise")
    legal = company.setdefault("legal", {})
    if not isinstance(legal, dict):
        raise ValueError("config.json invalide : correction manuelle requise")
    legal.update(clean)
    tmp = path.with_name("config.json.en-cours")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    cfg.data.setdefault("company", {}).setdefault("legal", {}).update(clean)
    return view(cfg)
