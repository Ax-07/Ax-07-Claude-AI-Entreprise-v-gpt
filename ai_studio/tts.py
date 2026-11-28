"""Voix off des vidéos : synthèse vocale par l'API OpenAI (POST /v1/audio/speech).

- Le coût maximal est RÉSERVÉ avant chaque appel, avec les mêmes plafonds stricts que les appels au modèle (audit
  FIN-01) ; le coût enregistré ensuite est calculé sur la durée réelle de l'audio produit (l'API ne renvoie pas de
  décompte de tokens pour la parole : c'est donc une estimation au tarif par minute de config.json).
- Cache : un même texte, avec la même voix, n'est jamais payé deux fois (re-rendu après une correction de mise en page).
- Le modèle et la voix sont réglables (config.json video.tts_model, voix de la chaîne) : les modèles de synthèse
  changent souvent chez les fournisseurs.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

TTS_URL = "https://api.openai.com/v1/audio/speech"
DEFAULT_MODEL = "gpt-4o-mini-tts"
DEFAULT_VOICE = "coral"
SAFETY = 2.0                    # la réservation couvre deux fois la durée estimée (débit de parole incertain)


class TTSError(RuntimeError):
    pass


def _post(url: str, body: dict, headers: dict, timeout: int) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"content-type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def settings(cfg, ch: dict) -> dict:
    return {"model": cfg.get("video", "tts_model", default=DEFAULT_MODEL) or DEFAULT_MODEL,
            "voice": str(ch.get("voice") or DEFAULT_VOICE),
            "instructions": str(ch.get("voice_instructions") or ""),
            "usd_per_minute": float(cfg.get("prices", "tts_usd_per_minute", default=0.015) or 0.015)}


def estimate_usd(text: str, usd_per_minute: float) -> float:
    from .video import WORDS_PER_SECOND, _words
    minutes = _words(text) / WORDS_PER_SECOND / 60
    return round(max(0.001, minutes * usd_per_minute * SAFETY), 6)


def speaker(cfg, db, agent: str, task_id, ch: dict, transport=None, duration=None):
    """Renvoie speak(texte, n°scène, fichier_mp3) pour video.render. Lève TTSError si la clé manque."""
    from .llm import BudgetGuard
    from .video import media_duration, videos_dir
    key = os.environ.get("OPENAI_API_KEY", "")
    if not key and transport is None:
        raise TTSError("voix off impossible : OPENAI_API_KEY absente de .env (la synthèse vocale passe par OpenAI)")
    st = settings(cfg, ch)
    guard = BudgetGuard(cfg, db)
    send = transport or _post
    measure = duration or (lambda p: media_duration(cfg, p))
    cache = videos_dir(cfg) / "cache_voix"

    def speak(text: str, idx: int, out: Path) -> None:
        sig = hashlib.sha256(json.dumps([st["model"], st["voice"], st["instructions"], text]).encode()).hexdigest()
        cached = cache / f"{sig}.mp3"
        if cached.is_file() and cached.stat().st_size > 0:
            shutil.copyfile(cached, out)
            return
        body = {"model": st["model"], "voice": st["voice"], "input": text, "response_format": "mp3"}
        if st["instructions"]:
            body["instructions"] = st["instructions"]
        rid = guard.reserve_fixed(agent, task_id, st["model"], estimate_usd(text, st["usd_per_minute"]))
        try:
            audio = None
            for attempt in range(3):
                try:
                    audio = send(TTS_URL, body, {"authorization": f"Bearer {key}"}, 120)
                    break
                except urllib.error.HTTPError as e:
                    detail = e.read().decode("utf-8", "replace")[:300]
                    if e.code in (429, 500, 502, 503) and attempt < 2:
                        time.sleep(4 * (attempt + 1)); continue
                    raise TTSError(f"synthèse vocale refusée ({e.code}) : {detail}") from None
                except (urllib.error.URLError, TimeoutError, OSError) as e:
                    if attempt < 2:
                        time.sleep(4 * (attempt + 1)); continue
                    raise TTSError(f"synthèse vocale injoignable : {e}") from None
            if not audio:
                raise TTSError("synthèse vocale : réponse vide")
        except BaseException:
            guard.release(rid)                     # rien de produit : rien à payer (une erreur 4xx n'est pas facturée)
            raise
        out.write_bytes(audio)
        try:
            minutes = measure(out) / 60
        except Exception:                          # audio payé mais illisible : on compte l'estimation, pas zéro
            minutes = estimate_usd(text, st["usd_per_minute"]) / SAFETY / st["usd_per_minute"]
        guard.settle_fixed(rid, agent, task_id, st["model"], minutes * st["usd_per_minute"], len(text) // 3)
        cache.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out, cached)

    return speak
