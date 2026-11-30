"""Moteur local indépendant : supervision, profils et file persistante.
Le serveur HQ n'importe jamais torch. Une seule opération lourde à la fois,
même si plusieurs instances du tableau de bord sont ouvertes.
"""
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

MODELS = {
    "wan22-5b": {"name": "Wan 2.2 TI2V 5B", "repo": "Wan-AI/Wan2.2-TI2V-5B-Diffusers",
                 "revision": "bfbd0086538bbf9b0f7c1f1939879d65e1f872ce", "fps": 24, "min_free_mib": 9000},
    "wan21-13b": {"name": "Wan 2.1 T2V 1.3B", "repo": "Wan-AI/Wan2.1-T2V-1.3B-Diffusers",
                  "revision": "0fad780a534b6463e45facd96134c9f345acfa5b", "fps": 16, "min_free_mib": 6500},
}
GPU_RE = re.compile(r"GPU-[0-9a-fA-F-]{36}\Z")
DEFAULT = {"model": "wan22-5b", "gpus": [], "strategy": "auto", "width": 480, "height": 832,
           "frames": 49, "steps": 25, "guidance": 5.0, "offload": "sequential"}
FIELDS = ("index", "uuid", "name", "memory.total", "memory.used", "memory.free", "utilization.gpu",
          "temperature.gpu", "power.draw", "fan.speed")
KEYS = ("index", "uuid", "name", "total_mib", "used_mib", "free_mib", "utilization", "temperature", "power_w", "fan_pct")


class EngineError(ValueError):
    pass


def root(cfg):
    p = cfg.data_dir / "local_ai"
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()


def queue_gate(cfg, *, exclusive=False):
    """Barrière dédiée à la capture cohérente de la file et des sorties."""
    from .process_lock import acquire
    return acquire(root(cfg) / "engine.sqlite", exclusive=exclusive)


@contextmanager
def store(cfg):
    from .process_lock import acquire
    with acquire(Path(cfg.data_dir) / "studio.db"), queue_gate(cfg):
        with _store(cfg) as conn:
            yield conn


@contextmanager
def _store(cfg):
    conn = sqlite3.connect(root(cfg) / "engine.sqlite", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)")
        conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, state TEXT NOT NULL,
            payload TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
            gpu TEXT, worker_pid INTEGER)""")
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
    return {**DEFAULT, **(json.loads(row[0]) if row else {})}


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
    if (p["width"], p["height"]) not in ((480, 832), (832, 480), (480, 480), (704, 1280), (1280, 704)):
        raise EngineError("Résolution non autorisée")
    for k in ("width", "height", "frames", "steps"):
        if type(p[k]) is not int:
            raise EngineError("Valeur entière attendue : " + k)
    if p["frames"] not in (17, 33, 49, 81, 121) or not 4 <= p["steps"] <= 50:
        raise EngineError("Nombre d'images ou d'étapes invalide")
    if isinstance(p["guidance"], bool) or not isinstance(p["guidance"], (int, float)) or not 1 <= p["guidance"] <= 10:
        raise EngineError("Guidance invalide")
    if p["offload"] not in ("sequential", "model"):
        raise EngineError("Optimisation mémoire inconnue")
    return p


def save_profile(cfg, body):
    p = validate(body)
    detected = {g["uuid"] for g in hardware()["gpus"]}
    if set(p["gpus"]) - detected:
        raise EngineError("Un GPU sélectionné n'est pas détecté")
    with store(cfg) as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES (1,?)", (json.dumps(p),))
    return p


def model_dir(cfg, model):
    if model not in MODELS:
        raise EngineError("Modèle inconnu")
    return root(cfg) / "models" / model


def python_path(cfg):
    return root(cfg) / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def runtime_ready(cfg):
    return python_path(cfg).is_file() and (root(cfg) / "runtime.ready").is_file()


def model_ready(cfg, model):
    p = model_dir(cfg, model)
    return (p / "model_index.json").is_file() and (p / ".hq-ready").is_file()


def choose_gpu(p, hw):
    minimum = MODELS[p["model"]]["min_free_mib"]
    allowed = [g for g in hw["gpus"] if g["uuid"] in p["gpus"] and (g["free_mib"] or 0) >= minimum]
    if not allowed:
        raise EngineError("Aucun GPU autorisé avec assez de VRAM libre (seuil prudent : %d MiB)." % minimum)
    return max(allowed, key=lambda g: g["free_mib"])["uuid"]


def jobs(cfg):
    with store(cfg) as db:
        rows = db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 30").fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def status(cfg):
    return {"hardware": hardware(), "profile": profile(cfg), "runtime_ready": runtime_ready(cfg),
            "models": [{"id": k, **v, "installed": model_ready(cfg, k)} for k, v in MODELS.items()],
            "jobs": jobs(cfg), "disk_free_mib": shutil.disk_usage(root(cfg)).free // 1048576,
            "strategy_supported": ["auto", "single"], "max_concurrent": 1}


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
    if not isinstance(body, dict):
        raise EngineError("Demande invalide")
    kind = body.get("kind")
    if kind not in ("install", "download", "generate"):
        raise EngineError("Action inconnue")
    p = profile(cfg)
    payload = {}
    if kind == "install":
        if runtime_ready(cfg):
            raise EngineError("Environnement déjà installé")
    elif kind == "download":
        if not runtime_ready(cfg):
            raise EngineError("Installe d'abord le moteur")
        model = body.get("model")
        if not isinstance(model, str) or model not in MODELS:
            raise EngineError("Modèle non autorisé")
        if model_ready(cfg, model):
            raise EngineError("Modèle déjà installé")
        payload = {"model": model}
    else:
        if not runtime_ready(cfg) or not model_ready(cfg, p["model"]):
            raise EngineError("Installe le moteur et le modèle avant la génération")
        p = validate(p)
        choose_gpu(p, hardware())
        prompt = body.get("prompt")
        negative = body.get("negative", "")
        seed = body.get("seed", 42)
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000 or not isinstance(negative, str) or len(negative) > 2000:
            raise EngineError("Prompt invalide (2000 caractères maximum)")
        if type(seed) is not int or not 0 <= seed <= 2**32-1:
            raise EngineError("Seed invalide")
        payload = {"profile": p, "prompt": prompt.strip(), "negative": negative, "seed": seed}
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0] >= 5:
            raise EngineError("File pleine (5 opérations maximum)")
        if kind != "generate" and db.execute("SELECT 1 FROM jobs WHERE kind=? AND payload=? AND state IN ('queued','running')", (kind, json.dumps(payload))).fetchone():
            raise EngineError("Opération déjà en attente")
        now = time.time()
        jid = db.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES (?,'queued',?,?,?)", (kind,json.dumps(payload),now,now)).lastrowid
    try:
        start(cfg)
    except OSError:
        update(cfg, jid, state="failed", message="Impossible de démarrer le processus local.")
    return {"id": jid}


def claim(cfg):
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM jobs WHERE state='running'").fetchone():
            return None
        row = db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        db.execute("UPDATE jobs SET state='running',updated=?,worker_pid=? WHERE id=?", (time.time(), os.getpid(), row["id"]))
        return {**dict(row), "payload": json.loads(row["payload"])}


def update(cfg, jid, **values):
    allowed = {"state", "progress", "message", "gpu"}
    if set(values) - allowed:
        raise ValueError("Champ interne inconnu")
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
    base = (root(cfg) / "outputs").resolve()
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
