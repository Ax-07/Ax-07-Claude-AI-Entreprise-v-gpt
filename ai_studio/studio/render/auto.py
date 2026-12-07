"""Rendu automatique des exports du montage, dans la fenêtre du moteur (lot 7).

Un fil `exports-montage` relève la file toutes les `studio.render_poll_seconds` et rend un export à la fois
(`worker.run_one` : verrou exclusif, droits revérifiés, FFmpeg confiné, résultat validé). Plafond quotidien
`studio.auto_render_max_per_day`. À l'arrêt du moteur (Ctrl+C, fenêtre de maintenance), le rendu en cours est
interrompu proprement : FFmpeg arrêté et confirmé, export marqué en échec avec un motif clair, rien n'est publié.
Un export resté « en cours » après un arrêt brutal n'est jamais repris en silence : la récupération reste
manuelle (`render-recover --confirmed-stopped`), le fil le signale une fois au journal et attend.
"""
from datetime import datetime
import logging
from pathlib import Path
import threading

from ..models import Conflict

LOG = logging.getLogger(__name__)
RECOVER_HINT = ("Export interrompu par un arrêt brutal : vérifier qu'aucun FFmpeg ne tourne, puis "
                "`python -m ai_studio.studio --data-dir data render-recover --confirmed-stopped`")


def settings(cfg) -> dict:
    return {"enabled": cfg.get("studio", "auto_render", default=True) is not False,
            "poll": max(2, int(cfg.get("studio", "render_poll_seconds", default=10) or 10)),
            "max_per_day": max(0, int(cfg.get("studio", "auto_render_max_per_day", default=20) or 0))}


def started_today(queue) -> int:
    day = datetime.now().astimezone().date().isoformat()
    return sum(1 for job in queue.list() if (job.get("started") or "")[:10] == day)


class AutoRender:
    def __init__(self, cfg, log=None):
        self.cfg, self.log = cfg, log or (lambda kind, text: None)
        self.stop_event = threading.Event()
        self.thread = None
        self.notice = ""  # dernier motif signalé, pour ne pas le répéter à chaque relevé

    def signal(self, text, kind="export"):
        if text != self.notice:
            self.notice = text
            self.log(kind, text)

    def step(self) -> dict | None:
        """Un relevé : rend au plus un export. Retourne le job terminé, sinon None."""
        from ..cooperation import access
        from ..repository import Store
        from .jobs import Queue
        from .worker import run_one
        conf = settings(self.cfg)
        if not conf["enabled"] or self.stop_event.is_set():
            return None
        # Rien n'a jamais été mis en file : ne rien ouvrir ni créer (base scellée P4, profils sans montage).
        if not (Path(self.cfg.data_dir) / "studio-arrangement" / "exports.sqlite3").is_file():
            return None
        with access(self.cfg):
            queue = Queue(Store(self.cfg))
            if not any(j["status"] == "queued" for j in queue.list()):
                return None
            if started_today(queue) >= conf["max_per_day"]:
                self.signal(f"Rendu automatique en pause : plafond de {conf['max_per_day']} export(s) par jour atteint")
                return None
            try:
                job = run_one(self.cfg, queue, should_stop=self.stop_event.is_set)
            except Conflict as e:
                # Autre worker actif (commande manuelle) ou export interrompu à récupérer à la main.
                self.signal(RECOVER_HINT if "interrompu" in str(e) else f"Rendu automatique en attente : {e}")
                return None
        if job:
            self.notice = ""
            done = job["status"] == "succeeded"
            self.log("export", f"Export du montage {job['id'][:8]} ({job['profile']}) "
                     + ("rendu : exports/" + job["result"]["filename"] if done else f"en échec : {job.get('error') or job['status']}"))
        return job

    def loop(self):
        while not self.stop_event.is_set():
            try:
                busy = self.step() is not None
            except Exception as e:  # défaut local (disque, verrou…) : journalisé, nouvel essai plus tard
                LOG.error("Rendu automatique : %s", type(e).__name__)
                self.signal(f"Rendu automatique interrompu ({type(e).__name__}), nouvel essai dans 1 min", "error")
                self.stop_event.wait(60)
                continue
            self.stop_event.wait(0 if busy else settings(self.cfg)["poll"])

    def start(self):
        if not settings(self.cfg)["enabled"]:
            return None
        self.thread = threading.Thread(target=self.loop, name="exports-montage", daemon=True)
        self.thread.start()
        return self.thread

    def stop(self, timeout=60.0):
        """Interrompt le rendu en cours (arrêt confirmé de FFmpeg) et attend la fin du fil."""
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join(timeout)
        return self.thread is None or not self.thread.is_alive()
