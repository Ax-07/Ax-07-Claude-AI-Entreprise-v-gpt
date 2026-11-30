"""Processus indépendant : téléchargement autorisé et inférence native Wan.
Aucune importation GPU dans le processus de pilotage de l'entreprise.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from . import local_ai as ai

CODE = Path(__file__).resolve().parents[1]


def config(root):
    # Ne charge surtout pas .env dans le processus de calcul.
    return SimpleNamespace(root=Path(root), data_dir=Path(root)/"data")


def run_command(args, log, *, env=None, timeout=7200):
    # Une sortie de dépendance peut contenir des chemins, prompts ou identifiants.
    # Conserver uniquement les étapes et le résultat du processus, jamais sa sortie brute.
    with log.open("a", encoding="utf-8") as fh:
        fh.write("Démarrage sous-processus\n")
        try:
            subprocess.run(args, cwd=str(CODE), env=env if env is not None else ai.child_env(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=timeout, check=True, shell=False)
        except subprocess.CalledProcessError as exc:
            fh.write("Échec sous-processus (code %d)\n" % exc.returncode)
            raise
        fh.write("Sous-processus terminé\n")


def install(cfg, log):
    if sys.platform not in ("win32", "linux") or not (3, 10) <= sys.version_info[:2] <= (3, 12):
        raise ai.EngineError("Installation native : Windows/Linux et Python 3.10 à 3.12 requis.")
    run_command([sys.executable, "-m", "venv", str(ai.root(cfg)/"venv")], log)
    exe = str(ai.python_path(cfg))
    run_command([exe, "-m", "pip", "install", "--disable-pip-version-check", "torch==2.8.0", "torchvision==0.23.0",
                 "--index-url", "https://download.pytorch.org/whl/cu128"], log)
    run_command([exe, "-m", "pip", "install", "--disable-pip-version-check", "--index-url", "https://pypi.org/simple",
                 "diffusers>=0.35.1,<1", "transformers>=4.49,<5", "accelerate>=1.2,<2",
                 "huggingface_hub>=0.34,<1", "safetensors", "sentencepiece", "ftfy", "imageio[ffmpeg]"], log)
    run_command([exe, "-c", "from diffusers import WanPipeline, AutoencoderKLWan; import torch; print(torch.__version__)"], log)
    (ai.root(cfg)/"runtime.ready").write_text("ready", encoding="ascii")


def download(cfg, model):
    from huggingface_hub import snapshot_download
    m = ai.MODELS[model]
    p = ai.model_dir(cfg, model)
    p.mkdir(parents=True, exist_ok=True)
    snapshot_download(repo_id=m["repo"], revision=m["revision"], local_dir=str(p),
                      allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.tiktoken"],
                      token=False)
    if not (p/"model_index.json").is_file():
        raise ai.EngineError("Téléchargement incomplet")
    (p/".hq-ready").write_text(m["revision"], encoding="ascii")


def generate(cfg, job):
    import torch
    from diffusers import WanPipeline, AutoencoderKLWan
    from diffusers.utils import export_to_video

    p = job["payload"]["profile"]
    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise ai.EngineError("CUDA indisponible ou isolation GPU non respectée")
    model = ai.model_dir(cfg, p["model"])
    if not ai.model_ready(cfg, p["model"]):
        raise ai.EngineError("Modèle non installé")
    ai.update(cfg, job["id"], message="Chargement du modèle local", progress=2)
    vae = AutoencoderKLWan.from_pretrained(str(model), subfolder="vae", torch_dtype=torch.float32, local_files_only=True, use_safetensors=True)
    pipe = WanPipeline.from_pretrained(str(model), vae=vae, torch_dtype=torch.bfloat16,
                                       local_files_only=True, use_safetensors=True)
    if p["offload"] == "sequential":
        pipe.enable_sequential_cpu_offload()
    else:
        pipe.enable_model_cpu_offload()
    if hasattr(pipe.vae, "enable_tiling"):
        pipe.vae.enable_tiling()
    if hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()

    def step(_pipe, index, _timestep, kwargs):
        ai.update(cfg, job["id"], progress=5+int(85*(index+1)/p["steps"]),
                  message="Étape %d/%d" % (index+1,p["steps"]))
        return kwargs

    with torch.inference_mode():
        frames = pipe(prompt=job["payload"]["prompt"], negative_prompt=job["payload"]["negative"],
                      width=p["width"], height=p["height"], num_frames=p["frames"],
                      num_inference_steps=p["steps"], guidance_scale=p["guidance"],
                      generator=torch.Generator(device="cpu").manual_seed(job["payload"]["seed"]),
                      callback_on_step_end=step).frames[0]
    ai.update(cfg, job["id"], progress=95, message="Encodage MP4")
    out = ai.root(cfg)/"outputs"
    out.mkdir(exist_ok=True)
    tmp = out/("%d.tmp.mp4" % job["id"])
    export_to_video(frames, str(tmp), fps=ai.MODELS[p["model"]]["fps"])
    if not tmp.is_file() or tmp.stat().st_size == 0:
        raise ai.EngineError("Encodage vidéo incomplet")
    os.replace(tmp, out/("%d.mp4" % job["id"]))


def child(cfg, jid):
    with ai.store(cfg) as db:
        row = db.execute("SELECT * FROM jobs WHERE id=? AND state='running'", (jid,)).fetchone()
    if row is None:
        return 2
    job = {**dict(row), "payload": json.loads(row["payload"])}
    if job["kind"] == "download":
        download(cfg, job["payload"]["model"])
    elif job["kind"] == "generate":
        generate(cfg, job)
    else:
        return 2
    return 0


def supervise(cfg):
    logs = ai.root(cfg)/"logs"
    logs.mkdir(exist_ok=True)
    while True:
        job = ai.claim(cfg)
        if job is None:
            return
        jid = job["id"]
        log = logs/("%d.log" % jid)
        try:
            ai.update(cfg, jid, message="Préparation", progress=1)
            if job["kind"] == "install":
                ai.update(cfg, jid, message="Installation des dépendances CUDA et Diffusers")
                install(cfg, log)
            else:
                env = ai.child_env()
                env.update(PYTHONUNBUFFERED="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
                if job["kind"] == "generate":
                    gpu = ai.choose_gpu(job["payload"]["profile"], ai.hardware())
                    env.update(CUDA_VISIBLE_DEVICES=gpu, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
                    ai.update(cfg, jid, gpu=gpu)
                else:
                    env["CUDA_VISIBLE_DEVICES"] = ""
                    ai.update(cfg, jid, message="Téléchargement des poids autorisés")
                run_command([str(ai.python_path(cfg)), "-m", "ai_studio.local_ai_worker", str(cfg.root), "--job", str(jid)], log, env=env)
            ai.update(cfg, jid, state="done", progress=100, message="Terminé")
        except Exception as exc:
            with log.open("a", encoding="utf-8") as fh:
                fh.write("\nÉchec du moteur local\n")
            message = "Échec du moteur ; consulte data/local_ai/logs/%d.log" % jid
            ai.update(cfg, jid, state="failed", message=message[:400])


if __name__ == "__main__":
    cfg = config(sys.argv[1])
    from .process_lock import acquire
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    with acquire(cfg.data_dir / "studio.db"), ai.queue_gate(cfg):
        if len(sys.argv) == 4 and sys.argv[2] == "--job":
            sys.exit(child(cfg, int(sys.argv[3])))
        supervise(cfg)
