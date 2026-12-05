"""Fixtures de la file héritée « IA locales » (moteur retiré le 05/12/2026).

Le moteur ne crée plus de travaux, mais une installation existante peut contenir
data/local_ai/engine.sqlite et ses sorties : la sauvegarde et la restauration doivent
les préserver. Ces helpers écrivent directement les états qu'aurait laissés l'ancien
moteur (mêmes colonnes et transitions), sans worker, GPU ni téléchargement.
"""
import json
import os
import time
import uuid

from ai_studio import local_ai


def enqueue(cfg, kind="install", payload=None):
    now = time.time()
    with local_ai.store(cfg) as db:
        return db.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES (?,'queued',?,?,?)",
                          (kind, json.dumps(payload or {}, sort_keys=True), now, now)).lastrowid


def claim(cfg):
    with local_ai.store(cfg) as db:
        row = db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        token = uuid.uuid4().hex
        db.execute("UPDATE jobs SET state='running',updated=?,worker_pid=?,claim_token=?,child_started=0 WHERE id=?",
                   (time.time(), os.getpid(), token, row["id"]))
        return dict(db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())


def begin_child(cfg, jid, token):
    with local_ai.store(cfg) as db:
        return db.execute("UPDATE jobs SET child_started=1,updated=? WHERE id=? AND state='running' AND claim_token=?",
                          (time.time(), jid, token)).rowcount == 1


def finish(cfg, jid, token, state="done"):
    with local_ai.store(cfg) as db:
        changed = db.execute("UPDATE jobs SET state=?,claim_token=NULL,updated=? WHERE id=? AND state='running' "
                             "AND claim_token=?", (state, time.time(), jid, token)).rowcount
    if changed != 1:
        raise AssertionError("Transition de fixture refusée")


def output(cfg, jid):
    return (local_ai.root(cfg) / "outputs" / ("%d.mp4" % jid)).read_bytes()
