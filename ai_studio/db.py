"""Base de données locale SQLite : tâches, objectifs, mémoire, coûts, validations, journal."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import schema_migrations as schema

# Même garde SQL lors de la sélection et de l'acquisition atomique.
DEPENDENCIES_READY = (
    " AND NOT EXISTS (SELECT 1 FROM task_dependencies d LEFT JOIN tasks p ON p.id=d.prerequisite_id"
    " WHERE d.task_id=tasks.id AND (p.id IS NULL OR p.status IS NOT 'done'"
    " OR COALESCE(p.outcome,'') NOT IN ('completed','verified')"
    " OR p.objective_id IS NOT tasks.objective_id OR p.order_ref IS NOT tasks.order_ref"
    # Une tâche de l'ancien mode documentaire isolé (retiré, ADR-019) ne satisfait jamais un prérequis.
    " OR p.execution_scope IS NOT 'legacy' OR p.selected_text_only IS NOT 0))"
)

# Activités de l'entreprise (modèle divisionnel avec services partagés). Les tâches sans activité sont « transverses ».
DEFAULT_ACTIVITIES = [
    ("services", "Services numériques", "Diagnostic SEO local et services sur mesure aux entreprises.", "active"),
    ("video", "Studio vidéo", "Chaîne YouTube internationale (vidéos originales, publication validée par le propriétaire).", "preparation"),
    ("ecommerce", "E-commerce", "Vente en dropshipping à l'international (fournisseurs, boutique, logistique).", "preparation"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS objectives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',          -- active | done | paused
    created_at TEXT NOT NULL,
    last_review_at TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    agent TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',          -- pending | running | done | failed | blocked
    priority INTEGER NOT NULL DEFAULT 3,             -- 1 (urgent) .. 5 (faible)
    parent_id INTEGER,
    objective_id INTEGER,
    created_by TEXT NOT NULL DEFAULT 'owner',
    depth INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    result TEXT,
    cost_usd REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    topic TEXT NOT NULL,
    content TEXT NOT NULL,
    shared INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    month TEXT NOT NULL,
    agent TEXT NOT NULL,
    task_id INTEGER,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    web_searches INTEGER NOT NULL DEFAULT 0,
    usd REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS budget_reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    task_id INTEGER,
    model TEXT,
    usd REAL NOT NULL,                               -- coût maximal possible de l'appel en cours
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS budget_operations (
    reservation_id INTEGER PRIMARY KEY,
    agent TEXT NOT NULL,
    task_id INTEGER,
    model TEXT NOT NULL,
    reserved_usd REAL NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('active','uncertain','settled','released')),
    actual_usd REAL,
    cost_id INTEGER,
    operation_key TEXT,
    resolution TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_budget_operations_state ON budget_operations(state, task_id);
CREATE INDEX IF NOT EXISTS idx_budget_operations_key ON budget_operations(operation_key, state);
CREATE TABLE IF NOT EXISTS budget_search_reservations (
    reservation_id INTEGER PRIMARY KEY,
    units INTEGER NOT NULL CHECK(units >= 0)
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    task_id INTEGER,
    action TEXT NOT NULL,
    payload TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',          -- pending | review | processing | uncertain | approved | rejected | executed | error
    result TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    owner_authorization TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    agent TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    task_id INTEGER
);
CREATE TABLE IF NOT EXISTS kv (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sales (
    id TEXT PRIMARY KEY,                             -- identifiant Stripe (session de paiement)
    created_at TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT NOT NULL,
    customer_email TEXT,
    customer_name TEXT,
    product TEXT,
    payment_link TEXT,
    livemode INTEGER NOT NULL DEFAULT 1,
    task_id INTEGER,                                 -- tâche de livraison créée
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid INTEGER,
    message_id TEXT,
    from_addr TEXT NOT NULL,
    from_name TEXT,
    subject TEXT,
    received_at TEXT,
    body TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',              -- received | waiting | queued | ignored | bounce | replied (new : ancien)
    reason TEXT,
    task_id INTEGER,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inbox_msgid ON inbox(message_id);
CREATE TABLE IF NOT EXISTS web_cache (               -- bibliothèque de recherches : résultats web réutilisables
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                              -- search | page
    key TEXT NOT NULL,                               -- requête normalisée (pays|requête) ou URL
    agent TEXT NOT NULL,
    task_id INTEGER,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_cache ON web_cache(kind, key);
CREATE TABLE IF NOT EXISTS chat_threads (           -- discussions avec le PDG
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,                              -- owner | pdg
    text TEXT NOT NULL,
    cost_usd REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activities (
    id TEXT PRIMARY KEY,                             -- identifiant court : services, video, ecommerce…
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',           -- active | preparation | pause
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prospects (              -- fichier prospects : qui a été contacté, quand, avec quelle réponse
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,                      -- en minuscules
    name TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',                 -- où l'adresse professionnelle a été trouvée (URL) : obligatoire (RGPD)
    offer TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'nouveau',          -- nouveau | a_valider | contacte | relance | repondu | interesse | client | refus | stop | sans_suite | invalide
    objective_id INTEGER,
    first_contact_at TEXT,
    last_contact_at TEXT,
    next_action_at TEXT,                             -- date de la relance prévue
    replied_at TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_rules (            -- consignes permanentes validées par le propriétaire (proposées par l'auditeur RH)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    rule TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    approval_id INTEGER,
    created_at TEXT NOT NULL,
    removed_at TEXT
);
CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    price_eur REAL NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    deliverable TEXT NOT NULL DEFAULT '',            -- ce que reçoit le client
    delay_hours INTEGER NOT NULL DEFAULT 72,         -- délai de livraison promis
    required_info TEXT NOT NULL DEFAULT '',          -- ce qu'il faut demander au client pour livrer
    producer TEXT NOT NULL DEFAULT 'atelier',        -- agent qui produit le livrable
    status TEXT NOT NULL DEFAULT 'active',           -- active | archived
    payment_link_id TEXT,
    payment_link_url TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS videos (                 -- Studio vidéo : chaque rendu, de la production à la publication
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    slug TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    format TEXT NOT NULL DEFAULT 'short',
    storyboard TEXT NOT NULL DEFAULT '',             -- fichier de l'espace de travail
    storyboard_json TEXT NOT NULL DEFAULT '',        -- contenu au moment du rendu (titre, description, sources…)
    narration TEXT NOT NULL DEFAULT '',              -- texte de la voix off (contrôle de variété)
    sequence TEXT NOT NULL DEFAULT '',               -- enchaînement des types de scènes
    status TEXT NOT NULL DEFAULT 'rendering',        -- rendering | rendered | failed | replaced | proposed | published | rejected
    file TEXT,                                       -- data/videos/<id>/video.mp4 (hors de l'espace des agents)
    sha256 TEXT,
    duration REAL,
    checks TEXT,                                     -- résultat du contrôle qualité (JSON)
    task_id INTEGER,
    approval_id INTEGER,
    youtube_id TEXT,
    url TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS medias (                 -- Studio vidéo : images utilisables dans les vidéos (captures de l'app)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE,                                 -- auto-<vue> pour les captures automatiques, owner-<empreinte> sinon
    file TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,                            -- auto (données fictives) | proprietaire
    status TEXT NOT NULL DEFAULT 'pending',          -- pending | approved | rejected
    sha256 TEXT NOT NULL,
    width INTEGER, height INTEGER,
    approval_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, priority, id);
CREATE INDEX IF NOT EXISTS idx_costs_day ON costs(day);
CREATE INDEX IF NOT EXISTS idx_memory_topic ON memory(topic);
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).isoformat(timespec="seconds")


class _GuardedConnection(sqlite3.Connection):
    """La connexion SQLite porte son verrou jusqu'à sa fermeture."""
    _maintenance_handle = None

    def close(self):
        super().close()
        if self._maintenance_handle is not None:
            self._maintenance_handle.close()
            self._maintenance_handle = None


class DB:
    def __init__(self, path: Path | str):
        self.path = str(path)
        from .process_lock import acquire
        handle = acquire(self.path) if self.path != ":memory:" else None
        try:
            from .module_witness import before_open
            before_open(self.path)
            self.conn = sqlite3.connect(self.path, timeout=30, factory=_GuardedConnection)
        except BaseException:
            if handle is not None:
                handle.close()
            raise
        self.conn._maintenance_handle = handle
        try:
            self.conn.row_factory = sqlite3.Row
            # Refuser une version future avant toute transformation ou conversion WAL.
            schema.check_version(self.conn, schema.STUDIO_MIGRATIONS)
            if self.path != ":memory:":
                schema.enable_wal(self.conn)
            schema.migrate(self.conn, schema.STUDIO_MIGRATIONS, (self._baseline_r09, self._task_dependencies_v1, self._task_execution_scope_v1,
                                                                    self._crm_opposition_v3, self._support_tickets_v5,
                                                                    self._marketing_campaigns_v6, self._selected_text_scope_v7))
            # R05 : adoption métier permanente, distincte du versionnement.
            self._adopt_missing_budget_reservations()
            from .module_witness import verify_open
            verify_open(self.path, self.conn)
        except BaseException:
            self.conn.close()
            raise

    # Colonnes ajoutées après coup : ajoutées aux bases existantes sans perte de données.
    MIGRATIONS = (
        ("chat", "thread_id", "INTEGER"),                 # discussion à laquelle appartient le message
        ("offers", "pending", "TEXT"),
        ("offers", "next_offer", "TEXT"),                 # offre à proposer ensuite au client satisfait (après-livraison)
        ("sales", "aftercare_at", "TEXT"),                # suivi après livraison lancé (remerciement, avis, suite)
        ("sales", "feedback", "TEXT"),                    # retour du client après livraison
        ("sales", "satisfied", "INTEGER"),                # 1 satisfait, 0 insatisfait, NULL inconnu
        ("sales", "info_received_at", "TEXT"),            # informations du client reçues : le délai promis démarre
        ("sales", "content_review", "TEXT"),              # relecture du fond par le chef de projet (avant livraison)
        ("sales", "content_review_at", "TEXT"),
        ("inbox", "bounce_info", "TEXT"),
        ("approvals", "legal_block", "INTEGER"),
        ("memory", "trust", "TEXT"),                      # owner | agent | external (écrit pendant une tâche exposée à un contenu externe)
        # résultat réel d'une tâche « done » (audit IA-02) : completed (complete_task), answered (réponse texte seule),
        # partial (plafond ou limite d'étapes), verified (mission confirmée par le propriétaire), rejected (renvoyée)
        ("tasks", "outcome", "TEXT"),          # 1 = pas d'avis juridique favorable : dérogation explicite exigée                 # non-distribution détectée à la réception (adresses, motif)
        ("approvals", "legal_read_attempt", "INTEGER"),        # lecture dans l'essai courant de la tâche assignée
        ("approvals", "legal_read_next", "INTEGER"),           # nombre de segments transmis dans l'ordre
        ("approvals", "legal_digest", "TEXT"),             # contenu exact soumis au juridique
        ("approvals", "legal_verdict", "TEXT"),            # ok | blocked | unavailable
        ("approvals", "legal_started_at", "TEXT"),         # début de la relecture du contenu courant
        ("approvals", "owner_authorization", "TEXT"),       # reçu local lié à l'action et au contenu approuvés
        ("approvals", "exec_key", "TEXT"),                # clé unique de l'exécution (idempotence Stripe, Message-ID de l'email)
        ("approvals", "started_at", "TEXT"),              # début de l'exécution externe (détection d'une exécution interrompue)
        ("approvals", "exec_attempts", "INTEGER"),        # essais de réconciliation d'une opération incertaine
        ("sales", "content_review_file", "TEXT"),         # fichier relu par le chef de projet (chemin dans l'espace de travail)
        ("sales", "content_review_sha", "TEXT"),          # son empreinte SHA-256 : la livraison doit contenir cette version exacte
        ("objectives", "owner_check", "TEXT"),            # vérification du propriétaire : ok | issue
        ("objectives", "owner_note", "TEXT"),
        ("objectives", "checked_at", "TEXT"),
        ("objectives", "done_at", "TEXT"),
        ("sales", "owner_check", "TEXT"),
        ("objectives", "project_manager", "TEXT"),        # mission confiée à un chef de projet (agent chef_projet)
        ("objectives", "pm_summary", "TEXT"),             # bilan de clôture du chef de projet
        ("sales", "project_manager", "TEXT"),
        ("objectives", "simple", "INTEGER"),               # mission simple (une tâche, un agent) : pas de revue du PDG
        ("sales", "checked_at", "TEXT"),
        ("tasks", "order_ref", "INTEGER"),                # commande concernée (suivi jusqu'à la livraison)
        ("sales", "offer_id", "INTEGER"),
        ("sales", "stage", "TEXT"),                       # nouvelle | a_livrer | attente_client | livree | historique
        ("sales", "due_at", "TEXT"),
        ("sales", "delivered_at", "TEXT"),
        ("sales", "nudges", "INTEGER NOT NULL DEFAULT 0"),
        ("sales", "last_nudge_at", "TEXT"),
        ("sales", "stage_note", "TEXT"),
        ("sales", "owner_notes", "TEXT"),
        ("approvals", "review", "TEXT"),                  # avis de l'agent juridique
        ("approvals", "review_task", "INTEGER"),          # tâche de relecture (0 = pas de relecture)
        ("approvals", "notified", "INTEGER"),             # le propriétaire a été notifié de cette demande
        # activité de l'entreprise (services, vidéo, e-commerce…) : coûts et revenus mesurés par activité
        ("objectives", "activity", "TEXT"),
        ("tasks", "activity", "TEXT"),
        ("costs", "activity", "TEXT"),
        ("offers", "activity", "TEXT"),                  # consignes du propriétaire sur la commande (font foi)
    )

    def _baseline_r09(self, conn):
        schema.execute_script(conn, SCHEMA)
        self._migrate()
        self.adopt_budget_reservations()

    def _task_dependencies_v1(self, conn):
        # Arêtes vers des tâches antérieures seulement : pas de cycle.
        # Un prérequis supprimé reste bloquant pour ses dépendants.
        schema.execute_script(conn, """
            CREATE TABLE IF NOT EXISTS task_dependencies (
                task_id INTEGER NOT NULL,
                prerequisite_id INTEGER NOT NULL,
                PRIMARY KEY(task_id, prerequisite_id),
                CHECK(prerequisite_id > 0 AND prerequisite_id < task_id)
            );
            CREATE INDEX IF NOT EXISTS idx_task_dependencies_prerequisite ON task_dependencies(prerequisite_id);
            CREATE TRIGGER IF NOT EXISTS task_dependencies_cleanup AFTER DELETE ON tasks
            BEGIN
                DELETE FROM task_dependencies WHERE task_id=OLD.id;
            END;
        """)

    def _task_execution_scope_v1(self, conn):
        # Les anciennes tâches conservent leurs droits et leur mode.
        cols = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
        if "execution_scope" not in cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN execution_scope TEXT NOT NULL DEFAULT 'legacy' "
                         "CHECK(execution_scope IN ('legacy','isolated_document'))")
        schema.execute_script(conn, """
            CREATE TRIGGER IF NOT EXISTS task_execution_scope_immutable
            BEFORE UPDATE OF execution_scope ON tasks
            WHEN NEW.execution_scope IS NOT OLD.execution_scope
            BEGIN
                SELECT RAISE(ABORT, 'mode de tâche immuable');
            END;
        """)

    def _crm_opposition_v3(self, conn):
        # Adoption du registre d'opposition CRM (garde B3) dans la base principale : tables crm_*,
        # déclencheurs d'immuabilité et reprise des STOP historiques des prospects (aucune suppression).
        from .business.suppression import install
        install(conn)

    def _support_tickets_v5(self, conn):
        # Lot 5 (06/12/2026) : tickets du support réel, construits depuis la boîte mail (aucune donnée modifiée).
        from .support_tickets import install
        install(conn)

    def _marketing_campaigns_v6(self, conn):
        # Lot 6 (06/12/2026) : campagnes email réelles vers le CRM (aucune donnée modifiée).
        from .marketing_campaigns import install
        install(conn)

    def _selected_text_scope_v7(self, conn):
        # Une tâche individuelle ne doit jamais entrer dans la file autonome,
        # même si elle n'a pas encore réservé de budget. Migration additive.
        conn.execute("ALTER TABLE tasks ADD COLUMN selected_text_only INTEGER NOT NULL DEFAULT 0 "
                     "CHECK(selected_text_only IN (0,1))")
        # Reprise des créations identifiables du port historique.
        # Aucun classement par titre, consigne ou état de la tâche.
        conn.execute("UPDATE tasks SET selected_text_only=1 WHERE execution_scope='legacy' "
                     "AND created_by='owner' AND depth=0 AND parent_id IS NULL "
                     "AND objective_id IS NULL AND order_ref IS NULL AND activity IS NULL "
                     "AND EXISTS (SELECT 1 FROM events e WHERE e.task_id=tasks.id "
                     "AND e.agent='proprietaire' AND e.kind='task' "
                     "AND e.message='Tâche textuelle #' || tasks.id || ' créée')")
        schema.execute_script(conn, """
            CREATE TRIGGER task_selected_text_scope_immutable
            BEFORE UPDATE OF selected_text_only ON tasks
            WHEN NEW.selected_text_only IS NOT OLD.selected_text_only
            BEGIN
                SELECT RAISE(ABORT, 'périmètre individuel immuable');
            END;
        """)

    def _migrate(self):
        # Historique figé de la version 1 : ne pas ajouter de nouvelles étapes ici.
        for table, col, ddl in self.MIGRATIONS:
            cols = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        # Ventes antérieures au suivi des commandes : celles qui avaient une tâche de livraison restent à livrer.
        for aid, name, desc, status in DEFAULT_ACTIVITIES:
            self.conn.execute("INSERT OR IGNORE INTO activities(id, name, description, status, created_at) VALUES (?,?,?,?,?)",
                              (aid, name, desc, status, iso()))
        # notifications : les demandes déjà signalées avant le suivi par demande ne sont pas renotifiées
        last = self.conn.execute("SELECT v FROM kv WHERE k='notified_approval_id'").fetchone()
        if last and str(last[0] or "").isdigit():
            self.conn.execute("UPDATE approvals SET notified=1 WHERE notified IS NULL AND id<=?", (int(last[0]),))
        # Rétablir les références historiques avant les activités et chefs de projet :
        # auparavant plusieurs ouvertures étaient nécessaires pour converger.
        self.conn.execute("UPDATE sales SET stage = CASE WHEN task_id IS NULL THEN 'historique' ELSE 'a_livrer' END WHERE stage IS NULL")
        self.conn.execute("UPDATE tasks SET order_ref = (SELECT s.rowid FROM sales s WHERE s.task_id = tasks.id) "
                          "WHERE order_ref IS NULL AND id IN (SELECT task_id FROM sales WHERE task_id IS NOT NULL)")
        # tout ce qui touche aux commandes et aux offres existantes relève des services numériques (seule activité jusqu'ici)
        self.conn.execute("UPDATE offers SET activity='services' WHERE activity IS NULL")
        self.conn.execute("UPDATE tasks SET activity='services' WHERE activity IS NULL AND order_ref IS NOT NULL")
        self.conn.execute("UPDATE costs SET activity=(SELECT t.activity FROM tasks t WHERE t.id=costs.task_id) "
                          "WHERE activity IS NULL AND task_id IS NOT NULL")
        # messages échangés avant les discussions multiples : regroupés dans une première discussion
        if self.conn.execute("SELECT 1 FROM chat WHERE thread_id IS NULL LIMIT 1").fetchone():
            first = self.conn.execute("SELECT MIN(created_at), MAX(created_at) FROM chat WHERE thread_id IS NULL").fetchone()
            tid = self.conn.execute("INSERT INTO chat_threads(title, created_at, updated_at) VALUES (?,?,?)",
                                    ("Première discussion", first[0], first[1])).lastrowid
            self.conn.execute("UPDATE chat SET thread_id=? WHERE thread_id IS NULL", (tid,))
        # commandes ouvertes avant les chefs de projet : elles en reçoivent un (les relances iront vers lui)
        self.conn.execute("UPDATE sales SET project_manager='chef_projet' WHERE project_manager IS NULL AND stage IN ('a_livrer','attente_client')")
        # le rapport du diagnostic est désormais livré en PDF (converti au moment de la livraison)
        self.conn.execute("UPDATE offers SET deliverable=replace(deliverable, 'Rapport HTML (s''ouvre dans le navigateur, imprimable en PDF)', "
                          "'Rapport PDF (format A4, paginé)') WHERE deliverable LIKE 'Rapport HTML (s''ouvre dans le navigateur%'")

    def _adopt_missing_budget_reservations(self):
        if not self.conn.execute(
                "SELECT 1 FROM budget_reservations r WHERE NOT EXISTS "
                "(SELECT 1 FROM budget_operations o WHERE o.reservation_id=r.id) LIMIT 1").fetchone():
            return
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.adopt_budget_reservations()
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def adopt_budget_reservations(self):
        """Conserver les anciennes réservations sans reçu, sans leur inventer un coût."""
        self.conn.execute(
            "INSERT OR IGNORE INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,resolution,updated_at) "
            "SELECT id,agent,task_id,COALESCE(model,'inconnu'),usd,'uncertain','legacy',created_at "
            "FROM budget_reservations WHERE id NOT IN (SELECT reservation_id FROM budget_operations)")

    # ---------- générique ----------
    def q(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple = ()):
        return self.conn.execute(sql, params).fetchone()

    def run(self, sql: str, params: tuple = ()) -> int:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur.lastrowid

    # ---------- valeurs clés (état du moteur) ----------
    def kv_set(self, k: str, v: str) -> None:
        self.run("INSERT INTO kv(k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    def kv_get(self, k: str, default: str | None = None) -> str | None:
        r = self.one("SELECT v FROM kv WHERE k=?", (k,))
        return r[0] if r else default

    # ---------- journal ----------
    def log(self, agent: str, kind: str, message: str, task_id: int | None = None) -> None:
        from .log_privacy import redact
        self.run("INSERT INTO events(ts, agent, kind, message, task_id) VALUES (?,?,?,?,?)",
                 (iso(), agent, kind, redact(message)[:2000], task_id))

    # ---------- objectifs ----------
    def add_objective(self, text: str, activity: str | None = None) -> int:
        return self.run("INSERT INTO objectives(text, created_at, activity) VALUES (?,?,?)", (text, iso(), activity))

    def active_objectives(self):
        return self.q("SELECT * FROM objectives WHERE status='active' ORDER BY id")

    # ---------- tâches ----------
    def add_task(self, title: str, agent: str, description: str = "", priority: int = 3,
                 parent_id: int | None = None, objective_id: int | None = None,
                 created_by: str = "owner", depth: int = 0, order_ref: int | None = None,
                 depends_on: list[int] | None = None, *, selected_text_only: bool = False) -> int:
        if type(selected_text_only) is not bool:
            raise ValueError("Périmètre individuel invalide.")
        if selected_text_only and (created_by != "owner" or depth != 0 or parent_id is not None
                                   or objective_id is not None or order_ref is not None or depends_on):
            raise ValueError("Une tâche individuelle doit rester autonome et propriétaire.")
        t = iso()
        activity = None
        if parent_id is not None:          # une sous-tâche reste rattachée à la même mission, commande et activité
            p = self.one("SELECT order_ref, activity, objective_id FROM tasks WHERE id=?", (parent_id,))
            if p:
                order_ref = order_ref if order_ref is not None else p[0]
                objective_id = objective_id if objective_id is not None else p[2]
                activity = p[1]
        if activity is None and objective_id is not None:
            o = self.one("SELECT activity FROM objectives WHERE id=?", (objective_id,))
            activity = o[0] if o else None
        if activity is None and order_ref is not None:
            activity = "services"
        sql = ("INSERT INTO tasks(title, description, agent, priority, parent_id, objective_id, created_by, depth, created_at, updated_at, order_ref, activity, selected_text_only)"
               " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)")
        params = (title, description, agent, max(1, min(5, int(priority))), parent_id, objective_id,
                  created_by, depth, t, t, order_ref, activity, int(selected_text_only))
        if depends_on is None or depends_on == []:
            return self.run(sql, params)
        if (type(depends_on) is not list or not 1 <= len(depends_on) <= 20
                or any(type(i) is not int or not 1 <= i < 2**63 for i in depends_on)
                or len(set(depends_on)) != len(depends_on)):
            raise ValueError("Refusé : 1 à 20 identifiants de prérequis distincts sont requis.")
        if objective_id is None and order_ref is None:
            raise ValueError("Refusé : les prérequis exigent une mission ou commande commune.")
        with self.conn:
            if not self.conn.in_transaction:
                self.conn.execute("BEGIN IMMEDIATE")
            for pid in depends_on:
                p = self.task(pid)
                if (p is None or p["objective_id"] != objective_id or p["order_ref"] != order_ref
                        or p["status"] == "cancelled"):
                    raise ValueError("Refusé : prérequis absent, annulé ou hors de la mission.")
            tid = self.conn.execute(sql, params).lastrowid
            self.conn.executemany("INSERT INTO task_dependencies(task_id,prerequisite_id) VALUES (?,?)",
                                  [(tid, pid) for pid in depends_on])
        return tid

    def dependency_summaries(self, task_ids):
        ids = list(dict.fromkeys(task_ids))
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        rows = self.q(
            "SELECT d.task_id,d.prerequisite_id,p.status,p.outcome,"
            " (p.id IS NOT NULL AND p.objective_id IS t.objective_id AND p.order_ref IS t.order_ref) AS same_scope,"
            " (p.execution_scope IS 'legacy' AND p.selected_text_only IS 0) AS proof_present"
            " FROM task_dependencies d JOIN tasks t ON t.id=d.task_id LEFT JOIN tasks p ON p.id=d.prerequisite_id"
            f" WHERE d.task_id IN ({marks}) ORDER BY d.task_id,d.prerequisite_id", tuple(ids))
        groups = {}
        for row in rows:
            if not row["same_scope"]:
                state = "absent ou hors périmètre"
            elif row["status"] == "done" and row["outcome"] in ("completed", "verified"):
                state = "satisfait" if row["proof_present"] else "non satisfait : tâche de l'ancien mode isolé"
            else:
                state = "non satisfait : " + row["status"] + ("/" + row["outcome"] if row["outcome"] else "")
            groups.setdefault(row["task_id"], []).append(f"#{row['prerequisite_id']} [{state}]")
        return {tid: "Prérequis : " + ", ".join(parts) for tid, parts in groups.items()}

    def task(self, task_id: int):
        return self.one("SELECT * FROM tasks WHERE id=?", (task_id,))

    def set_task(self, task_id: int, **fields) -> None:
        fields["updated_at"] = iso()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.run(f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), task_id))

    def claim_task(self, task_id: int, expected_attempts: int, *, selected_text: bool = False):
        """Acquisition atomique ; retourne la ligne fraîche du gagnant, sinon None.

        La sélection n'est qu'une proposition. Aucun appel modèle ni effet métier
        ne doit précéder la transition conditionnelle et sa validation durable.
        """
        if type(selected_text) is not bool:
            raise ValueError("Périmètre d'acquisition invalide.")
        if self.conn.in_transaction:
            raise RuntimeError("Acquisition de tâche dans une transaction ouverte refusée.")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            cur = self.conn.execute(
                "UPDATE tasks SET status='running', attempts=attempts+1, updated_at=? "
                "WHERE id=? AND status='pending' AND attempts=?"
                " AND (selected_text_only=0 OR ?=1)"
                " AND NOT EXISTS (SELECT 1 FROM objectives o WHERE o.id=tasks.objective_id AND o.status='archived')"
                " AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.rowid=tasks.order_ref AND s.owner_check='archived')"
                + DEPENDENCIES_READY,
                (iso(), task_id, expected_attempts, int(selected_text)))
            row = self.task(task_id) if cur.rowcount == 1 else None
            if row is not None and row["agent"] == "juridique":
                # Une pause budgétaire peut restituer le compteur attempts.
                # Toute acquisition réussie réinitialise donc la preuve de lecture ouverte,
                # même si le numéro d'essai est réutilisé. Ne pas modifier un avis final.
                self.conn.execute(
                    "UPDATE approvals SET legal_read_attempt=NULL, legal_read_next=0 WHERE review_task=? "
                    "AND (status='review' OR (status='pending' AND legal_verdict='unavailable'))",
                    (task_id,))
            self.conn.commit()
            return row
        except BaseException:
            self.conn.rollback()
            raise

    def next_tasks(self, limit: int):
        # Les tâches de l'ancien mode documentaire isolé (retiré, ADR-019) restent en base, inertes.
        scope = " AND execution_scope='legacy' AND selected_text_only=0"
        return self.q("SELECT * FROM tasks WHERE status='pending'"
                      " AND NOT EXISTS (SELECT 1 FROM objectives o WHERE o.id=tasks.objective_id AND o.status='archived')"
                      " AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.rowid=tasks.order_ref AND s.owner_check='archived')"
                      + scope + DEPENDENCIES_READY + " ORDER BY priority, id LIMIT ?", (limit,))

    def open_task_count(self) -> int:
        return self.one("SELECT COUNT(*) FROM tasks WHERE status IN ('pending','running','blocked')")[0]

    # ---------- mémoire ----------
    def remember(self, agent: str, topic: str, content: str, shared: bool = True, trust: str | None = None) -> int:
        trust = trust or ("owner" if agent == "proprietaire" else "agent")
        return self.run("INSERT INTO memory(agent, topic, content, shared, created_at, trust) VALUES (?,?,?,?,?,?)",
                        (agent, topic.strip().lower()[:80], content[:4000], 1 if shared else 0, iso(), trust))

    def recall(self, query: str, agent: str | None = None, limit: int = 8):
        words = [w for w in query.lower().split() if len(w) > 2][:6] or [query.lower()]
        cond = " OR ".join("(topic LIKE ? OR lower(content) LIKE ?)" for _ in words)
        params: list = []
        for w in words:
            params += [f"%{w}%", f"%{w}%"]
        vis = "(shared=1 OR agent=?)" if agent else "1=1"
        if agent:
            params.append(agent)
        params.append(limit)
        # Les consignes du propriétaire passent en premier : elles corrigent ce que les agents ont pu mémoriser de faux.
        # … et ce qui vient d'un contenu externe (email, page web) passe en dernier (audit SEC-03).
        return self.q(f"SELECT * FROM memory WHERE ({cond}) AND {vis} ORDER BY (agent='proprietaire') DESC, "
                      f"(COALESCE(trust,'agent')='external') ASC, id DESC LIMIT ?", tuple(params))

    # ---------- coûts ----------
    def add_cost(self, agent: str, task_id, model: str, inp: int, out: int, searches: int, usd: float, *, commit: bool = True) -> int:
        n = now()
        act = None
        if task_id is not None:
            r = self.one("SELECT activity FROM tasks WHERE id=?", (task_id,))
            act = r[0] if r else None
        cur = self.conn.execute("INSERT INTO costs(ts, day, month, agent, task_id, model, input_tokens, output_tokens, web_searches, usd, activity)"
                                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                (iso(n), n.strftime("%Y-%m-%d"), n.strftime("%Y-%m"), agent, task_id, model, inp, out, searches, usd, act))
        if commit:
            self.conn.commit()
        return cur.lastrowid

    def spent(self, period: str = "day") -> float:
        n = now()
        if period == "day":
            r = self.one("SELECT COALESCE(SUM(usd),0) FROM costs WHERE day=?", (n.strftime("%Y-%m-%d"),))
        else:
            r = self.one("SELECT COALESCE(SUM(usd),0) FROM costs WHERE month=?", (n.strftime("%Y-%m"),))
        return float(r[0])

    # ---------- bibliothèque de recherches ----------
    def cache_get(self, kind: str, key: str, max_age_days: float):
        since = iso(now() - timedelta(days=max_age_days))
        return self.one("SELECT * FROM web_cache WHERE kind=? AND key=? AND created_at>=? ORDER BY id DESC LIMIT 1", (kind, key, since))

    def cache_put(self, kind: str, key: str, agent: str, task_id, content: str) -> int:
        return self.run("INSERT INTO web_cache(kind, key, agent, task_id, content, created_at) VALUES (?,?,?,?,?,?)",
                        (kind, key, agent, task_id, content, iso()))

    def cache_search(self, query: str, limit: int = 8):
        words = [w for w in query.lower().split() if len(w) > 2][:6] or [query.lower().strip()]
        sql = "SELECT * FROM web_cache WHERE " + " AND ".join(["(lower(key) LIKE ? OR lower(content) LIKE ?)"] * len(words))
        params = [x for w in words for x in (f"%{w}%", f"%{w}%")]
        return self.q(sql + " ORDER BY id DESC LIMIT ?", (*params, int(limit)))

    def purge_cache(self, days: int = 30) -> int:
        cur = self.conn.execute("DELETE FROM web_cache WHERE created_at < ?", (iso(now() - timedelta(days=days)),))
        self.conn.commit()
        return cur.rowcount

    def searches_today(self) -> int:
        return int(self.one("SELECT COALESCE(SUM(web_searches),0) FROM costs WHERE day=?", (now().strftime("%Y-%m-%d"),))[0])

    def task_cost(self, task_id: int) -> float:
        return float(self.one("SELECT COALESCE(SUM(usd),0) FROM costs WHERE task_id=?", (task_id,))[0])

    # ---------- validations ----------
    def add_approval(self, agent: str, task_id, action: str, payload: dict, reason: str) -> int:
        return self.run("INSERT INTO approvals(agent, task_id, action, payload, reason, created_at) VALUES (?,?,?,?,?,?)",
                        (agent, task_id, action, json.dumps(payload, ensure_ascii=False), reason, iso()))

    def approval(self, approval_id: int):
        return self.one("SELECT * FROM approvals WHERE id=?", (approval_id,))

    def set_approval(self, approval_id: int, **fields) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self.run(f"UPDATE approvals SET {cols} WHERE id=?", (*fields.values(), approval_id))

    def pending_approvals(self):
        return self.q("SELECT * FROM approvals WHERE status='pending' ORDER BY id")
