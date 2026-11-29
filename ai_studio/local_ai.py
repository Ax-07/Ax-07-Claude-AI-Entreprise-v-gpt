"""Supervision et file vidéo ComfyUI, séparées du moteur natif historique."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from . import comfy_video as comfy

MODELS = {
    "wan22-5b-fp16": {"name": "Wan 2.2 TI2V 5B FP16 — natif", "fps": 24},
    "wan22-5b": {"name": "Wan 2.2 TI2V 5B GGUF — expérimental", "fps": 24},
}
GPU_RE = re.compile(r"GPU-[0-9a-fA-F-]{36}\Z")
REFERENCE = {"model": "wan22-5b-fp16", "width": 640, "height": 352, "frames": 49, "steps": 25,
             "guidance": 5.0, "sampler": "euler", "scheduler": "simple", "shift": 8.0, "fps": 24}
DEFAULT = {**REFERENCE, "gpus": [], "strategy": "auto", "port": 8188}
FIELDS = ("index", "uuid", "name", "memory.total", "memory.used", "memory.free", "utilization.gpu",
          "temperature.gpu", "power.draw", "fan.speed")
KEYS = ("index", "uuid", "name", "total_mib", "used_mib", "free_mib", "utilization", "temperature", "power_w", "fan_pct")


class EngineError(ValueError):
    pass


def root(cfg):
    p = cfg.data_dir / "local_ai_comfy"
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()


@contextmanager
def store(cfg):
    conn = sqlite3.connect(root(cfg) / "engine.sqlite", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)")
        conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, state TEXT NOT NULL,
            payload TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
            gpu TEXT, worker_pid INTEGER, remote_id TEXT, prefix TEXT)""")
        # Migration additive pour les files créées avec la première candidate.
        try:
            conn.execute("ALTER TABLE jobs ADD COLUMN metrics TEXT NOT NULL DEFAULT '{}'")
        except sqlite3.OperationalError as exc:
            if "duplicate column" not in str(exc).lower():
                raise
        conn.commit()
        yield conn
        conn.commit()
    finally:
        conn.close()


def number(raw):
    try:
        v = float(raw)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def hardware():
    rows, error = [], ""
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run([exe, "--query-gpu=" + ",".join(FIELDS), "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5, check=True, shell=False).stdout
            for fields in csv.reader(out.splitlines(), skipinitialspace=True):
                if len(fields) != len(KEYS):
                    continue
                row = dict(zip(KEYS, (x.strip() for x in fields)))
                if not GPU_RE.fullmatch(row["uuid"]):
                    continue
                for k in KEYS:
                    if k not in ("uuid", "name"):
                        row[k] = number(row[k])
                rows.append(row)
        except (OSError, subprocess.SubprocessError):
            error = "nvidia-smi indisponible ou délai dépassé."
    else:
        error = "nvidia-smi introuvable : installe ou vérifie le pilote NVIDIA."
    ram = {"total_mib": None, "available_mib": None}
    try:
        if sys.platform == "win32":
            import ctypes
            class Memory(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "available", "page_total", "page_available", "virtual_total", "virtual_available", "extended")]
            m = Memory()
            m.length = ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                ram = {"total_mib": m.total // 1048576, "available_mib": m.available // 1048576}
        elif Path("/proc/meminfo").exists():
            info = dict((x.split(":")[0], int(x.split()[1])) for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith(("MemTotal:", "MemAvailable:")))
            ram = {"total_mib": info["MemTotal"] // 1024, "available_mib": info["MemAvailable"] // 1024}
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return {"gpus": rows, "ram": ram, "error": error, "sampled_at": time.time()}


def profile(cfg):
    with store(cfg) as db:
        row = db.execute("SELECT value FROM settings WHERE id=1").fetchone()
    saved = json.loads(row[0]) if row else {}
    # Preserve older GGUF profiles and their original sampler; no silent model switch.
    if saved.get("model") == "wan22-5b" and "sampler" not in saved:
        saved["sampler"] = "uni_pc"
    return {**DEFAULT, **saved}


def validate(body):
    if not isinstance(body, dict) or set(body) - set(DEFAULT):
        raise EngineError("Paramètres inconnus")
    p = {**DEFAULT, **body}
    if not isinstance(p["model"], str) or p["model"] not in MODELS:
        raise EngineError("Modèle non autorisé")
    if p["strategy"] not in ("auto", "single"):
        raise EngineError("Répartition d'un modèle non prise en charge")
    if not isinstance(p["gpus"], list) or len(p["gpus"]) > 16 or any(not isinstance(x, str) or not GPU_RE.fullmatch(x) for x in p["gpus"]):
        raise EngineError("Sélection GPU invalide")
    p["gpus"] = list(dict.fromkeys(p["gpus"]))
    if p["strategy"] == "single" and len(p["gpus"]) != 1:
        raise EngineError("Le mode dédié exige exactement un GPU")
    if (p["width"], p["height"]) not in ((480, 832), (832, 480), (480, 480), (640, 352), (352, 640)):
        raise EngineError("Résolution non autorisée")
    for k in ("width", "height", "frames", "steps"):
        if type(p[k]) is not int:
            raise EngineError("Valeur entière attendue : " + k)
    if p["frames"] not in (17, 33, 49, 81) or not 4 <= p["steps"] <= 50:
        raise EngineError("Nombre d'images ou d'étapes invalide")
    if isinstance(p["guidance"], bool) or not isinstance(p["guidance"], (int, float)) or not 1 <= p["guidance"] <= 10:
        raise EngineError("Guidance invalide")
    if p["sampler"] not in ("euler", "uni_pc") or p["scheduler"] != "simple":
        raise EngineError("Sampler ou scheduler non autorisé")
    if type(p["fps"]) is not int or p["fps"] not in (16, 24):
        raise EngineError("FPS non autorisés")
    if isinstance(p["shift"], bool) or not isinstance(p["shift"], (int,float)) or not 1 <= p["shift"] <= 12:
        raise EngineError("Shift invalide")
    if type(p["port"]) is not int or p["port"] not in comfy.PORTS:
        raise EngineError("Port ComfyUI non autorisé")
    return p


def save_profile(cfg, body):
    p = validate(body)
    detected = {g["uuid"] for g in hardware()["gpus"]}
    if set(p["gpus"]) - detected:
        raise EngineError("Un GPU sélectionné n'est pas détecté")
    with store(cfg) as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES (1,?)", (json.dumps(p),))
    return p


def probe(cfg):
    p = profile(cfg)
    try:
        result = comfy.inspect(p["port"], p["model"])
        try:
            if not result["ready"]:
                raise comfy.ComfyError("Nœuds ou poids du profil sélectionné manquants")
            result["gpu"] = comfy.bound_gpu(p, hardware(), result)
            comfy.idle(p["port"])
            result["preflight"] = "OK"
        except comfy.ComfyError as exc:
            result["preflight"] = str(exc)
        return result
    except comfy.ComfyError as exc:
        return {"connected": False, "ready": False, "error": str(exc)}


def output_dir(cfg):
    # Only local config.json (not an HTTP parameter) can change the storage location.
    # Does not touch the registered ComfyUI model folders.
    file = cfg.root / "config.json"
    data = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    custom = (data.get("local_video") or {}).get("output_dir")
    p = Path(custom) if custom else root(cfg) / "outputs"
    if not p.is_absolute():
        raise EngineError("local_video.output_dir doit être absolu")
    return p.resolve()


def jobs(cfg):
    with store(cfg) as db:
        rows = db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 30").fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"]), "metrics": json.loads(r["metrics"])} for r in rows]


def status(cfg):
    p = profile(cfg)
    out = output_dir(cfg)
    disk = next((x for x in (out, *out.parents) if x.exists()), root(cfg))
    return {"hardware": hardware(), "profile": p, "models": [{"id": k, **v} for k,v in MODELS.items()],
            "jobs": jobs(cfg), "disk_free_mib": shutil.disk_usage(disk).free // 1048576,
            "output_dir": str(out), "max_concurrent": 1, "backend": "comfyui", "reference": REFERENCE}


def child_env():
    # Pas de secrets métier dans les processus de calcul.
    keep = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP",
            "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL", "LD_LIBRARY_PATH",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "NUMBER_OF_PROCESSORS")
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


def launch(cfg):
    env = child_env()
    env["PYTHONUNBUFFERED"] = "1"
    env["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "cwd": str(Path(__file__).resolve().parents[1]), "env": env}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([sys.executable, "-m", "ai_studio.local_ai_worker", str(cfg.root.resolve())], **kwargs)


def enqueue(cfg, body, *, start=launch):
    if not isinstance(body, dict) or body.get("kind") != "generate":
        raise EngineError("Seule la génération manuelle est autorisée ; aucune installation")
    p = validate(profile(cfg))
    prompt = body.get("prompt")
    negative = body.get("negative", "")
    seed = body.get("seed", 42)
    image = body.get("image")
    if image is not None and not comfy.safe_image(image):
        raise EngineError("Image de départ invalide")
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000 or not isinstance(negative, str) or len(negative) > 2000:
        raise EngineError("Prompt invalide (2000 caractères maximum)")
    if type(seed) is not int or not 0 <= seed <= 2**32-1:
        raise EngineError("Seed invalide")
    if not p["gpus"]:
        raise EngineError("Sélectionne et enregistre un GPU autorisé")
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM jobs WHERE state IN ('queued','running','unknown')").fetchone():
            raise EngineError("Une génération est en cours, en attente ou à vérifier")
        now = time.time()
        payload = {"profile": p, "prompt": prompt.strip(), "negative": negative, "seed": seed, "image": image}
        jid = db.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES ('generate','queued',?,?,?)", (json.dumps(payload),now,now)).lastrowid
    try:
        start(cfg)
    except OSError:
        update(cfg, jid, state="failed", message="Impossible de démarrer le processus local.")
    return {"id": jid}


def claim(cfg):
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM jobs WHERE state IN ('running','unknown')").fetchone():
            return None
        row = db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        db.execute("UPDATE jobs SET state='running',updated=?,worker_pid=? WHERE id=?", (time.time(), os.getpid(), row["id"]))
        return {**dict(row), "payload": json.loads(row["payload"])}


def update(cfg, jid, **values):
    allowed = {"state", "progress", "message", "gpu", "remote_id", "prefix", "metrics"}
    if set(values) - allowed:
        raise ValueError("Champ interne inconnu")
    if "metrics" in values:
        values["metrics"] = json.dumps(values["metrics"])
    values["updated"] = time.time()
    with store(cfg) as db:
        db.execute("UPDATE jobs SET " + ",".join(k+"=?" for k in values) + " WHERE id=?", (*values.values(), jid))


def cancel(cfg, jid):
    with store(cfg) as db:
        changed = db.execute("UPDATE jobs SET state='cancelled',updated=? WHERE id=? AND state='queued'", (time.time(),jid)).rowcount
    if not changed:
        raise EngineError("Seules les opérations en attente peuvent être annulées dans cette version")
    return {"ok": True}


def output(cfg, jid):
    with store(cfg) as db:
        row = db.execute("SELECT state,kind FROM jobs WHERE id=?", (jid,)).fetchone()
    base = output_dir(cfg)
    p = (base / ("%d.mp4" % jid)).resolve()
    if not row or row["state"] != "done" or row["kind"] != "generate" or p.parent != base or not p.is_file():
        raise EngineError("Vidéo indisponible")
    if p.stat().st_size > 100 * 1024 * 1024:
        raise EngineError("Vidéo trop volumineuse pour l'aperçu (100 Mio)")
    with p.open("rb") as fh:
        data = fh.read(100 * 1024 * 1024 + 1)
    if len(data) > 100 * 1024 * 1024:
        raise EngineError("Vidéo trop volumineuse")
    return data


def reconcile(cfg, jid):
    """Manual recovery only after the owner confirms ComfyUI has no active jobs.
    Never interrupt or retry a remote request automatically.
    """
    with store(cfg) as db:
        row = db.execute("SELECT * FROM jobs WHERE id=? AND state IN ('running','unknown')", (jid,)).fetchone()
    if not row or row["state"] != "unknown":
        raise EngineError("Seule une génération à vérifier peut être clôturée")
    p = json.loads(row["payload"])["profile"]
    try:
        comfy.idle(p["port"])
    except comfy.ComfyError as exc:
        raise EngineError(str(exc)) from exc
    update(cfg, jid, state="failed", message="Clôturée manuellement après vérification de la file ComfyUI ; aucune relance automatique.")
    return {"ok": True}
