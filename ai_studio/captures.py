"""Captures automatiques de l'app pour les vidéos, sur des données FICTIVES.

L'app est relancée sur une base de démonstration (dossier temporaire : rien n'est lu ni écrit dans la vraie base),
puis photographiée par Edge ou Chrome sans fenêtre. Aucune donnée réelle — prospects, clients, emails, montants — ne
peut apparaître dans une vidéo publique. Les images sont rangées dans data/medias/auto/ et approuvées d'office.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

VIEWS = [  # (clé, vue du tableau de bord, titre, description pour l'agent)
    ("tableau-de-bord", "", "Tableau de bord d'AI Enterprise Studio",
     "Vue d'ensemble : la ville isométrique des agents, l'activité en direct, les validations du propriétaire."),
    ("prospects", "prospects", "Fichier prospects",
     "Suivi de la prospection : commerces contactés, relance, réponse (noms d'exemple fictifs)."),
    ("missions", "missions", "Suivi des missions",
     "Tableau des missions : étapes, agents responsables, coût par mission, vérification par le propriétaire."),
    ("analyses", "analyses", "Coûts et résultats",
     "Analyses : coût des agents par activité, revenus, plafonds de budget."),
]


class CaptureError(RuntimeError):
    pass


def seed_demo(db) -> None:
    """Remplit une base vide avec une activité d'exemple crédible (noms et adresses clairement fictifs)."""
    from .db import iso
    db.run("UPDATE activities SET status='active' WHERE id IN ('services','video')")
    o1 = db.add_objective("Proposer le Diagnostic SEO local aux commerces de Lyon (exemple)", "services")
    o2 = db.add_objective("Publier 2 conseils vidéo par semaine sur la chaîne", "video")
    steps = [  # (agent, titre, statut, objectif, coût)
        ("pdg", "Planifier la prospection des commerces du quartier", "done", o1, 0.012),
        ("recherche", "Repérer 10 commerces sans fiche Google complète", "done", o1, 0.031),
        ("ventes", "Rédiger les emails de présentation personnalisés", "running", o1, 0.018),
        ("atelier", "Produire le diagnostic de la Boulangerie Exemple", "running", o1, 0.044),
        ("juridique", "Relire les mentions de la page de l'offre", "done", o1, 0.006),
        ("video", "Vidéo : vérifier ses horaires sur Google", "running", o2, 0.025),
        ("finance", "Bilan des coûts de la semaine", "pending", o1, 0.0),
        ("securite", "Revue quotidienne de sécurité", "done", None, 0.004),
    ]
    for agent, title, status, obj, usd in steps:
        tid = db.add_task(title, agent, f"{title} (données de démonstration)", priority=2, objective_id=obj,
                          created_by="pdg")
        fields = {"status": status}
        if status == "done":
            fields.update(result="Fait (exemple).", outcome="completed")
        db.set_task(tid, **fields)
        if usd:
            db.add_cost(agent, tid, "demo", 2000, 400, 0, usd)
        db.log(agent, "start", f"Début : {title}", tid)
        if status == "done":
            db.log(agent, "done", f"Terminé : {title}", tid)
    for name, company in (("Claire Exemple", "Boulangerie Exemple"), ("Marc Fictif", "Garage Fictif"),
                          ("Inès Démo", "Salon Démo")):
        db.run("INSERT INTO prospects(email, name, company, site, source, offer, status, created_by, created_at, "
               "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
               (f"contact@{company.split()[1].lower()}.example", name, company, f"https://{company.split()[1].lower()}.example",
                "https://exemple.example/annuaire", "Diagnostic SEO local", "contacte", "ventes", iso(), iso()))
    # dépenses réparties sur deux semaines : le graphique des coûts ressemble à une vraie activité
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone.utc)
    for d in range(1, 14):
        day = today - timedelta(days=d)
        usd = round(0.02 + 0.015 * ((d * 7) % 5), 3)
        db.run("INSERT INTO costs(ts, day, month, agent, task_id, model, input_tokens, output_tokens, web_searches, usd) "
               "VALUES (?,?,?,?,?,?,?,?,?,?)", (day.isoformat(), day.strftime("%Y-%m-%d"), day.strftime("%Y-%m"),
                                                ("ventes", "atelier", "recherche", "pdg")[d % 4], None, "demo", 3000, 500, 0, usd))
    db.run("INSERT OR IGNORE INTO offers(name, price_eur, summary, deliverable, delay_hours, producer, created_by, created_at, "
           "updated_at) VALUES (?,?,?,?,?,?,?,?,?)", ("Diagnostic SEO local (exemple)", 89, "Bilan de présence locale",
                                                    "Rapport PDF", 72, "atelier", "ventes", iso(), iso()))
    db.add_approval("ventes", None, "send_email", {"to": "contact@exemple.example", "subject":
                    "Votre fiche Google, en 3 points (exemple)", "body": "Exemple de message."}, "Démonstration")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _shot(cfg, browser: str, url: str, out: Path, size=(1600, 1000), timeout: int = 90) -> None:
    profile = tempfile.mkdtemp(prefix="ai-studio-capture-")
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           "--disable-extensions", "--hide-scrollbars", f"--user-data-dir={profile}", f"--window-size={size[0]},{size[1]}",
           "--force-device-scale-factor=1", "--run-all-compositor-stages-before-draw", "--virtual-time-budget=9000",
           f"--screenshot={out}", url]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        if not (cfg.get("delivery", "pdf_no_sandbox", default=False) or os.environ.get("PDF_NO_SANDBOX") == "1"):
            shutil.rmtree(profile, ignore_errors=True)
            raise CaptureError("le programme tourne en administrateur (root) : lance-le avec un compte ordinaire")
        cmd.insert(1, "--no-sandbox")
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise CaptureError(f"le navigateur n'a pas fini la capture en {timeout} s") from None
    except OSError as e:
        raise CaptureError(f"impossible de lancer le navigateur ({e})") from None
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if not out.is_file() or out.stat().st_size < 5000:
        raise CaptureError(f"capture vide ou absente : {out.name}")


def capture_app(cfg, db, views=None, browser=None, echo=print) -> list[int]:
    """Photographie l'app sur données fictives et enregistre les images (approuvées) dans la médiathèque."""
    from . import auth, medias
    from .config import load_config
    from .db import DB
    from .pdf import find_browser
    from .server import serve_in_thread
    browser = browser or find_browser(cfg)
    if not browser:
        raise CaptureError("Microsoft Edge ou Google Chrome introuvable (chemin réglable : delivery.pdf_browser)")
    dest = medias.medias_dir(cfg) / "auto"
    dest.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="ai-studio-demo-"))
    srv = None
    try:
        (home / "config.json").write_text('{"company": {"name": "AI Enterprise Studio"}, "runtime": {"open_browser": false}}',
                                          encoding="utf-8")
        demo_cfg = load_config(home)
        demo_db = DB(demo_cfg.data_dir / "studio.db")
        seed_demo(demo_db)
        port = _free_port()
        srv = serve_in_thread(demo_cfg, port)
        key = auth.get_key(demo_cfg)
        ids = []
        for k, vue, title, desc in (views or VIEWS):
            out = dest / f"{k}.png"
            url = f"http://127.0.0.1:{port}/?cle={key}" + (f"&vue={vue}" if vue else "")
            _shot(cfg, browser, url, out)
            ids.append(medias.register(cfg, db, out, title, desc, "auto", key=f"auto-{k}", status="approved"))
            echo(f"  {title} → {out}")
        if views is None:                    # vues qui n'existent plus : retirées de la médiathèque
            keep = tuple(f"auto-{k}" for k, *_ in VIEWS)
            for r in db.q("SELECT id, key FROM medias WHERE source='auto' AND status='approved'"):
                if r["key"] not in keep:
                    db.run("UPDATE medias SET status='rejected' WHERE id=?", (r["id"],))
        return ids
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(home, ignore_errors=True)
