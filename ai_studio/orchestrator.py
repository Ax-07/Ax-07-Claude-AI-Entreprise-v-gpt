"""Le cœur qui tourne 24 h/24 : revues d'objectifs par le PDG, exécution des tâches, respect des budgets."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

from . import backup, commerce, notify, security
from .db import iso, now
from .llm import BudgetExceeded, BudgetGuard, LLMError
from .runner import run_task

REVIEW_TEMPLATE = (
    "Objectif #{oid} fixé par le propriétaire : « {text} »\n\n"
    "1. Consulte list_tasks, recall et les fichiers existants pour faire le point.\n"
    "2. Décide des prochaines actions les plus utiles (au maximum 3 nouvelles tâches), en évitant les doublons "
    "avec les tâches déjà en cours.\n"
    "3. Confie-les aux bons agents avec delegate_task (description précise + livrable attendu).\n"
    "4. Si l'objectif est atteint, utilise set_objective_status. Si une décision du propriétaire est nécessaire, "
    "utilise request_owner_decision.\n"
    "5. Termine avec complete_task : point d'avancement en 5 lignes maximum."
)


class Studio:
    def __init__(self, cfg, db, llm, *, isolated_worker_factory=None):
        self.cfg, self.db, self.llm = cfg, db, llm
        # Injection interne uniquement : aucune création de fournisseur réel
        # depuis la configuration pour ce premier banc de qualification.
        self.isolated_worker_factory = isolated_worker_factory
        self.guard = BudgetGuard(cfg, db)
        self._paused_reason = None

    def recover(self) -> None:
        """Récupération exclusive : ne jamais rejouer automatiquement un travail interrompu."""
        from .process_lock import scheduler_gate, task_gate
        with scheduler_gate(self.cfg.db_path), task_gate(self.cfg.db_path, exclusive=True):
            reason = ("Exécution interrompue : vérifier les effets déjà produits et les validations "
                      "avant une relance explicite par le propriétaire.")
            cur = self.db.conn.execute(
                "UPDATE tasks SET status='blocked', updated_at=?, "
                "result=COALESCE(result || char(10) || char(10), '') || ? WHERE status='running'",
                (iso(), reason))
            self.db.conn.commit()
            if cur.rowcount:
                self.db.log("systeme", "start", f"{cur.rowcount} tâche(s) interrompue(s) à vérifier avant relance")
            self.db.log("systeme", "start", "Récupération du serveur individuel"
                        if self.cfg.get("runtime", "selected_text_enabled", default=False) is True
                        else "Démarrage du moteur")

    def _adopt_orphan_storyboards(self) -> None:
        """Storyboards valides écrits avant la mise en attente automatique (ou dont le rendu n'a jamais eu lieu) :
        mis en attente une seule fois, pour que le travail déjà fait (et payé) ne soit pas perdu."""
        import json
        from . import video
        from .db import iso
        base = Path(self.cfg.workspace)
        for f in sorted((base / "videos").glob("*/storyboard.json")) if (base / "videos").is_dir() else []:
            rel = f.relative_to(base).as_posix()
            key = f"video_adopted:{rel}"
            if self.db.kv_get(key) or self.db.one("SELECT 1 FROM videos WHERE replace(storyboard, '\\', '/')=?", (rel,)):
                continue
            self.db.kv_set(key, iso())
            try:
                sb = json.loads(f.read_text(encoding="utf-8"))
                ch = video.channel(self.cfg, str(sb.get("channel", "")))
            except (OSError, ValueError, video.VideoError, AttributeError):
                continue
            slug = sb.get("slug") or video.slugify(str(sb.get("title", "")))
            if video.validate(sb, ch)[0] or video.variety(self.db, sb, slug)[0]:
                continue
            task = self.db.one("SELECT id FROM tasks WHERE agent='video' AND result LIKE ? ORDER BY id DESC LIMIT 1",
                               (f"%{rel}%",))
            self.db.run("INSERT INTO videos(channel, slug, title, format, storyboard, storyboard_json, narration, sequence, "
                        "status, task_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?, 'waiting_tools', ?,?,?)",
                        (ch["id"], slug, str(sb["title"]), sb.get("format") or "short", rel,
                         json.dumps(sb, ensure_ascii=False), video.narration_text(sb), video.sequence(sb),
                         task["id"] if task else None, iso(), iso()))

    def resume_waiting_videos(self) -> int:
        """Storyboards mis en attente faute de ffmpeg : dès que les outils sont là, une tâche (une seule par vidéo)
        demande à l'agent vidéo de faire le rendu et de proposer la vidéo. Rien n'est réécrit, rien n'est perdu."""
        from .video import tools_status
        if not all(tools_status(self.cfg).values()):
            return 0
        self._adopt_orphan_storyboards()
        waiting = self.db.q("SELECT id, title, storyboard, task_id FROM videos WHERE status='waiting_tools' ORDER BY id")
        created = 0
        for v in waiting:
            title = f"Reprendre la vidéo n°{v['id']}"
            if self.db.one("SELECT 1 FROM tasks WHERE agent='video' AND title=? AND status IN ('pending','running')", (title,)):
                continue
            tries = int(self.db.kv_get(f"video_resume:{v['id']}") or 0)
            if tries >= 2:                       # deux reprises sans rendu : on n'insiste pas (coût), le propriétaire voit
                continue                         # la vidéo « en attente » dans `video` et peut relancer à la main
            self.db.kv_set(f"video_resume:{v['id']}", str(tries + 1))
            parent = self.db.task(v["task_id"]) if v["task_id"] else None
            tid = self.db.add_task(title, "video",
                                   f"ffmpeg est maintenant disponible. Le storyboard de « {v['title']} » est prêt : "
                                   f"render_video({v['storyboard']!r}), corrige si le contrôle échoue, puis propose_video. "
                                   "Ne change pas le sujet. Termine par le numéro de la vidéo rendue.",
                                   priority=2, created_by="systeme", parent_id=parent["id"] if parent else None)
            self.db.run("UPDATE tasks SET activity='video' WHERE id=?", (tid,))   # même mission que la tâche d'origine
            created += 1
        return created

    def schedule_videos(self) -> int:
        """Cadence des chaînes actives (catalogue/chaines/<id>.json : active, cadence_per_week) : une tâche de production
        à la fois par chaîne, et rien tant que trop de vidéos attendent la validation du propriétaire."""
        from .video import channels
        from .db import iso
        from . import medias
        try:
            medias.scan_inbox(self.cfg, self.db)        # captures déposées par le propriétaire → file de validation
        except OSError:
            pass
        created = self.resume_waiting_videos()
        limit = int(self.cfg.get("video", "max_pending", default=3) or 3)
        for cid, ch in channels(self.cfg).items():
            per_week = float(ch.get("cadence_per_week") or 0)
            if not ch.get("active") or per_week <= 0:
                continue
            title = f"Vidéo pour la chaîne {cid}"
            if self.db.one("SELECT 1 FROM tasks WHERE agent='video' AND title=? AND status IN ('pending','running')", (title,)):
                continue
            if self.db.one("SELECT COUNT(*) FROM videos WHERE channel=? AND status='proposed'", (cid,))[0] >= limit:
                continue
            last = self.db.kv_get(f"video_task_{cid}")
            if last and now() - datetime.fromisoformat(last) < timedelta(days=7 / per_week):
                continue
            self.db.kv_set(f"video_task_{cid}", iso())
            tid = self.db.add_task(title, "video",
                                   f"Produis la prochaine vidéo de la chaîne {cid} : channel_brief({cid!r}), choix d'un sujet "
                                   "nouveau et utile, faits vérifiés et sourcés, storyboard, render_video, puis propose_video. "
                                   "Termine par le numéro de la vidéo et le sujet choisi.", priority=3, created_by="systeme")
            self.db.run("UPDATE tasks SET activity='video' WHERE id=?", (tid,))
            created += 1
        return created

    def schedule_reviews(self) -> int:
        created = 0
        today = now().strftime("%Y-%m-%d")
        if self.cfg.get("security", "daily_review", default=True) and self.db.kv_get("security_review_day") != today:
            self.db.kv_set("security_review_day", today)
            self.db.add_task("Revue de sécurité quotidienne", "securite",
                             "Lance security_audit, puis analyse les constats et les signaux de sécurité. Incident critique : "
                             "security_alert niveau critique avec une consigne claire pour le propriétaire (quoi faire, où, en "
                             "combien de minutes) ; point d'attention : security_alert niveau attention (transmis au PDG). Les "
                             "dépenses ne sont pas ton domaine. Ne signale pas ce qui est déjà connu et sans changement depuis hier "
                             "(recall). Termine par un résumé court ; mémorise (remember) seulement les nouveaux constats.",
                             priority=3, created_by="systeme")
            created += 1
        if self.cfg.get("finance", "daily_review", default=True) and self.db.kv_get("finance_review_day") != today:
            self.db.kv_set("finance_review_day", today)
            self.db.add_task("Contrôle quotidien des dépenses", "finance",
                             "Lance spending_check. Pour chaque anomalie, cherche d'abord une cause interne (tâches et missions "
                             "en cours, list_tasks). Si une dérive reste inexpliquée, signale-la au PDG avec les faits "
                             "(delegate_task) : il décidera de la suite. Ne contacte pas le propriétaire. Termine par un résumé "
                             "en 3 lignes ; mémorise (remember) seulement un constat nouveau.",
                             priority=3, created_by="systeme")
            created += 1
        created += self.schedule_videos()
        every = timedelta(minutes=int(self.cfg["runtime"]["ceo_review_minutes"]))
        for o in self.db.active_objectives():
            if o["simple"]:               # mission simple : son unique tâche suffit, le propriétaire vérifie le résultat
                continue
            who = o["project_manager"] or "pdg"
            busy = self.db.one("SELECT COUNT(*) FROM tasks WHERE agent=? AND objective_id=? AND status IN ('pending','running')", (who, o["id"]))[0]
            if busy:
                continue
            if o["project_manager"]:      # mission pilotée et à l'arrêt : relance immédiate, sans attendre le point périodique
                from .missions import relaunch_mission
                if relaunch_mission(self.db, "objectif", o["id"]):
                    self.db.run("UPDATE objectives SET last_review_at=? WHERE id=?", (iso(), o["id"]))
                    created += 1
                    continue
            last = datetime.fromisoformat(o["last_review_at"]) if o["last_review_at"] else None
            if last and now() - last < every:
                continue
            if o["project_manager"]:
                self.db.add_task(f"Point de mission #{o['id']}", who, "Point périodique : lance mission_status, fais avancer ce "
                                 "qui est bloqué ou à l'arrêt, ou clôture si la mission est réellement terminée.",
                                 priority=2, objective_id=o["id"], created_by="systeme")
            else:
                self.db.add_task(f"Revue de l'objectif #{o['id']}", "pdg", REVIEW_TEMPLATE.format(oid=o["id"], text=o["text"]),
                                 priority=2, objective_id=o["id"], created_by="systeme")
            self.db.run("UPDATE objectives SET last_review_at=? WHERE id=?", (iso(), o["id"]))
            created += 1
        return created

    def run_selected_text(self, task_id: int, *, confirmation=None) -> str:
        """Port interne candidat : une tâche textuelle, sans cycle général.
        Aucun accès CLI/HTTP nouveau ; l'appelant doit autoriser son transport.
        """
        from .process_lock import scheduler_gate, MaintenanceBusy
        if type(task_id) is not int or task_id <= 0:
            raise ValueError("Identifiant de tâche invalide.")
        try:
            handle = scheduler_gate(self.cfg.db_path)
        except MaintenanceBusy:
            return "skipped"
        with handle:
            task = self.db.task(task_id)
            if task is None:
                return "skipped"
            return run_task(self.cfg, self.db, self.llm, self.guard, task, text_only=True, confirmation=confirmation)

    def cycle(self) -> dict:
        if self.cfg.get("runtime", "selected_text_enabled", default=False) is True:
            raise RuntimeError("Cycle général interdit en mode individuel.")
        # Les opérations correctives possèdent leurs propres verrous.
        # Ne pas conserver scheduler_gate pendant leur acquisition.
        from .parallel_incident import KEY, repair_cycle
        if (self.cfg.get("runtime","isolated_repair_enabled",default=False) is True
                and self.isolated_worker_factory is None and self.db.kv_get(KEY) is not None):
            repaired = repair_cycle(self.cfg,self.db,self.llm)
            if repaired is not None:
                return repaired  # aucun service périodique ni autre tâche dans ce cycle
        from contextlib import ExitStack
        from .process_lock import execution_mode_gate, scheduler_gate, MaintenanceBusy
        with ExitStack() as stack:
            try:
                stack.enter_context(execution_mode_gate(self.cfg.db_path))
                stack.enter_context(scheduler_gate(self.cfg.db_path))
            except MaintenanceBusy:
                return {"ran": 0, "paused": None, "reviews": 0, "error": None, "busy": True}
            return self._cycle_locked()

    def _cycle_locked(self) -> dict:
        from .parallel_incident import stopped_stats
        stopped = stopped_stats(self.db)
        if stopped is not None:
            return stopped
        from . import maintenance_native
        if maintenance_native.native_stores(self.cfg):
            # Stores natifs présents : seule la capture coordonnée hors ligne les sauvegarde.
            if maintenance_native.request(self.cfg, self.db):
                return {"ran": 0, "paused": None, "reviews": 0, "error": None, "maintenance": True}
        else:
            backup.daily(self.cfg, self.db)
        day = iso()[:10]
        if self.db.kv_get("cache_purged_on") != day:           # bibliothèque de recherches : 30 jours de rétention
            self.db.purge_cache(30); self.db.kv_set("cache_purged_on", day)
        commerce.sync_all(self.cfg, self.db)        # ventes Stripe et emails reçus (sans coût d'API)
        try:
            from .approvals import reconcile
            reconcile(self.cfg, self.db)            # opérations externes interrompues ou incertaines (audit FIN-03)
        except Exception as e:
            self.db.log("systeme", "erreur", f"Réconciliation des opérations externes impossible : {e}")
        try:
            from . import prospects
            prospects.due_followups(self.cfg, self.db)   # relance unique à J+7, puis « sans suite » (sans coût d'API)
            from . import aftercare
            aftercare.due(self.cfg, self.db)             # suivi après livraison (remerciement, avis, offre suivante)
            from . import reports
            reports.run_monthly(self.cfg, self.db)       # le 1er du mois : bilan chiffré du mois écoulé + analyse Finance
            from . import audit
            audit.run_weekly(self.cfg, self.db)          # le lundi : dossier d'audit des agents + revue de l'auditeur RH
        except Exception as e:
            self.db.log("systeme", "prospect", f"Suivi des prospects ou des clients impossible : {e}")
        try:
            security.check(self.cfg, self.db)       # alertes de configuration critiques (sans coût d'API)
        except Exception as e:
            self.db.log("systeme", "securite", f"Contrôle de sécurité impossible : {e}")
        stats = self._cycle()
        try:
            notify.check(self.cfg, self.db, stats)
        except Exception as e:  # une notification ratée ne doit jamais arrêter le moteur
            self.db.log("systeme", "notification", f"Erreur de notification : {e}")
        return stats

    def _cycle(self) -> dict:
        from .parallel_incident import stopped_stats, begin_batch, finish_batch
        stopped = stopped_stats(self.db)
        if stopped is not None:
            return stopped
        stats = {"ran": 0, "paused": None, "reviews": 0, "error": None}
        self.db.kv_set("last_cycle_at", iso())
        try:
            self.guard.check()
        except BudgetExceeded as e:
            if self._paused_reason != str(e):
                self.db.log("finance", "budget", f"Pause : {e}")
                self._paused_reason = str(e)
            stats["paused"] = str(e)
            return stats
        self._paused_reason = None
        isolated_enabled = self.cfg.get("runtime", "isolated_documents_enabled", default=False) is True
        parallel_enabled = self.cfg.get("runtime", "parallel_documents_enabled", default=False) is True
        native = self.cfg.get("runtime", "parallel_provider_clients_enabled", default=False)
        if type(native) is not bool or (native and (not isolated_enabled or not parallel_enabled
                                                    or self.isolated_worker_factory is not None)):
            stats["error"] = "Configuration parallèle native incohérente ; aucun départ."
            return stats
        stats["reviews"] = self.schedule_reviews()
        tried: set[int] = set()
        limit = int(self.cfg["runtime"]["max_tasks_per_cycle"])
        parallel = isolated_enabled and parallel_enabled and (native or self.isolated_worker_factory is not None)
        while len(tried) < limit:
            # Aucun dépassement du nombre de tâches/cycle, aucun saut de priorité.
            nxt = [t for t in self.db.next_tasks(50, include_isolated=isolated_enabled) if t["id"] not in tried]
            if not nxt:
                break
            if parallel:
                from .parallel_documents import eligible_pair, eligible_single, run_pair, run_single
                pair = eligible_pair(nxt) if limit - len(tried) >= 2 else ()
                if native and not pair and eligible_single(nxt[0]):
                    # Une admission unitaire explicite, jamais un repli vers le runner historique.
                    pair = (nxt[0],)
                if pair:
                    tried.update(t["id"] for t in pair)
                    from .process_lock import MaintenanceBusy
                    try:
                        marker = begin_batch(self.db, pair)
                    except MaintenanceBusy:
                        stats["error"] = "Accès direct actif ; préparation du lot différée."
                        break
                    if native:
                        from .isolated_provider import prepare_provider_batch, ensure_batch_config
                        try:
                            if (self.db.one("SELECT 1 FROM budget_operations WHERE state IN ('active','uncertain') LIMIT 1")
                                    or self.db.one("SELECT 1 FROM budget_reservations LIMIT 1")):
                                raise ValueError("Réconciliation préalable requise.")
                            batch_cfg, clients = prepare_provider_batch(self.cfg, self.llm, count=len(pair))
                            ensure_batch_config(self.cfg, batch_cfg)
                            admission = lambda: ensure_batch_config(self.cfg, batch_cfg)
                            if len(pair) == 1:
                                results = run_single(batch_cfg, self.db, pair[0], clients[0],
                                                     forbidden_client=self.llm, admission_check=admission)
                            else:
                                by_id = dict(zip((t["id"] for t in pair), clients))
                                results = run_pair(batch_cfg, self.db, pair, by_id.__getitem__,
                                                   forbidden_client=self.llm, admission_check=admission)
                        except Exception:
                            # Ne pas publier les détails du client/secret ; le marqueur
                            # reste en place même si aucun appel n'a été admis.
                            stats["error"] = "Lot fournisseur non résolu ; arbitrage requis avant reprise."
                            self.db.log("systeme", "error", stats["error"])
                            break
                    else:
                        results = run_pair(self.cfg, self.db, pair, self.isolated_worker_factory,
                                           forbidden_client=self.llm)
                    # Le marqueur précède même la construction des clients ; un
                    # crash ou une exception non gérée le laisse en place.
                    cleared = finish_batch(self.db, pair, marker, results)
                    # Le lot est entièrement rejoint avant tout autre lancement.
                    stats["ran"] += sum(status not in (None, "skipped") for status, error in results)
                    errors = [error for status, error in results if error is not None]
                    if errors:
                        budget = next((e for e in errors if isinstance(e, BudgetExceeded)), None)
                        if budget is not None:
                            self._paused_reason = str(budget)
                            stats["paused"] = str(budget)
                            self.db.log("finance", "budget", f"Pause : {budget}")
                        if any(not isinstance(e, BudgetExceeded) for e in errors):
                            stats["error"] = "Lot documentaire interrompu ; vérifier les tâches et le fournisseur avant reprise."
                            self.db.log("systeme", "error", stats["error"])
                        break
                    if not cleared:
                        stats["error"] = "Lot documentaire arrêté durablement ; arbitrage requis avant reprise."
                        self.db.log("systeme", "error", stats["error"])
                        break
                    continue
            t = nxt[0]
            if native and t["execution_scope"] == "isolated_document":
                stats["error"] = "Tâche isolée non admissible au mode natif ; aucun repli historique."
                break
            tried.add(t["id"])
            try:
                status = run_task(self.cfg, self.db, self.llm, self.guard, t)
                if status != "skipped":
                    stats["ran"] += 1
            except BudgetExceeded as e:
                self.db.log("finance", "budget", f"Pause : {e}")
                self._paused_reason = str(e)
                stats["paused"] = str(e)
                break
            except LLMError as e:
                # Erreur de configuration : inutile d'essayer les autres tâches, on s'arrête pour ce cycle.
                stats["error"] = str(e)
                break
            except Exception as e:
                # Un défaut imprévu dans une tâche ne doit pas arrêter tout le moteur : la tâche est bloquée
                # (effets éventuels à vérifier avant relance, comme après un crash) et le cycle continue.
                self._task_crashed(t["id"], e)
        return stats

    def _task_crashed(self, task_id: int, exc: Exception) -> None:
        conn = self.db.conn
        if conn.in_transaction:
            conn.rollback()
        name = type(exc).__name__
        frames, tb = [], exc.__traceback__
        while tb is not None:
            frames.append(f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}")
            tb = tb.tb_next
        # Ni message ni données : seulement le type et la pile d'appels (même règle que server._incident).
        logging.getLogger(__name__).error("Tâche #%s : %s frames=%s", task_id, name, ">".join(frames[-12:]))
        current = self.db.task(task_id)
        if current is not None and current["status"] == "running":
            self.db.set_task(task_id, status="blocked",
                             result=(current["result"] + "\n\n" if current["result"] else "") +
                             f"Erreur interne du moteur ({name}) : vérifier les effets déjà produits "
                             "avant une relance explicite par le propriétaire.")
        self.db.log("systeme", "error", f"Tâche #{task_id} : erreur interne ({name}), moteur maintenu", task_id)

    def run_forever(self, echo=print) -> int:
        """Boucle du moteur. Retourne 0 (arrêt demandé) ou MAINTENANCE_EXIT (sauvegarde native due)."""
        if self.cfg.get("runtime", "selected_text_enabled", default=False) is True:
            raise RuntimeError("Moteur général interdit en mode individuel.")
        from .process_lock import execution_mode_gate
        with execution_mode_gate(self.cfg.db_path):
            return self._run_forever_locked(echo)

    def _run_forever_locked(self, echo):
        self.recover()
        from . import mail_watch
        from .db import DB
        if mail_watch.start(self.cfg, lambda: DB(self.cfg.db_path)):
            echo("Boîte mail surveillée en temps réel : notification dès qu'un email arrive.")
        pause = int(self.cfg["runtime"]["cycle_seconds"])
        echo(f"Moteur démarré — cycle toutes les {pause} s. Ctrl+C pour arrêter.")
        while True:
            try:
                s = self.cycle()
                if s.get("maintenance"):
                    from .maintenance_native import MAINTENANCE_EXIT
                    echo(f"[{datetime.now():%H:%M:%S}] Arrêt pour la sauvegarde native du jour : le lanceur relance le moteur ensuite.")
                    return MAINTENANCE_EXIT
                if s["ran"] or s["reviews"]:
                    echo(f"[{datetime.now():%H:%M:%S}] {s['ran']} tâche(s) exécutée(s), {s['reviews']} revue(s) planifiée(s). "
                         f"Dépense du jour : {self.db.spent('day'):.4f} $")
                if s["error"]:
                    echo(f"[{datetime.now():%H:%M:%S}] ERREUR de configuration, nouvel essai dans 10 min : {s['error'][:400]}")
                    time.sleep(600)
                    continue
                elif s["paused"]:
                    echo(f"[{datetime.now():%H:%M:%S}] En pause : {s['paused']}")
                    time.sleep(max(pause, 600))
                    continue
                time.sleep(pause if not s["ran"] else 2)
            except KeyboardInterrupt:
                echo("Arrêt demandé. À bientôt.")
                return 0
            except Exception as e:
                # Défaut hors tâche (service périodique, base verrouillée…) : journalisé, nouvel essai plus tard.
                logging.getLogger(__name__).error("Cycle interrompu : %s", type(e).__name__)
                try:
                    if self.db.conn.in_transaction:
                        self.db.conn.rollback()
                    self.db.log("systeme", "error", f"Cycle interrompu ({type(e).__name__}), nouvel essai dans 10 min")
                except Exception:
                    pass
                echo(f"[{datetime.now():%H:%M:%S}] ERREUR interne ({type(e).__name__}), nouvel essai dans 10 min.")
                time.sleep(600)
