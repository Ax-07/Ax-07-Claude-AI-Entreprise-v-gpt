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
    ai.update(cfg, job["id"], job["claim_token"], message="Chargement du modèle local", progress=2)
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
        ai.update(cfg, job["id"], job["claim_token"], progress=5+int(85*(index+1)/p["steps"]),
                  message="Étape %d/%d" % (index+1,p["steps"]))
        return kwargs

    with torch.inference_mode():
        frames = pipe(prompt=job["payload"]["prompt"], negative_prompt=job["payload"]["negative"],
                      width=p["width"], height=p["height"], num_frames=p["frames"],
                      num_inference_steps=p["steps"], guidance_scale=p["guidance"],
                      generator=torch.Generator(device="cpu").manual_seed(job["payload"]["seed"]),
                      callback_on_step_end=step).frames[0]
    ai.update(cfg, job["id"], job["claim_token"], progress=95, message="Encodage MP4")
    out = ai.root(cfg)/"outputs"
    out.mkdir(exist_ok=True)
    tmp = out/("%d.tmp.mp4" % job["id"])
    export_to_video(frames, str(tmp), fps=ai.MODELS[p["model"]]["fps"])
    if not tmp.is_file() or tmp.stat().st_size == 0:
        raise ai.EngineError("Encodage vidéo incomplet")
    final = out/("%d.mp4" % job["id"])
    if final.exists() or final.is_symlink():
        raise ai.EngineError("Sortie déjà présente : aucun écrasement")
    os.replace(tmp, final)


def child(cfg, jid, token):
    from .process_lock import MaintenanceBusy
    try:
        with ai.worker_access(cfg), ai.child_gate(cfg):
            job = ai.begin_child(cfg, jid, token)
            if job is None:
                return 2
            logs = ai.root(cfg)/"logs"
            logs.mkdir(exist_ok=True)
            log = logs/("%d.log" % jid)
            try:
                if job["kind"] == "install":
                    install(cfg, log)
                elif job["kind"] == "download":
                    download(cfg, job["payload"]["model"])
                elif job["kind"] == "generate":
                    generate(cfg, job)
                else:
                    raise ai.EngineError("Opération inconnue")
                ai.update(cfg, jid, token, state="done", progress=100, message="Terminé")
                return 0
            except Exception:
                # Des descendants non coopératifs peuvent survivre à un échec.
                ai.update(cfg, jid, token, state="interrupted",
                          message="Opération interrompue : vérifier les processus et fichiers avant reprise.")
                return 1
    except MaintenanceBusy:
        return 2


def supervise(cfg):
    from .process_lock import MaintenanceBusy
    try:
        with ai.worker_access(cfg), ai.supervisor_gate(cfg):
            # Un enfant survivant interdit la récupération, même après la mort du parent.
            with ai.child_gate(cfg):
                ai._recover_orphans(cfg)
            _supervise(cfg)
    except MaintenanceBusy:
        return


def _supervise(cfg):
    logs = ai.root(cfg)/"logs"
    logs.mkdir(exist_ok=True)
    while True:
        job = ai.claim(cfg)
        if job is None:
            return
        jid, token = job["id"], job["claim_token"]
        log = logs/("%d.log" % jid)
        launched = False
        try:
            ai.update(cfg, jid, token, message="Préparation", progress=1)
            env = ai.child_env()
            env.update(PYTHONUNBUFFERED="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HQ_LOCAL_JOB_TOKEN=token)
            exe = str(ai.python_path(cfg))
            if job["kind"] == "install":
                exe = sys.executable
                env["CUDA_VISIBLE_DEVICES"] = ""
                ai.update(cfg, jid, token, message="Installation des dépendances CUDA et Diffusers")
            elif job["kind"] == "generate":
                gpu = ai.choose_gpu(job["payload"]["profile"], ai.hardware())
                env.update(CUDA_VISIBLE_DEVICES=gpu, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
                ai.update(cfg, jid, token, gpu=gpu)
            else:
                env["CUDA_VISIBLE_DEVICES"] = ""
                ai.update(cfg, jid, token, message="Téléchargement des poids autorisés")
            launched = True
            run_command([exe, "-m", "ai_studio.local_ai_worker", str(cfg.root), "--job", str(jid)], log, env=env)
            if ai.job_state(cfg, jid) != "done":
                raise ai.EngineError("Le sous-processus n'a pas confirmé sa fin")
        except Exception:
            with log.open("a", encoding="utf-8") as fh:
                fh.write("\nÉchec du moteur local\n")
            if ai.job_state(cfg, jid) == "running":
                ai.update(cfg, jid, token, state="interrupted" if launched else "failed",
                          message="Échec du moteur ; vérifier les processus et data/local_ai/logs/%d.log" % jid)


if __name__ == "__main__":
    cfg = config(sys.argv[1])
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) == 4 and sys.argv[2] == "--job":
        sys.exit(child(cfg, int(sys.argv[3]), os.environ.get("HQ_LOCAL_JOB_TOKEN")))
    elif len(sys.argv) == 3 and sys.argv[2] == "--recover":
        print(json.dumps(ai.recover(cfg)))
    elif len(sys.argv) == 2:
        supervise(cfg)
    else:
        sys.exit(2)
