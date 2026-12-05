"""Outils du Studio vidéo : ligne éditoriale, rendu, contrôle et proposition de publication."""
from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

from . import ToolContext, tool, submit_approval
from .core import _safe_path

AI_NOTE = {"fr": "Vidéo réalisée avec l'aide d'outils d'intelligence artificielle (voix de synthèse et montage automatisé), "
                 "relue et validée par un humain avant publication.",
           "en": "Made with the help of AI tools (synthetic voice and automated editing), reviewed and approved by a human "
                 "before publication."}


def _task_id(ctx: ToolContext):
    return ctx.task["id"] if ctx.task is not None else None


def _rows(ctx, channel: str = "", status: str = "", limit: int = 15):
    sql, args = "SELECT * FROM videos WHERE 1=1", []
    if channel:
        sql += " AND channel=?"; args.append(channel)
    if status:
        sql += " AND status=?"; args.append(status)
    return ctx.db.q(sql + " ORDER BY id DESC LIMIT ?", (*args, int(limit)))


def _line(r) -> str:
    extra = f" — {r['url']}" if r["url"] else ""
    dur = f", {r['duration']:.0f} s" if r["duration"] else ""
    return f"n°{r['id']} [{r['status']}] {r['created_at'][:10]} « {r['title']} »{dur}{extra}"


@tool("channel_brief",
      "Fiche d'une chaîne YouTube de l'entreprise : réglages (format, langue, voix), LIGNE ÉDITORIALE à suivre, et vidéos "
      "déjà faites (pour ne jamais refaire un sujet ni copier une structure). Sans argument : liste des chaînes.",
      {"channel": {"type": "string", "description": "identifiant de la chaîne, ex. promo-fr"}})
def channel_brief(ctx: ToolContext, channel: str = "") -> str:
    from ..video import channels, tools_status
    from ..tts import provider_of, voice_of
    chs = channels(ctx.cfg)
    if not channel:
        return "Chaînes : " + ("; ".join(f"{c} ({v.get('name')}, {v.get('language')}, {v.get('format')})" for c, v in chs.items())
                               or "aucune (catalogue/chaines/)")
    ch = chs.get(channel)
    if not ch:
        return f"Chaîne inconnue « {channel} ». Chaînes : {', '.join(chs) or 'aucune'}."
    st = tools_status(ctx.cfg)
    pend = ctx.db.one("SELECT COUNT(*) FROM videos WHERE channel=? AND status='proposed'", (channel,))[0]
    lines = [f"Chaîne {channel} — {ch.get('name')} | langue {ch.get('language', 'fr')} | format {ch.get('format', 'short')} | "
             f"voix {provider_of(ch)}:{voice_of(ch) or '(à choisir)'} | cadence {ch.get('cadence_per_week', 0)}/semaine",
             f"Outils : ffmpeg {'OK' if st['ffmpeg'] else 'ABSENT'}, police {'OK' if st['font'] else 'ABSENTE'} ; "
             f"{pend} vidéo(s) en attente de validation (max {ctx.cfg.get('video', 'max_pending', default=3)}).",
             "", "LIGNE ÉDITORIALE :", ch.get("editorial") or "(aucune : catalogue/chaines/" + channel + ".md)", "",
             "VIDÉOS DÉJÀ FAITES (sujets à ne pas refaire) :"]
    rows = _rows(ctx, channel, limit=30)
    lines += [_line(r) for r in rows if r["status"] not in ("replaced",)] or ["aucune"]
    return "\n".join(lines)


@tool("list_media",
      "Images utilisables dans les vidéos (scène « screen ») : captures de l'app sur données fictives et captures validées "
      "par le propriétaire. Montrer l'app en vrai rend la vidéo concrète et originale : utilise-les quand le sujet s'y "
      "prête (présenter l'entreprise, un service, le suivi des commandes).", {})
def list_media(ctx: ToolContext) -> str:
    from ..medias import approved
    rows = approved(ctx.db)
    if not rows:
        return ("Aucune image validée. Le propriétaire peut lancer `python -m ai_studio captures-app` (captures "
                "automatiques) ou déposer ses captures dans data/medias/a-valider.")
    return "\n".join(f"n°{r['id']} [{'auto, données fictives' if r['source'] == 'auto' else 'propriétaire'}] "
                     f"« {r['title']} » {r['width']}×{r['height']} — {r['description'] or 'sans description'}" for r in rows)


@tool("list_videos", "Vidéos produites (rendues, proposées, publiées, refusées), les plus récentes d'abord.",
      {"channel": {"type": "string"}, "status": {"type": "string", "description": "rendered, proposed, published, rejected, failed"}})
def list_videos(ctx: ToolContext, channel: str = "", status: str = "") -> str:
    rows = _rows(ctx, channel, status, 25)
    return "\n".join(_line(r) for r in rows) or "Aucune vidéo."


def _prune(cfg, db) -> None:
    """Garde les N rendus les plus récents qui ne sont plus utiles (refusés, remplacés, publiés…) ; efface les autres."""
    from ..video import videos_dir
    keep = int(cfg.get("video", "keep_renders", default=30) or 30)
    old = db.q("SELECT id FROM videos WHERE status IN ('failed','replaced','rejected','published') AND file IS NOT NULL "
               "ORDER BY id DESC LIMIT -1 OFFSET ?", (keep,))
    for r in old:
        d = videos_dir(cfg) / str(r["id"])
        if d.is_dir():
            for f in d.rglob("*"):
                try:
                    os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
            shutil.rmtree(d, ignore_errors=True)
        db.run("UPDATE videos SET file=NULL WHERE id=?", (r["id"],))


def _wait_for_tools(ctx, sb: dict, slug: str, storyboard: str, missing: list, tid) -> str:
    """ffmpeg absent : le storyboard (déjà validé) est mis en attente et sera repris automatiquement par le moteur
    dès que les outils seront là. Le propriétaire est prévenu une fois par jour."""
    from .. import notify, video
    from ..db import iso
    ch_id = sb["channel"]
    row = ctx.db.one("SELECT id FROM videos WHERE channel=? AND slug=? AND status='waiting_tools'", (ch_id, slug))
    data = json.dumps(sb, ensure_ascii=False)
    if row:
        ctx.db.run("UPDATE videos SET storyboard=?, storyboard_json=?, title=?, task_id=?, updated_at=? WHERE id=?",
                   (storyboard, data, str(sb["title"]), tid, iso(), row["id"]))
        vid = row["id"]
    else:
        vid = ctx.db.run("INSERT INTO videos(channel, slug, title, format, storyboard, storyboard_json, narration, sequence, "
                         "status, task_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?, 'waiting_tools', ?,?,?)",
                         (ch_id, slug, str(sb["title"]), sb.get("format") or "short", storyboard, data,
                          video.narration_text(sb), video.sequence(sb), tid, iso(), iso()))
    day = iso()[:10]
    if ctx.db.kv_get("video_tools_alert") != day:
        ctx.db.kv_set("video_tools_alert", day)
        notify.send(ctx.cfg, ctx.db, "Studio vidéo : ffmpeg manquant",
                    "Une vidéo attend son montage. Installe ffmpeg : python -m ai_studio installer-ffmpeg")
    ctx.db.log(ctx.agent, "video", f"Vidéo n°{vid} en attente : {', '.join(missing)} introuvable(s)", tid)
    return (f"Storyboard valide, mis en attente (vidéo n°{vid}) : {', '.join(missing)} introuvable(s) sur le PC. "
            "Le propriétaire est prévenu (commande : python -m ai_studio installer-ffmpeg). Le moteur reprendra "
            "automatiquement le rendu dès que ffmpeg sera disponible : termine ta tâche en le signalant, ne relance pas.")


@tool("render_video",
      "Fabrique la vidéo à partir d'un storyboard JSON écrit avec write_file (ex. videos/<slug>/storyboard.json). "
      "Champs : channel, title (titre YouTube), slug, format (short|long), description, tags (liste), sources (URL https "
      "des faits cités), scenes. Chaque scène : type (title | points | stat | text | cta), narration (voix off, phrases "
      "courtes), et selon le type : title (+ subtitle) ; title + points (1 à 4) ; value (ex. « 46 % ») + label "
      "(+ source_label) ; text ; title (+ subtitle) pour l'appel à l'action final ; screen = capture de l'app : media "
      "(numéro donné par list_media) + title, focus facultatif (center, top, bottom, left, right, top-left…) et zoom "
      "(1.0 à 1.8, défaut 1.25) pour attirer l'œil sur la zone dont parle la voix. Le storyboard est vérifié AVANT toute "
      "dépense (longueurs, sources, ressemblance avec les vidéos déjà faites), puis la voix off est synthétisée, la vidéo "
      "montée et contrôlée (durée, son, format). Corrige les erreurs signalées et relance.",
      {"storyboard": {"type": "string", "description": "fichier JSON de l'espace de travail"}}, ["storyboard"])
def render_video(ctx: ToolContext, storyboard: str) -> str:
    from .. import tts, video
    from ..db import iso
    p = _safe_path(ctx, storyboard)
    if not p.is_file():
        return f"Fichier introuvable : {storyboard}"
    try:
        sb = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        return f"JSON invalide dans {storyboard} : {e}. Corrige le fichier (guillemets, virgules) et relance."
    try:
        ch = video.channel(ctx.cfg, str(sb.get("channel", "") if isinstance(sb, dict) else ""))
    except video.VideoError as e:
        return f"Refusé : {e}"
    errors, warnings = video.validate(sb, ch)
    slug = sb.get("slug") or video.slugify(str(sb.get("title", "")))
    media_files = {}
    if not errors:
        e2, w2 = video.variety(ctx.db, sb, slug)
        e3, media_files = video.check_medias(ctx.db, sb)
        errors += e2 + e3; warnings += w2
    if errors:
        return "Storyboard refusé (aucune dépense) :\n- " + "\n- ".join(errors) + (
            "\nAvertissements :\n- " + "\n- ".join(warnings) if warnings else "")
    tid = _task_id(ctx)
    missing = [k for k, v in video.tools_status(ctx.cfg).items() if not v]
    if missing:
        return _wait_for_tools(ctx, sb, slug, storyboard, missing, tid)
    if tid is not None:
        ctx.db.run("UPDATE tasks SET activity='video' WHERE id=? AND activity IS NULL", (tid,))   # coûts : activité vidéo
    fmt = sb.get("format") or ch.get("format", "short")
    now = iso()
    vid = ctx.db.run("INSERT INTO videos(channel, slug, title, format, storyboard, storyboard_json, narration, sequence, "
                     "task_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (ch["id"], slug, str(sb["title"]), fmt, storyboard, json.dumps(sb, ensure_ascii=False),
                      video.narration_text(sb), video.sequence(sb), tid, now, now))
    out_dir = video.videos_dir(ctx.cfg) / str(vid)
    try:
        speak = tts.speaker(ctx.cfg, ctx.db, ctx.agent, tid, ch,
                            narrations=[s.get("narration", "") for s in sb["scenes"]])
        info = video.render(ctx.cfg, sb, ch, out_dir, speak=speak, media_files=media_files)
        res = video.check(ctx.cfg, info["file"], fmt)
    except Exception as e:                       # budget, voix, ffmpeg : rien n'est proposé
        ctx.db.run("UPDATE videos SET status='failed', checks=?, updated_at=? WHERE id=?",
                   (json.dumps({"errors": [str(e)]}, ensure_ascii=False), iso(), vid))
        return f"Rendu de la vidéo n°{vid} impossible : {type(e).__name__} : {e}"
    digest = video.sha256(info["file"])
    for f in out_dir.iterdir():
        os.chmod(f, stat.S_IREAD)                # lecture seule : ce qui sera publié est ce qui a été contrôlé
    status = "failed" if res["errors"] else "rendered"
    ctx.db.run("UPDATE videos SET status=?, file=?, sha256=?, duration=?, checks=?, updated_at=? WHERE id=?",
               (status, str(info["file"]), digest, res["info"].get("duration"), json.dumps(res, ensure_ascii=False), iso(), vid))
    if status == "rendered":                     # les versions précédentes du même sujet ne comptent plus
        ctx.db.run("UPDATE videos SET status='replaced', updated_at=? WHERE channel=? AND slug=? AND id!=? "
                   "AND status IN ('rendered','failed','waiting_tools')", (iso(), ch["id"], slug, vid))
    _prune(ctx.cfg, ctx.db)
    ctx.db.log(ctx.agent, "video", f"Vidéo n°{vid} « {sb['title']} » : {status} ({res['info'].get('duration')} s)", tid)
    i = res["info"]
    head = (f"Vidéo n°{vid} rendue : {i.get('duration')} s, {i.get('resolution')}, {i.get('size_mb')} Mo, "
            f"volume moyen {i.get('mean_volume_db')} dB.")
    if res["errors"]:
        return head + "\nCONTRÔLE ÉCHOUÉ (publication impossible) :\n- " + "\n- ".join(res["errors"]) + \
            "\nCorrige le storyboard (souvent : voix off trop longue) et relance render_video."
    return head + " Contrôle qualité OK." + ("\nAvertissements :\n- " + "\n- ".join(warnings) if warnings else "") + \
        f"\nÉtape suivante : propose_video(video_id={vid}, reason=...)."


@tool("propose_video",
      "Soumet une vidéo rendue et contrôlée à la publication sur YouTube. Elle passe par la relecture juridique puis par la "
      "validation du propriétaire (qui la regarde avant). Les sources et la mention « réalisée avec l'IA » sont ajoutées "
      "automatiquement à la description.",
      {"video_id": {"type": "integer"}, "reason": {"type": "string", "description": "pourquoi ce sujet, pour qui"},
       "publish_at": {"type": "string", "description": "facultatif : date de publication programmée (ISO 8601, UTC)"}},
      ["video_id", "reason"], sensitive=True)
def propose_video(ctx: ToolContext, video_id: int, reason: str, publish_at: str = "") -> str:
    from .. import video
    from ..db import iso
    r = ctx.db.one("SELECT * FROM videos WHERE id=?", (int(video_id),))
    if not r:
        return f"Vidéo n°{video_id} introuvable (list_videos)."
    if r["status"] != "rendered":
        return f"Vidéo n°{video_id} : statut « {r['status']} » — seule une vidéo rendue et contrôlée (rendered) peut être proposée."
    checks = json.loads(r["checks"] or "{}")
    if checks.get("errors"):
        return "Refusé : le contrôle qualité de cette vidéo a échoué. Corrige et refais le rendu."
    f = Path(r["file"] or "")
    if not f.is_file() or video.sha256(f) != r["sha256"]:
        return "Refusé : le fichier vidéo a disparu ou a été modifié depuis le contrôle. Refais le rendu."
    limit = int(ctx.cfg.get("video", "max_pending", default=3) or 3)
    pending = ctx.db.one("SELECT COUNT(*) FROM videos WHERE channel=? AND status='proposed'", (r["channel"],))[0]
    if pending >= limit:
        return (f"Refusé : {pending} vidéo(s) de cette chaîne attendent déjà la validation du propriétaire (max {limit}). "
                "N'en produis pas d'autre avant ses réponses.")
    ch = video.channel(ctx.cfg, r["channel"])
    sb = json.loads(r["storyboard_json"])
    lang = str(ch.get("language", "fr"))[:2]
    desc = str(sb.get("description", "")).strip()
    if ch.get("description_footer"):
        desc += "\n\n" + str(ch["description_footer"]).strip()
    if sb.get("sources"):
        desc += "\n\n" + ("Sources :" if lang == "fr" else "Sources:") + "\n" + "\n".join(f"- {u}" for u in sb["sources"])
    desc += "\n\n" + AI_NOTE.get(lang, AI_NOTE["en"])
    payload = {"video_id": r["id"], "channel": r["channel"], "file": str(f), "sha256": r["sha256"],
               "size_mb": round(f.stat().st_size / 1e6, 2), "duration": r["duration"], "title": str(sb["title"])[:100],
               "description": desc[:5000], "tags": [str(t) for t in sb.get("tags", [])][:30],
               "category_id": str(ch.get("category_id", "27")), "language": lang,
               "privacy": ch.get("privacy", "private"), "token_env": ch.get("token_env", "YOUTUBE_REFRESH_TOKEN"),
               "storyboard": r["storyboard"], "storyboard_snapshot": sb,
               "narration": r["narration"], "publish_at": publish_at.strip()}
    aid = submit_approval(ctx, "propose_video", payload, reason)
    ctx.db.run("UPDATE videos SET status='proposed', approval_id=?, updated_at=? WHERE id=?", (aid, iso(), r["id"]))
    ctx.db.log(ctx.agent, "approval", f"Vidéo n°{r['id']} « {payload['title']} » proposée à la publication (#{aid})", _task_id(ctx))
    return (f"Vidéo n°{r['id']} soumise (demande #{aid}) : relecture juridique, puis validation du propriétaire. "
            "Termine ta tâche : tu seras prévenu de sa décision.")
