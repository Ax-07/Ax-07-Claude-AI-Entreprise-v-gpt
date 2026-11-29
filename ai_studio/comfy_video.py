"""Strict loopback adapter for an existing, owner-operated ComfyUI instance.
No arbitrary workflow, URL, filesystem path or installation through HTTP.
"""
from __future__ import annotations

import http.client
import json
import re
import time
import uuid
from urllib.parse import urlencode

MAX_JSON = 16 * 1024 * 1024
MAX_VIDEO = 100 * 1024 * 1024
WEIGHTS = {
    "unet": ("UNETLoader", "unet_name", "wan2.2_ti2v_5B_fp16.safetensors"),
    "clip": ("CLIPLoader", "clip_name", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
    "vae": ("VAELoader", "vae_name", "wan2.2_vae.safetensors"),
}
MODEL_WEIGHTS = {
    "wan22-5b-fp16": WEIGHTS,
    "wan22-5b": {**WEIGHTS, "unet": ("UnetLoaderGGUF", "unet_name", "Wan2.2-TI2V-5B-Q4_K_M.gguf")},
}
CORE = ("CLIPTextEncode", "ModelSamplingSD3", "Wan22ImageToVideoLatent", "KSampler",
        "VAEDecode", "CreateVideo", "SaveVideo")
PORTS = (8000, 8188, 8191)


class ComfyError(ValueError):
    pass


def request(port, path, payload=None, *, binary=False, timeout=5):
    if type(port) is not int or port not in PORTS:
        raise ComfyError("Port local non autorisé")
    # http.client does not follow redirects, consult proxy variables or resolve arbitrary hosts.
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("POST" if payload is not None else "GET", path,
                  body=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type": "application/json"} if payload is not None else {})
        r = c.getresponse()
        if r.status != 200:
            raise ComfyError("ComfyUI : HTTP %d sur %s" % (r.status, path.split("?")[0]))
        limit = MAX_VIDEO if binary else MAX_JSON
        data = r.read(limit + 1)
        if len(data) > limit:
            raise ComfyError("Réponse ComfyUI trop volumineuse")
        if binary:
            return data
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ComfyError("Réponse ComfyUI inattendue")
        return value
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError) as exc:
        raise ComfyError("Connexion ComfyUI impossible sur 127.0.0.1:%d" % port) from exc
    finally:
        c.close()


def choices(nodes, node, key):
    field = nodes.get(node, {}).get("input", {}).get("required", {}).get(key, [])
    if field and isinstance(field[0], list):
        return [x for x in field[0] if isinstance(x, str)]
    # Current node schemas also expose dynamic combo options.
    if field and field[0] == "COMBO" and len(field) > 1:
        return [x for x in field[1].get("options", []) if isinstance(x, str)]
    return []


def safe_image(name):
    if not isinstance(name, str) or not 1 <= len(name) <= 240 or ":" in name or "\x00" in name or name.startswith(("/", "\\")):
        return False
    parts = name.replace("\\", "/").split("/")
    return all(p not in ("", ".", "..") and not p.endswith((" ", ".")) for p in parts) and parts[-1].lower().endswith((".png", ".jpg", ".jpeg", ".webp"))


def inspect(port, model="wan22-5b-fp16"):
    if model not in MODEL_WEIGHTS:
        raise ComfyError("Modèle non autorisé")
    weights = MODEL_WEIGHTS[model]
    stats = request(port, "/system_stats")
    nodes = request(port, "/object_info")
    missing = [n for n in CORE if n not in nodes]
    found = {}
    components = []
    for role, (node, field, filename) in weights.items():
        # Only the exact known files, optionally within a registered model subdirectory.
        matches = [x for x in choices(nodes, node, field)
                   if x.replace("\\", "/").split("/")[-1].casefold() == filename.casefold()
                   and not x.startswith(("/", "\\")) and ":" not in x
                   and all(p not in ("", ".", "..") for p in x.replace("\\", "/").split("/"))]
        if len(matches) == 1:
            found[role] = matches[0]
        components.append({"role": role, "filename": filename, "available": len(matches) == 1,
                           "reason": "OK" if len(matches) == 1 else ("Plusieurs fichiers homonymes" if matches else "Nœud ou fichier absent")})
    # SaveVideo uses a dynamic combo in recent versions; older versions expose codec directly.
    schema = nodes.get("SaveVideo", {}).get("input", {}).get("required", {})
    codec_key = "format.codec" if "codec" not in schema else "codec"
    latent = nodes.get("Wan22ImageToVideoLatent", {}).get("input", {})
    i2v = "LoadImage" in nodes and any("start_image" in latent.get(k,{}) for k in ("required","optional"))
    images = sorted(set(x for x in choices(nodes,"LoadImage","image") if safe_image(x)))[:500] if i2v else []
    return {"connected": True, "ready": not missing and len(found) == len(weights),
            "devices": [{"name": str(d.get("name", ""))[:200], "type": str(d.get("type", ""))[:30]}
                        for d in stats.get("devices", []) if isinstance(d, dict)],
            "components": components, "missing_nodes": missing,
            "model": model, "weights": found, "codec_key": codec_key, "i2v": i2v, "images": images}


def bound_gpu(profile, hw, probe):
    # ComfyUI does not expose a dependable physical UUID on all versions. Match only a
    # single CUDA device with a uniquely identifiable physical name; refuse ambiguities.
    devices = probe["devices"]
    if len(devices) != 1 or devices[0]["type"] != "cuda":
        raise ComfyError("ComfyUI doit exposer exactement un GPU CUDA")
    name = devices[0]["name"]
    matches = [g for g in hw["gpus"] if re.search(r"(?<!\w)" + re.escape(g["name"]) + r"(?!\w)", name, re.I)]
    # RTX 3060 is a prefix of RTX 3060 Ti; prefer the longest full physical name.
    if matches:
        longest = max(len(g["name"]) for g in matches)
        matches = [g for g in matches if len(g["name"]) == longest]
    if len(matches) != 1 or matches[0]["uuid"] not in profile["gpus"]:
        raise ComfyError("GPU ComfyUI non identifié de façon unique ou non autorisé")
    g = matches[0]
    minimum = 9000 if profile.get("model") == "wan22-5b-fp16" else 7500
    if (g.get("free_mib") or 0) < minimum:
        raise ComfyError("VRAM libre insuffisante (seuil expérimental : %d MiB)" % minimum)
    if g.get("temperature") is None or g["temperature"] >= 82:
        raise ComfyError("Température GPU non mesurable ou trop élevée")
    if g.get("utilization") is None or g["utilization"] > 85:
        raise ComfyError("GPU déjà fortement sollicité")
    if (hw["ram"].get("available_mib") or 0) < 8192:
        raise ComfyError("RAM disponible insuffisante (8 Gio requis avant démarrage)")
    return g["uuid"]


def workflow(profile, weights, prompt, negative, seed, prefix, codec_key="format.codec", image=None):
    # Fixed, reviewed graph based on the official Wan 2.2 5B template.
    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs}
    model = profile.get("model", "wan22-5b-fp16")
    if model not in MODEL_WEIGHTS:
        raise ComfyError("Modèle non autorisé")
    loader = (node("UNETLoader", unet_name=weights["unet"], weight_dtype="default") if model == "wan22-5b-fp16"
              else node("UnetLoaderGGUF", unet_name=weights["unet"]))
    graph = {
        "1": loader,
        "2": node("CLIPLoader", clip_name=weights["clip"], type="wan", device="default"),
        "3": node("VAELoader", vae_name=weights["vae"]),
        "4": node("ModelSamplingSD3", model=["1",0], shift=profile.get("shift", 8.0)),
        "5": node("CLIPTextEncode", clip=["2",0], text=prompt),
        "6": node("CLIPTextEncode", clip=["2",0], text=negative),
        "7": node("Wan22ImageToVideoLatent", vae=["3",0], width=profile["width"],
                  height=profile["height"], length=profile["frames"], batch_size=1),
        "8": node("KSampler", model=["4",0], positive=["5",0], negative=["6",0],
                  latent_image=["7",0], seed=seed, steps=profile["steps"], cfg=profile["guidance"],
                  sampler_name=profile.get("sampler", "euler" if model == "wan22-5b-fp16" else "uni_pc"), scheduler=profile.get("scheduler", "simple"), denoise=1.0),
        "9": node("VAEDecode", samples=["8",0], vae=["3",0]),
        "10": node("CreateVideo", images=["9",0], fps=float(profile.get("fps", 24))),
        "11": node("SaveVideo", video=["10",0], filename_prefix=prefix, format="mp4", **{codec_key:"h264"}),
    }
    if image is not None:
        if not safe_image(image):
            raise ComfyError("Image de départ invalide")
        graph["12"] = node("LoadImage", image=image)
        graph["7"]["inputs"]["start_image"] = ["12", 0]
    return graph


def idle(port):
    q = request(port, "/queue")
    if not all(isinstance(q.get(k), list) for k in ("queue_running", "queue_pending")):
        raise ComfyError("File ComfyUI illisible")
    if q["queue_running"] or q["queue_pending"]:
        raise ComfyError("ComfyUI est occupé : attends la fin des autres opérations")


def video_ref(entry, prefix):
    # Accept exclusively the SaveVideo result produced by our graph and unique prefix.
    out = entry.get("outputs", {}).get("11", {})
    for kind in ("images", "videos", "gifs"):
        for item in out.get(kind, []):
            if not isinstance(item, dict):
                continue
            filename = item.get("filename", "")
            if (isinstance(filename, str) and re.fullmatch(re.escape(prefix) + r"_\d+_?\.mp4", filename)
                    and item.get("subfolder", "") == "" and item.get("type") == "output"):
                return {"filename": filename, "subfolder": "", "type": "output"}
    raise ComfyError("Sortie MP4 attendue introuvable")


def prompt_id(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ComfyError("Identifiant de génération ComfyUI invalide")
