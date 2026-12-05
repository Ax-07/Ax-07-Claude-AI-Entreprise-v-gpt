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
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import schema_migrations as schema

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
def worker_access(cfg):
    from .process_lock import acquire
    with acquire(Path(cfg.data_dir) / "studio.db"), queue_gate(cfg):
        yield


def supervisor_gate(cfg):
    from .process_lock import acquire
    return acquire(root(cfg) / "engine.sqlite", exclusive=True, lock_name="supervisor.lock")


def child_gate(cfg):
    from .process_lock import acquire
    return acquire(root(cfg) / "engine.sqlite", exclusive=True, lock_name="child.lock")


@contextmanager
def store(cfg):
    with worker_access(cfg), _store(cfg) as conn:
        yield conn


@contextmanager
def _store(cfg):
    conn = sqlite3.connect(root(cfg) / "engine.sqlite", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000")
        schema.migrate(conn, schema.ENGINE_MIGRATIONS, (_baseline_r09,))
        yield conn
        conn.commit()
    finally:
        conn.close()


def _baseline_r09(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)")
    conn.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, state TEXT NOT NULL,
        payload TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
        progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
        gpu TEXT, worker_pid INTEGER)""")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    for name, spec in (("claim_token", "TEXT"), ("child_started", "INTEGER NOT NULL DEFAULT 0"),
                       ("acknowledged_at", "REAL"), ("request_key", "TEXT")):
        if name not in columns:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {spec}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_request_key ON jobs(request_key)")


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
    return [{**{k: r[k] for k in r.keys() if k != "claim_token"}, "payload": json.loads(r["payload"])} for r in rows]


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
    key = body.get("request_id")
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", key)):
        raise EngineError("Identifiant de demande invalide")
    p = profile(cfg)
    payload = {}
    if kind == "download":
        model = body.get("model")
        if not isinstance(model, str) or model not in MODELS:
            raise EngineError("Modèle non autorisé")
        payload = {"model": model}
    elif kind == "generate":
        p = validate(p)
        prompt = body.get("prompt")
        negative = body.get("negative", "")
        seed = body.get("seed", 42)
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000 or not isinstance(negative, str) or len(negative) > 2000:
            raise EngineError("Prompt invalide (2000 caractères maximum)")
        if type(seed) is not int or not 0 <= seed <= 2**32-1:
            raise EngineError("Seed invalide")
        payload = {"profile": p, "prompt": prompt.strip(), "negative": negative, "seed": seed}
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False)

    def reused(db):
        if key is None:
            return None
        previous = db.execute("SELECT id,kind,payload FROM jobs WHERE request_key=?", (key,)).fetchone()
        if previous is None:
            return None
        if previous["kind"] != kind or json.loads(previous["payload"]) != payload:
            raise EngineError("Identifiant déjà associé à une autre demande")
        return {"id": previous["id"], "reused": True}

    # Une retransmission n'est pas une nouvelle admission matérielle. Ne pas
    # refuser la consultation d'un reçu parce que le GPU est maintenant occupé.
    if key is not None:
        with store(cfg) as db:
            prior = reused(db)
            if prior is not None:
                return prior
    if kind == "install":
        if runtime_ready(cfg):
            raise EngineError("Environnement déjà installé")
    elif kind == "download":
        if not runtime_ready(cfg):
            raise EngineError("Installe d'abord le moteur")
        if model_ready(cfg, payload["model"]):
            raise EngineError("Modèle déjà installé")
    else:
        if not runtime_ready(cfg) or not model_ready(cfg, p["model"]):
            raise EngineError("Installe le moteur et le modèle avant la génération")
        choose_gpu(p, hardware())
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        prior = reused(db)
        if prior is not None:
            return prior
        if db.execute("SELECT 1 FROM jobs WHERE state='interrupted' AND acknowledged_at IS NULL").fetchone():
            raise EngineError("Interruption à vérifier avant toute nouvelle opération")
        active = db.execute("SELECT id,kind,payload FROM jobs WHERE state IN ('queued','running')").fetchall()
        for row in active:
            if row["kind"] == kind and json.loads(row["payload"]) == payload:
                raise EngineError("Opération identique déjà en attente ou en cours")
        if len(active) >= 5:
            raise EngineError("File pleine (5 opérations maximum)")
        now = time.time()
        jid = db.execute("INSERT INTO jobs(kind,state,payload,created,updated,request_key) VALUES (?,'queued',?,?,?,?)",
                         (kind,encoded,now,now,key)).lastrowid
    try:
        start(cfg)
    except OSError:
        # Laisser le travail en attente : un autre superviseur a pu l'acquérir.
        with store(cfg) as db:
            db.execute("UPDATE jobs SET message=?,updated=? WHERE id=? AND state='queued'",
                       ("Démarrage impossible : reprendre la file manuellement.", time.time(), jid))
    return {"id": jid}


def claim(cfg):
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM jobs WHERE state='running' OR (state='interrupted' AND acknowledged_at IS NULL)").fetchone():
            return None
        row = db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        token = uuid.uuid4().hex
        cur = db.execute("UPDATE jobs SET state='running',updated=?,worker_pid=?,claim_token=?,child_started=0 "
                         "WHERE id=? AND state='queued'", (time.time(), os.getpid(), token, row["id"]))
        if cur.rowcount != 1:
            return None
        row = db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()
        return {**dict(row), "payload": json.loads(row["payload"])}


def begin_child(cfg, jid, token):
    if not isinstance(token, str) or not token:
        return None
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        cur = db.execute("UPDATE jobs SET child_started=1,updated=? WHERE id=? AND state='running' "
                         "AND claim_token=? AND child_started=0", (time.time(),jid,token))
        if cur.rowcount != 1:
            return None
        row = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        return {**dict(row), "payload": json.loads(row["payload"])}


def job_state(cfg, jid):
    with store(cfg) as db:
        row = db.execute("SELECT state FROM jobs WHERE id=?", (jid,)).fetchone()
        return row[0] if row else None


def update(cfg, jid, token, **values):
    allowed = {"state", "progress", "message", "gpu"}
    if not values or set(values) - allowed:
        raise ValueError("Champ interne inconnu")
    state = values.get("state")
    if "state" in values and state not in ("done", "failed", "interrupted"):
        raise EngineError("Transition de tâche interdite")
    if "progress" in values and (type(values["progress"]) is not int or not 0 <= values["progress"] <= 100):
        raise EngineError("Progression invalide")
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM jobs WHERE id=? AND state='running' AND claim_token=?", (jid,token)).fetchone()
        if not row or not token:
            raise EngineError("Acquisition expirée ou inconnue")
        if state == "done":
            if not row["child_started"]:
                raise EngineError("Sous-processus non acquis")
            if row["kind"] == "generate":
                out = root(cfg) / "outputs" / ("%d.mp4" % jid)
                if out.is_symlink() or not out.is_file() or out.stat().st_size <= 0:
                    raise EngineError("Production incomplète")
        if state:
            values["claim_token"] = None
        values["updated"] = time.time()
        cur = db.execute("UPDATE jobs SET " + ", ".join(k+"=?" for k in values) +
                         " WHERE id=? AND state='running' AND claim_token=?", (*values.values(),jid,token))
        if cur.rowcount != 1:
            raise EngineError("Acquisition expirée")


def _recover_orphans(cfg, *, acknowledge=False):
    """Appelé uniquement sous les deux verrous exclusifs superviseur et enfant."""
    with store(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute("UPDATE jobs SET state='interrupted',claim_token=NULL,updated=?,message=? "
                             "WHERE state='running'", (time.time(),
                             "Interruption détectée : vérifier les processus et fichiers avant reprise.")).rowcount
        if acknowledge:
            db.execute("UPDATE jobs SET acknowledged_at=?,updated=? WHERE state='interrupted' AND acknowledged_at IS NULL",
                       (time.time(),time.time()))
        pending = db.execute("SELECT COUNT(*) FROM jobs WHERE state='queued'").fetchone()[0]
        unresolved = db.execute("SELECT COUNT(*) FROM jobs WHERE state='interrupted' AND acknowledged_at IS NULL").fetchone()[0]
    return {"interrupted": changed, "queued": pending, "unresolved": unresolved}


def recover(cfg, *, acknowledge=False):
    from .process_lock import MaintenanceBusy
    if type(acknowledge) is not bool:
        raise EngineError("Confirmation explicite requise")
    try:
        with worker_access(cfg), supervisor_gate(cfg), child_gate(cfg):
            return _recover_orphans(cfg, acknowledge=acknowledge)
    except MaintenanceBusy as exc:
        raise EngineError("Un superviseur ou sous-processus est encore actif : reprise refusée.") from exc


def resume(cfg, body, *, start=launch):
    if not isinstance(body, dict) or body.get("confirm") is not True:
        raise EngineError("Confirmer l'arrêt des processus et la vérification des fichiers interrompus.")
    result = recover(cfg, acknowledge=True)
    if result["queued"]:
        try:
            start(cfg)
        except OSError as exc:
            raise EngineError("File conservée : démarrage impossible.") from exc
    return result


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
