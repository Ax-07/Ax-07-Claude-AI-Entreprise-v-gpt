"""ComfyUI worker: existing instance only, no installs or model downloads."""
from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from . import local_ai as ai
from . import comfy_video as comfy


def config(root):
    return SimpleNamespace(root=Path(root), data_dir=Path(root)/"data")


def generate(cfg, job):
    jid = job["id"]
    p = job["payload"]["profile"]
    port = p["port"]
    probe = comfy.inspect(port, p["model"])
    if not probe["ready"]:
        raise comfy.ComfyError("Nœuds ou poids Wan manquants : utilise Vérifier ComfyUI")
    hw = ai.hardware()
    gpu = comfy.bound_gpu(p, hw, probe)
    image = job["payload"].get("image")
    if image is not None and (not probe.get("i2v") or image not in probe.get("images", [])):
        raise comfy.ComfyError("Image non disponible dans les entrées ComfyUI ; relance la vérification")
    comfy.idle(port)
    out = ai.output_dir(cfg)
    out.mkdir(parents=True, exist_ok=True)
    if ai.shutil.disk_usage(out).free < 1024**3:
        raise comfy.ComfyError("Espace disque insuffisant (1 Gio minimum)")
    prefix = "commandhq_" + uuid.uuid4().hex
    graph = comfy.workflow(p, probe["weights"], job["payload"]["prompt"],
                           job["payload"]["negative"], job["payload"]["seed"], prefix, probe["codec_key"], image=image)
    ai.update(cfg, jid, gpu=gpu, prefix=prefix, message="Soumission à ComfyUI", progress=2)
    # From this point a timeout might mean the server accepted the prompt.
    # The persisted prefix records submission intent. Keep the job locked as running
    # until the worker has exited; only its exception handler may mark it unknown.
    ai.update(cfg, jid, message="Soumission en cours, ne pas relancer")
    reply = comfy.request(port, "/prompt", {"prompt": graph, "client_id": str(uuid.uuid4())}, timeout=20)
    remote = comfy.prompt_id(reply.get("prompt_id"))
    ai.update(cfg, jid, state="running", remote_id=remote, message="ComfyUI calcule la vidéo")
    started = time.monotonic()
    deadline = started + 7200
    metrics = {"samples":0, "elapsed_s":0, "peak_vram_mib":None, "peak_temp_c":None, "min_ram_mib":None}
    while time.monotonic() < deadline:
        hw = ai.hardware()
        g = next((x for x in hw["gpus"] if x["uuid"] == gpu), {})
        for key, value, reducer in (("peak_vram_mib",g.get("used_mib"),max), ("peak_temp_c",g.get("temperature"),max),
                                    ("min_ram_mib",hw["ram"].get("available_mib"),min)):
            if value is not None:
                metrics[key] = value if metrics[key] is None else reducer(metrics[key],value)
        metrics["samples"] += 1
        metrics["elapsed_s"] = round(time.monotonic()-started,1)
        ai.update(cfg,jid,metrics=metrics)
        entry = comfy.request(port, "/history/" + remote).get(remote)
        if entry:
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                ai.update(cfg, jid, state="failed", message="ComfyUI a signalé une erreur ; consulte son journal.")
                return
            if status.get("completed"):
                ref = comfy.video_ref(entry, prefix)
                ai.update(cfg, jid, progress=95, message="Récupération MP4")
                data = comfy.request(port, "/view?" + urlencode(ref), binary=True, timeout=60)
                if len(data) < 12 or data[4:8] != b"ftyp":
                    raise comfy.ComfyError("Sortie non reconnue comme MP4")
                tmp = out/("%d.tmp.mp4" % jid)
                tmp.write_bytes(data)
                os.replace(tmp, out/("%d.mp4" % jid))
                metrics["elapsed_s"] = round(time.monotonic()-started,1)
                metrics["size_bytes"] = len(data)
                ai.update(cfg, jid, state="done", progress=100, message="Vidéo disponible", metrics=metrics)
                return
        # No global /interrupt: the owner's existing ComfyUI can receive other jobs.
        # Display actual monitoring alerts, without promising that the GPU can be stopped safely.
        warning = (g.get("temperature") or 0) >= 82 or (hw["ram"].get("available_mib") is not None and hw["ram"]["available_mib"] < 4096)
        ai.update(cfg, jid, message="ALERTE ressources : vérifie ComfyUI et arrête manuellement si nécessaire" if warning else "Calcul ComfyUI en cours (progression exacte indisponible)")
        time.sleep(5)
    raise comfy.ComfyError("Délai dépassé : état distant à vérifier")


def supervise(cfg):
    job = ai.claim(cfg)
    if job is None:
        return
    jid = job["id"]
    try:
        generate(cfg, job)
    except Exception as exc:
        logs = ai.root(cfg)/"logs"
        logs.mkdir(exist_ok=True)
        (logs/("%d.log" % jid)).write_text(type(exc).__name__ + ": " + str(exc), encoding="utf-8")
        current = next((j for j in ai.jobs(cfg) if j["id"] == jid), {})
        uncertain = bool(current.get("prefix"))
        message = str(exc) if isinstance(exc, (ai.EngineError, comfy.ComfyError)) else "Échec du worker ; consulte le journal local."
        ai.update(cfg, jid, state="unknown" if uncertain else "failed", message=message[:400])


if __name__ == "__main__":
    supervise(config(sys.argv[1]))
