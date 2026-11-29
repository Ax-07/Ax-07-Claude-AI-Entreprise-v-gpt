"""Studio vidéo : du storyboard JSON à la vidéo MP4, sans coût d'IA (ffmpeg).

L'agent vidéo écrit un storyboard (scènes, textes à l'écran, voix off, sources). Ce module :
1. le valide (format, longueurs, sources des chiffres) et vérifie qu'il ne ressemble pas trop aux vidéos déjà
   produites pour la chaîne : YouTube démonétise les contenus « produits en série » (règle « inauthentic content ») ;
2. fait lire la voix off (tts.py, coût réservé avant l'appel) ;
3. construit chaque scène avec ffmpeg (motion design : textes animés, chiffres, listes, sous-titres incrustés,
   barre de progression), puis assemble et normalise le son ;
4. contrôle le résultat (format, durée, son présent et audible, métadonnées) : contrôle BLOQUANT avant toute
   proposition de publication.

Les vidéos rendues sont rangées dans data/videos/<n>/ (hors de l'espace de travail des agents et hors des
sauvegardes quotidiennes : elles se refont à partir du storyboard). Leur empreinte SHA-256 est enregistrée : ce qui
est publié est exactement ce qui a été contrôlé et validé.

Dépendance externe : ffmpeg (et ffprobe), comme Edge pour les PDF. Windows : `winget install ffmpeg`.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

FORMATS = {"short": (1080, 1920), "long": (1920, 1080)}
SCENE_TYPES = ("title", "points", "stat", "text", "cta", "screen")
FOCUS = {"center": (0.5, 0.5), "top": (0.5, 0.0), "bottom": (0.5, 1.0), "left": (0.0, 0.5), "right": (1.0, 0.5),
         "top-left": (0.0, 0.0), "top-right": (1.0, 0.0), "bottom-left": (0.0, 1.0), "bottom-right": (1.0, 1.0)}
WORDS_PER_SECOND = 2.6          # débit de la voix de synthèse (français), pour estimer avant la synthèse
VOICE_DELAY = 0.25              # silence avant la voix, dans chaque scène
TAIL = 0.45                     # temps de lecture après la voix
FPS = 30

LIMITS = {   # par format : nombre de scènes, mots de voix off, durée finale
    "short": {"scenes": (3, 8), "words": 140, "scene_words": 45, "min_s": 10, "max_s": 60},
    "long": {"scenes": (4, 40), "words": 1600, "scene_words": 90, "min_s": 60, "max_s": 720},
}
TEXT_LIMITS = {"title": 70, "subtitle": 110, "point": 60, "points": 4, "value": 12, "label": 110, "text": 170}
URL_RE = re.compile(r"^https://[^\s/]+\.[^\s]+$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


class VideoError(RuntimeError):
    """Rendu impossible (ffmpeg absent, storyboard invalide, échec d'encodage)."""


# ====================================================================== outils externes
def _which(cfg, name: str) -> str | None:
    forced = cfg.get("video", name, default="") if cfg is not None else ""
    if forced and Path(forced).is_file():
        return forced
    found = shutil.which(name)
    if found:
        return found
    if sys.platform.startswith("win"):
        for cand in windows_candidates(name):
            if cand.is_file():
                return str(cand)
    return None


def windows_candidates(name: str, env=None) -> list[Path]:
    """Emplacements habituels de ffmpeg sous Windows. Le PATH du moteur date de son démarrage : un ffmpeg installé
    ensuite (winget, Chocolatey, Scoop, archive dézippée) n'y figure pas tant que le moteur n'est pas relancé."""
    env = os.environ if env is None else env
    exe = f"{name}.exe"
    out = []
    local, pf, home = env.get("LOCALAPPDATA"), env.get("ProgramFiles"), env.get("USERPROFILE")
    if local:
        out.append(Path(local) / "Microsoft" / "WinGet" / "Links" / exe)
        pk = Path(local) / "Microsoft" / "WinGet" / "Packages"
        if pk.is_dir():                                  # paquet winget « Gyan.FFmpeg » : …\ffmpeg-8.0-full_build\bin
            out += sorted(pk.glob(f"Gyan.FFmpeg*/*/bin/{exe}"), reverse=True)
    if pf:
        out.append(Path(pf) / "WinGet" / "Links" / exe)
        out.append(Path(pf) / "ffmpeg" / "bin" / exe)
    out.append(Path(env.get("ProgramData") or r"C:\ProgramData") / "chocolatey" / "bin" / exe)
    if home:
        out.append(Path(home) / "scoop" / "shims" / exe)
    out.append(Path(r"C:\ffmpeg\bin") / exe)
    return out


_OPTIONS: dict = {}


def _has_option(ffmpeg: str, flt: str, opt: str) -> bool:
    key = (ffmpeg, flt)
    if key not in _OPTIONS:
        try:
            _OPTIONS[key] = _run([ffmpeg, "-hide_banner", "-h", f"filter={flt}"], timeout=30).stdout.decode("utf-8", "replace")
        except VideoError:
            _OPTIONS[key] = ""
    return f" {opt} " in _OPTIONS[key]


def tools_status(cfg) -> dict:
    return {"ffmpeg": _which(cfg, "ffmpeg"), "ffprobe": _which(cfg, "ffprobe"), "font": find_font(cfg)}


def _need(cfg, name: str) -> str:
    p = _which(cfg, name)
    if not p:
        raise VideoError(f"{name} introuvable : installe-le (Windows : `winget install ffmpeg`, puis redémarre le moteur) "
                         f"ou indique son chemin dans config.json (video.{name}).")
    return p


FONT_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\calibrib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def find_font(cfg) -> str | None:
    forced = cfg.get("video", "font", default="") if cfg is not None else ""
    for c in ([forced] if forced else []) + FONT_CANDIDATES:
        if c and Path(c).is_file():
            return c
    return None


def _run(cmd: list, cwd: Path | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    kw = {}
    if sys.platform.startswith("win"):
        kw["creationflags"] = 0x08000000           # CREATE_NO_WINDOW : pas de fenêtre noire pendant le rendu
    try:
        r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        raise VideoError(f"{Path(cmd[0]).name} : délai dépassé ({timeout} s)") from None
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise VideoError(f"{Path(cmd[0]).name} a échoué : " + " | ".join(err[-4:])[:900])
    return r


# ====================================================================== chaînes
def _catalogue_dirs(cfg) -> list[Path]:
    from .config import ROOT
    out = []
    for base in (Path(cfg.root), ROOT):
        d = base / "catalogue" / "chaines"
        if d.is_dir() and d not in out:
            out.append(d)
    return out


def channels(cfg) -> dict[str, dict]:
    """Chaînes définies dans catalogue/chaines/<id>.json (réglages) + <id>.md (ligne éditoriale)."""
    out = {}
    for d in reversed(_catalogue_dirs(cfg)):            # le dossier du projet l'emporte sur celui du code
        for p in sorted(d.glob("*.json")):
            try:
                ch = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ch["id"] = p.stem
            md = p.with_suffix(".md")
            ch["editorial"] = md.read_text(encoding="utf-8") if md.is_file() else ""
            out[p.stem] = ch
    # réglages locaux du propriétaire (config.json > video.channels.<id>, ex. la voix choisie) : ils l'emportent sur les
    # fichiers versionnés, pour qu'un `git pull` ne les écrase jamais
    local = (cfg.get("video", "channels", default={}) or {}) if cfg is not None else {}
    for cid, over in local.items():
        if cid in out and isinstance(over, dict):
            out[cid].update({k: v for k, v in over.items() if k not in ("id", "editorial")})
    return out


def channel(cfg, cid: str) -> dict:
    ch = channels(cfg).get(cid)
    if not ch:
        raise VideoError(f"Chaîne inconnue : « {cid} ». Chaînes : {', '.join(channels(cfg)) or 'aucune'}.")
    return ch


# ====================================================================== storyboard
def slugify(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60] or "video"


def narration_text(sb: dict) -> str:
    return " ".join(str(s.get("narration", "")).strip() for s in sb.get("scenes", []) if isinstance(s, dict)).strip()


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text or ""))


def validate(sb, ch: dict) -> tuple[list[str], list[str]]:
    """Erreurs (bloquantes) et avertissements d'un storyboard, avant toute dépense."""
    errors, warnings = [], []
    if not isinstance(sb, dict):
        return ["le storyboard doit être un objet JSON"], []
    fmt = sb.get("format") or ch.get("format", "short")
    if fmt not in FORMATS:
        errors.append(f"format inconnu « {fmt} » (short ou long)")
        fmt = "short"
    lim = LIMITS[fmt]
    if sb.get("channel") != ch.get("id"):
        errors.append(f"channel doit valoir « {ch.get('id')} »")
    title = str(sb.get("title", "")).strip()
    if not 8 <= len(title) <= 100:
        errors.append("title (titre YouTube) : 8 à 100 caractères")
    if not str(sb.get("description", "")).strip():
        errors.append("description manquante (texte YouTube sous la vidéo)")
    elif len(str(sb["description"])) > 4500:
        errors.append("description trop longue (4 500 caractères max)")
    tags = sb.get("tags", [])
    if not isinstance(tags, list) or len(",".join(map(str, tags))) > 450:
        errors.append("tags : liste de mots-clés, 450 caractères au total au maximum")
    slug = sb.get("slug") or slugify(title)
    if not SLUG_RE.match(slug):
        errors.append("slug : lettres minuscules, chiffres et tirets")
    sources = sb.get("sources", [])
    if not isinstance(sources, list) or any(not URL_RE.match(str(u)) for u in sources):
        errors.append("sources : liste d'adresses https complètes")
        sources = []
    scenes = sb.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return errors + ["scenes : liste de scènes manquante"], warnings
    lo, hi = lim["scenes"]
    if not lo <= len(scenes) <= hi:
        errors.append(f"{len(scenes)} scènes : il en faut entre {lo} et {hi} pour le format {fmt}")
    for i, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            errors.append(f"scène {i} : objet attendu"); continue
        kind = s.get("type")
        if kind not in SCENE_TYPES:
            errors.append(f"scène {i} : type « {kind} » inconnu ({', '.join(SCENE_TYPES)})"); continue
        need = {"title": ["title"], "points": ["title", "points"], "stat": ["value", "label"], "text": ["text"],
                "cta": ["title"], "screen": ["media"]}[kind]
        for k in need:
            if not s.get(k):
                errors.append(f"scène {i} ({kind}) : champ « {k} » manquant")
        for k in ("title", "subtitle", "label", "text", "value"):
            v = s.get(k)
            if v is not None and len(str(v)) > TEXT_LIMITS[k]:
                errors.append(f"scène {i} : « {k} » trop long ({len(str(v))} > {TEXT_LIMITS[k]} caractères) : l'écran doit se lire d'un coup d'œil")
        if kind == "points":
            pts = s.get("points") or []
            if not isinstance(pts, list) or not 1 <= len(pts) <= TEXT_LIMITS["points"]:
                errors.append(f"scène {i} : 1 à {TEXT_LIMITS['points']} points")
            elif any(len(str(p)) > TEXT_LIMITS["point"] for p in pts):
                errors.append(f"scène {i} : chaque point fait {TEXT_LIMITS['point']} caractères au maximum")
        if kind == "screen":
            if not isinstance(s.get("media"), int) or isinstance(s.get("media"), bool):
                errors.append(f"scène {i} (screen) : « media » doit être le numéro d'une image de list_media")
            if s.get("focus") is not None and s.get("focus") not in FOCUS:
                errors.append(f"scène {i} : focus inconnu ({', '.join(FOCUS)})")
            z = s.get("zoom", 1.25)
            if not isinstance(z, (int, float)) or not 1.0 <= z <= 1.8:
                errors.append(f"scène {i} : zoom entre 1.0 et 1.8")
        if kind == "stat" and not sources:
            errors.append(f"scène {i} : un chiffre doit être sourcé (ajoute l'adresse de la source dans sources)")
        w = _words(s.get("narration", ""))
        if w == 0:
            errors.append(f"scène {i} : narration (voix off) manquante")
        elif w > lim["scene_words"]:
            errors.append(f"scène {i} : voix off trop longue ({w} mots, {lim['scene_words']} max)")
    total = _words(narration_text(sb))
    if total > lim["words"]:
        errors.append(f"voix off trop longue : {total} mots pour {lim['words']} max (format {fmt}, {lim['max_s']} s)")
    est = estimate_seconds(sb)
    if est < lim["min_s"]:
        warnings.append(f"vidéo courte : environ {est:.0f} s estimées")
    if scenes and isinstance(scenes[-1], dict) and scenes[-1].get("type") != "cta":
        warnings.append("la dernière scène n'est pas un appel à l'action (cta)")
    return errors, warnings


def check_medias(db, sb: dict) -> tuple[list[str], dict]:
    """Images des scènes « screen » : seulement des images APPROUVÉES et intactes (médiathèque). Renvoie les erreurs et
    {numéro: (fichier, largeur, hauteur)} pour le montage."""
    from .medias import get_approved
    errors, files = [], {}
    for i, sc in enumerate(sb.get("scenes", []), 1):
        if isinstance(sc, dict) and sc.get("type") == "screen":
            m = get_approved(db, sc.get("media"))
            if not m:
                errors.append(f"scène {i} : image n°{sc.get('media')} inconnue, non validée ou modifiée (list_media)")
            else:
                files[m["id"]] = (m["file"], m["width"] or 1600, m["height"] or 1000)
    return errors, files


def estimate_seconds(sb: dict) -> float:
    return sum(max(2.5, VOICE_DELAY + _words(s.get("narration", "")) / WORDS_PER_SECOND + TAIL)
               for s in sb.get("scenes", []) if isinstance(s, dict))


def sequence(sb: dict) -> str:
    return "-".join(str(s.get("type")) for s in sb.get("scenes", []) if isinstance(s, dict))


def variety(db, sb: dict, slug: str) -> tuple[list[str], list[str]]:
    """Compare avec les vidéos déjà faites pour la chaîne (autres sujets) : sujet, texte et modèle de montage."""
    errors, warnings = [], []
    rows = db.q("SELECT id, slug, title, narration, sequence FROM videos WHERE channel=? AND slug!=? "
                "AND status IN ('rendered','proposed','published') ORDER BY id DESC LIMIT 60", (sb.get("channel"), slug))
    title, text = str(sb.get("title", "")).lower(), narration_text(sb).lower()
    for r in rows:
        if difflib.SequenceMatcher(None, title, (r["title"] or "").lower()).ratio() >= 0.8:
            errors.append(f"sujet déjà traité : vidéo n°{r['id']} « {r['title']} » (titre presque identique)")
        elif text and difflib.SequenceMatcher(None, text, (r["narration"] or "").lower()).ratio() >= 0.6:
            errors.append(f"voix off trop proche de la vidéo n°{r['id']} « {r['title']} » : YouTube démonétise les "
                          "contenus répétitifs ; apporte un angle, des faits et des exemples nouveaux")
    last = [r["sequence"] for r in rows[:3]]
    if len(last) == 3 and all(s == sequence(sb) for s in last):
        errors.append("même enchaînement de scènes que les 3 dernières vidéos : varie la structure (types et ordre des "
                      "scènes), sinon la chaîne ressemble à une production en série")
    elif last and last[0] == sequence(sb):
        warnings.append("même enchaînement de scènes que la vidéo précédente : pense à varier")
    return errors, warnings


# ====================================================================== mise en page
def _hex(c: str, default: str) -> str:
    c = str(c or "").strip()
    return c if re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else default


def _wrap(text: str, fs: int, width: int) -> list[str]:
    per_line = max(8, int(width / (0.56 * fs)))
    return textwrap.wrap(" ".join(str(text).split()), per_line) or [""]


def _fit(text: str, fs: int, width: int, max_lines: int, min_fs: int) -> tuple[int, list[str]]:
    while True:
        lines = _wrap(text, fs, width)
        if len(lines) <= max_lines or fs <= min_fs:
            return fs, lines[:max_lines]
        fs = int(fs * 0.9)


def caption_chunks(text: str, max_words: int = 6, max_chars: int = 34) -> list[str]:
    out, cur = [], []
    for w in str(text).split():
        if cur and (len(cur) >= max_words or len(" ".join(cur + [w])) > max_chars):
            out.append(" ".join(cur)); cur = []
        cur.append(w)
        if re.search(r"[.!?;:]$", w):
            out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def caption_timing(text: str, start: float, voice: float) -> list[tuple[float, float, str]]:
    chunks = caption_chunks(text)
    total = sum(len(c) + 1 for c in chunks) or 1
    t, out = start, []
    for c in chunks:
        d = voice * (len(c) + 1) / total
        out.append((t, t + d, c)); t += d
    return out


class _Scene:
    """Construit la chaîne de filtres ffmpeg d'une scène (textes dans des fichiers : aucun échappement fragile)."""

    def __init__(self, workdir: Path, idx: int, W: int, H: int, theme: dict, y_align: bool = True):
        self.dir, self.idx, self.W, self.H, self.t, self.y_align = workdir, idx, W, H, theme, y_align
        self.S = min(W, H) / 1080
        self.filters: list[str] = []
        self.n = 0

    def _file(self, text: str) -> str:
        self.n += 1
        name = f"s{self.idx}_{self.n}.txt"
        (self.dir / name).write_text(text, encoding="utf-8")
        return name

    def text(self, text: str, fs: int, y: float, color: str, appear: float = 0.0, x: str = "(w-text_w)/2",
             slide: bool = True, enable: str = "", box: str = "") -> None:
        a = f"min(1,max(0,(t-{appear:.3f})/0.35))"
        ypos = f"{y:.0f}+{30 * self.S:.0f}*(1-{a})" if slide else f"{y:.0f}"
        # expansion=none : un « % » du texte (ex. « 46 % ») ne doit pas être lu comme une variable de drawtext ;
        # y_align=font : même ligne de base quelles que soient les lettres (sinon les lignes « dansent »).
        opts = ["fontfile=font.ttf", f"textfile={self._file(text)}", "expansion=none", f"fontsize={fs}",
                f"fontcolor={color}", f"x='{x}'", f"y='{ypos}'", f"alpha='{a}'"] + (["y_align=font"] if self.y_align else [])
        if box:
            opts += ["box=1", f"boxcolor={box}", f"boxborderw={int(18 * self.S)}"]
        if enable:
            opts.append(f"enable='{enable}'")
        self.filters.append("drawtext=" + ":".join(opts))

    def lines(self, lines: list[str], fs: int, y: float, color: str, appear: float, x: str = "(w-text_w)/2") -> float:
        lh = fs * 1.22
        for k, ln in enumerate(lines):
            self.text(ln, fs, y + k * lh, color, appear + 0.08 * k, x=x)
        return y + len(lines) * lh

    def box(self, x, y, w, h, color: str) -> None:
        self.filters.append(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={color}:t=fill")


def scene_filters(sc: _Scene, scene: dict, dur: float, voice: float, offset: float, total: float, brand: str) -> str:
    W, H, S, th = sc.W, sc.H, sc.S, sc.t
    fg, accent, muted = th["text"], th["accent"], th["muted"]
    width = int(W * 0.84)
    kind = scene["type"]
    # décor : bandeau de marque, filet d'accent, barre de progression de la vidéo entière
    sc.box(0, 0, W, int(10 * S), accent + "@0.9")
    sc.text(brand.upper(), int(34 * S), H * 0.06, accent, 0, slide=False)
    top = H * (0.22 if H > W else 0.16)
    if kind == "title":
        fs, ls = _fit(scene["title"], int(100 * S), width, 4, int(64 * S))
        y = sc.lines(ls, fs, H * (0.33 if H > W else 0.28), fg, 0.1)
        sc.box(int((W - 160 * S) / 2), int(y + 24 * S), int(160 * S), int(8 * S), accent)
        if scene.get("subtitle"):
            fs2, l2 = _fit(scene["subtitle"], int(56 * S), width, 3, int(40 * S))
            sc.lines(l2, fs2, y + 70 * S, muted, 0.6)
    elif kind == "points":
        fs, ls = _fit(scene["title"], int(76 * S), width, 3, int(54 * S))
        y = sc.lines(ls, fs, top, fg, 0.05) + 60 * S
        pts = [str(p) for p in scene["points"]]
        step = (max(0.5, voice) * 0.85) / (len(pts) + 1)
        for k, p in enumerate(pts):
            appear = VOICE_DELAY + step * (k + 1)
            fsp, lp = _fit(p, int(56 * S), int(width - 110 * S), 3, int(42 * S))
            sc.text(str(k + 1), int(64 * S), y, accent, appear, x=f"{int(W * 0.08)}")
            y = sc.lines(lp, fsp, y, fg, appear, x=f"{int(W * 0.08 + 90 * S)}") + 34 * S
    elif kind == "stat":
        fsv, lv = _fit(scene["value"], int(230 * S), width, 1, int(120 * S))
        sc.lines(lv, fsv, H * (0.30 if H > W else 0.24), accent, 0.1)
        fs, ls = _fit(scene["label"], int(60 * S), width, 4, int(44 * S))
        sc.lines(ls, fs, H * (0.30 if H > W else 0.24) + fsv * 1.3, fg, 0.5)
        if scene.get("source_label"):
            sc.text("Source : " + str(scene["source_label"])[:60], int(30 * S), H * (0.64 if H > W else 0.70), muted, 0.8, slide=False)
    elif kind == "text":
        fs, ls = _fit(scene["text"], int(70 * S), width, 6, int(48 * S))
        sc.lines(ls, fs, H * (0.30 if H > W else 0.25), fg, 0.1)
    elif kind == "screen":
        panel = screen_panel(W, H, scene.get("_img_size") or (1600, 1000))
        px, py, pw, ph = panel
        if scene.get("title"):
            fs, ls = _fit(scene["title"], int(66 * S), width, 2, int(48 * S))
            sc.lines(ls, fs, py - (len(ls) * fs * 1.22) - 40 * S, fg, 0.05)
        border = max(4, int(6 * S))
        sc.box(px - border, py - border, pw + 2 * border, ph + 2 * border, accent + "@0.55")
    elif kind == "cta":
        fs, ls = _fit(scene["title"], int(86 * S), width, 4, int(56 * S))
        y0 = H * (0.30 if H > W else 0.25)
        sc.box(int(W * 0.06), int(y0 - 50 * S), int(W * 0.88), int(len(ls) * fs * 1.22 + 100 * S), accent + "@0.16")
        y = sc.lines(ls, fs, y0, fg, 0.1)
        if scene.get("subtitle"):
            fs2, l2 = _fit(scene["subtitle"], int(56 * S), width, 3, int(40 * S))
            sc.lines(l2, fs2, y + 80 * S, accent, 0.5)
    # sous-titres de la voix off (la plupart des Shorts sont regardés sans le son)
    cap_fs, cap_y = int(50 * S), H * (0.78 if H > W else 0.84)
    for a, b, c in caption_timing(scene.get("narration", ""), VOICE_DELAY, voice):
        sc.text(c, cap_fs, cap_y, "white", a, slide=False, enable=f"between(t,{a:.3f},{b:.3f})", box="black@0.55")
    # barre de progression de la vidéo entière (overlay : drawbox ne recalcule pas sa position à chaque image)
    bh = max(6, int(12 * S))
    fade = min(0.25, dur / 4)
    head = f"[0:v]{','.join(sc.filters)}[base];"
    if kind == "screen":                    # capture : zoom lent vers la zone utile (effet « Ken Burns »), fondu d'entrée
        px, py, pw, ph = screen_panel(W, H, scene.get("_img_size") or (1600, 1000))
        fx, fy = FOCUS.get(scene.get("focus") or "center", FOCUS["center"])
        z = float(scene.get("zoom", 1.25))
        frames = max(1, int(dur * FPS))
        head = (f"[0:v]{','.join(sc.filters)}[b0];[2:v]scale={pw * 2}:{ph * 2},setsar=1,"
                f"zoompan=z='1+{z - 1:.3f}*on/{frames}':x='(iw-iw/zoom)*{fx}':y='(ih-ih/zoom)*{fy}':d=1:s={pw}x{ph}:fps={FPS},"
                f"format=rgba,fade=t=in:st=0.1:d=0.4:alpha=1[shot];[b0][shot]overlay=x={px}:y={py}:shortest=1[base];")
    return (head + f"color=c={accent}:s={W}x{bh}:r={FPS}:d={dur:.3f}[bar];"
            f"[base][bar]overlay=x='-{W}+{W}*({offset:.3f}+t)/{total:.3f}':y={H - bh}:eval=frame,"
            f"fade=t=in:st=0:d={fade:.2f},fade=t=out:st={dur - fade:.3f}:d={fade:.2f},format=yuv420p[v]")


def screen_panel(W: int, H: int, img: tuple) -> tuple[int, int, int, int]:
    """Cadre de la capture : (x, y, largeur, hauteur), au ratio de l'image, entre le titre et les sous-titres."""
    iw, ih = img if img and img[0] and img[1] else (1600, 1000)
    vertical = H > W
    pw = int(W * (0.90 if vertical else 0.56))
    max_h = int(H * (0.40 if vertical else 0.60))
    ph = int(pw * ih / iw)
    if ph > max_h:
        ph, pw = max_h, int(max_h * iw / ih)
    pw, ph = pw - pw % 2, ph - ph % 2
    return (W - pw) // 2, int(H * (0.32 if vertical else 0.20)), pw, ph


# ====================================================================== rendu
def theme_of(ch: dict, sb: dict) -> dict:
    t = {**(ch.get("theme") or {}), **(sb.get("theme") or {})}
    return {"bg": _hex(t.get("bg"), "#0B1020"), "text": _hex(t.get("text"), "#F4F6FF"),
            "accent": _hex(t.get("accent"), "#22D3EE"), "muted": _hex(t.get("muted"), "#AAB4D8")}


def media_duration(cfg, path: Path) -> float:
    r = _run([_need(cfg, "ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)])
    try:
        return float(r.stdout.decode().strip())
    except ValueError:
        raise VideoError(f"durée illisible : {path.name}") from None


def render(cfg, sb: dict, ch: dict, out_dir: Path, speak=None, media_files: dict | None = None) -> dict:
    """Rend la vidéo dans out_dir. speak(texte, scène, fichier_mp3) produit la voix off (None = vidéo muette, refusée
    au contrôle mais utile pour un aperçu). Renvoie les informations du rendu."""
    ffmpeg = _need(cfg, "ffmpeg")
    y_align = _has_option(ffmpeg, "drawtext", "y_align")       # ffmpeg 6.1 ou plus récent
    font = find_font(cfg)
    if not font:
        raise VideoError("aucune police trouvée : indique un fichier .ttf dans config.json (video.font)")
    fmt = sb.get("format") or ch.get("format", "short")
    W, H = FORMATS[fmt]
    th = theme_of(ch, sb)
    brand = str(ch.get("brand") or ch.get("name") or "")[:40]
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "travail"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    shutil.copyfile(font, work / "font.ttf")
    # 1) voix off scène par scène (sa durée fixe celle de la scène)
    plan = []
    for i, s in enumerate(sb["scenes"]):
        text = " ".join(str(s.get("narration", "")).split())
        mp3 = work / f"voix{i}.mp3"
        voice = 0.0
        if speak and text:
            speak(text, i, mp3)
            voice = media_duration(cfg, mp3)
        else:
            voice = _words(text) / WORDS_PER_SECOND
        plan.append({"scene": s, "voice": voice, "mp3": mp3 if (speak and text) else None,
                     "dur": round(max(2.5, VOICE_DELAY + voice + TAIL), 3)})
    total = sum(p["dur"] for p in plan)
    # 2) une vidéo par scène
    offset, parts, srt = 0.0, [], []
    for i, p in enumerate(plan):
        scene = dict(p["scene"])
        img = None
        if scene["type"] == "screen":
            f, iw, ih = (media_files or {}).get(scene.get("media"), (None, 0, 0))
            if not f or not Path(f).is_file():
                raise VideoError(f"scène {i + 1} : image n°{scene.get('media')} introuvable")
            img = f"img{i}{Path(f).suffix.lower()}"
            shutil.copyfile(f, work / img)
            scene["_img_size"] = (iw, ih)
        p = {**p, "scene": scene}
        sc = _Scene(work, i, W, H, th, y_align)
        vf = scene_filters(sc, p["scene"], p["dur"], p["voice"], offset, total, brand)
        if len(vf) > 28000:
            raise VideoError(f"scène {i + 1} trop chargée (texte trop long)")
        cmd = [ffmpeg, "-y", "-hide_banner", "-f", "lavfi", "-i", f"color=c={th['bg']}:s={W}x{H}:r={FPS}:d={p['dur']:.3f}"]
        if p["mp3"]:
            cmd += ["-i", p["mp3"].name]
            af = f"[1:a]aresample=48000,aformat=channel_layouts=stereo,adelay={int(VOICE_DELAY * 1000)}:all=1,apad[a]"
        else:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            af = "[1:a]anull[a]"
        if img:
            cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{p['dur']:.3f}", "-i", img]
        cmd += ["-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]", "-t", f"{p['dur']:.3f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(FPS), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", f"part{i}.mp4"]
        _run(cmd, cwd=work)
        parts.append(f"part{i}.mp4")
        for a, b, c in caption_timing(p["scene"].get("narration", ""), VOICE_DELAY, p["voice"]):
            srt.append((offset + a, offset + b, c))
        offset += p["dur"]
    (work / "liste.txt").write_text("".join(f"file '{n}'\n" for n in parts), encoding="utf-8")
    # 3) assemblage, son normalisé (-14 LUFS, niveau des plateformes), lecture rapide en ligne (faststart)
    final = out_dir / "video.mp4"
    audio = (["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
             if speak else ["-c:a", "copy"])
    _run([ffmpeg, "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", "liste.txt", "-c:v", "copy", *audio,
          "-movflags", "+faststart", str(final.resolve())], cwd=work)
    _run([ffmpeg, "-y", "-hide_banner", "-ss", f"{min(1.5, total / 3):.2f}", "-i", str(final.resolve()),
          "-frames:v", "1", "-vf", f"scale={W // 3}:-2", str((out_dir / "apercu.jpg").resolve())], cwd=work)
    (out_dir / "sous-titres.srt").write_text(_srt(srt), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return {"file": final, "format": fmt, "width": W, "height": H, "duration": round(total, 2), "voice": bool(speak)}


def _srt(items) -> str:
    def ts(x: float) -> str:
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "".join(f"{k}\n{ts(a)} --> {ts(b)}\n{c}\n\n" for k, (a, b, c) in enumerate(items, 1))


# ====================================================================== contrôle qualité (bloquant)
def probe(cfg, path: Path) -> dict:
    r = _run([_need(cfg, "ffprobe"), "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)])
    return json.loads(r.stdout.decode("utf-8", "replace"))


def mean_volume(cfg, path: Path) -> float | None:
    r = _run([_need(cfg, "ffmpeg"), "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"])
    m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", r.stderr.decode("utf-8", "replace"))
    if not m:
        return None
    return float("-inf") if m.group(1) == "-inf" else float(m.group(1))


def check(cfg, path: Path, fmt: str, require_voice: bool = True) -> dict:
    """Contrôle technique de la vidéo finale. errors non vide = publication impossible."""
    errors, warnings = [], []
    path = Path(path)
    if not path.is_file():
        return {"errors": ["fichier vidéo introuvable"], "warnings": [], "info": {}}
    info = probe(cfg, path)
    v = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    dur = float(info.get("format", {}).get("duration") or 0)
    W, H = FORMATS.get(fmt, FORMATS["short"])
    lim = LIMITS.get(fmt, LIMITS["short"])
    out = {"duration": round(dur, 2), "size_mb": round(path.stat().st_size / 1e6, 2)}
    if not v:
        errors.append("aucune piste vidéo")
    else:
        out["resolution"] = f"{v[0].get('width')}x{v[0].get('height')}"
        if (v[0].get("width"), v[0].get("height")) != (W, H):
            errors.append(f"résolution {out['resolution']} au lieu de {W}x{H}")
        if v[0].get("codec_name") != "h264":
            errors.append(f"codec vidéo {v[0].get('codec_name')} (h264 attendu)")
    if dur > lim["max_s"]:
        errors.append(f"durée {dur:.1f} s : {lim['max_s']} s au maximum pour le format {fmt} — raccourcis la voix off")
    if dur < lim["min_s"]:
        errors.append(f"durée {dur:.1f} s : {lim['min_s']} s au minimum")
    if not a:
        errors.append("aucune piste audio")
    else:
        mv = mean_volume(cfg, path)
        out["mean_volume_db"] = mv
        if require_voice and (mv is None or mv < -45):
            errors.append("son absent ou inaudible : la voix off n'a pas été produite")
    return {"errors": errors, "warnings": warnings, "info": out}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def videos_dir(cfg) -> Path:
    return Path(cfg.data_dir) / "videos"            # hors de data/workspace : les agents ne peuvent pas modifier un rendu
