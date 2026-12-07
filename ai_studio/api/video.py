"""API du tableau de bord : réglages, voix, échantillons et chaînes vidéo.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations


from .common import ApiError


def _video_settings_errors(fn):
    def wrapped(cfg, db, q, *args):
        from .. import video_settings as vs
        try:
            return fn(cfg, db, q, *args)
        except vs.SettingsError as e:
            raise ApiError(400, str(e))
    return wrapped


@_video_settings_errors
def _get_video_settings(cfg, db, q):
    from .. import video_settings as vs
    return vs.status(cfg, db)


@_video_settings_errors
def _get_video_voices(cfg, db, q):
    from .. import video_settings as vs
    return vs.voices(q("provider", "openai"))


@_video_settings_errors
def _get_video_sample(cfg, db, q, name):
    from .. import video_settings as vs
    return vs.sample_file(cfg, name).read_bytes(), "audio/mpeg"


def _video_errors(fn):
    def wrapped(cfg, db, body, *args, **_):
        from .. import video_settings as vs
        from ..video import VideoError
        try:
            return fn(cfg, db, body, *args)
        except (vs.SettingsError, VideoError) as e:
            raise ApiError(400, str(e))
        except Exception as e:                         # budget atteint…
            if type(e).__name__ == "BudgetExceeded":
                raise ApiError(400, str(e))
            raise
    return wrapped


@_video_errors
def _post_video_sample(cfg, db, body):
    from .. import video_settings as vs
    name = vs.sample(cfg, db, str(body.get("channel") or ""), str(body.get("provider") or ""), str(body.get("voice") or ""))
    return {"ok": True, "url": f"/api/video/sample/{name}"}


@_video_errors
def _post_video_channel(cfg, db, body, channel):
    from .. import video_settings as vs
    return {"ok": True, "channel": vs.save_channel(cfg, channel, body), "message": "Réglages enregistrés et appliqués."}


@_video_errors
def _post_video_captures(cfg, db, body):
    from ..captures import CaptureError, capture_app
    try:
        ids = capture_app(cfg, db, echo=lambda *a: None)
    except CaptureError as e:
        raise ApiError(400, f"Captures impossibles : {e}")
    return {"ok": True, "message": f"{len(ids)} capture(s) de l'app prêtes."}


def _post_studio_publication(cfg, db, body, **_):
    """Montage → Centre de décisions (studio_publication) : proposer un export rendu, ou lire l'état des exports."""
    from .. import studio_publication as sp
    from ..studio.models import StudioError
    try:
        return sp.handle(cfg, db, body)
    except sp.Conflict as exc:
        raise ApiError(409, str(exc)[:200]) from None
    except StudioError as exc:
        raise ApiError(getattr(exc, "status", 400), str(exc)[:200]) from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres de publication refusés") from None
