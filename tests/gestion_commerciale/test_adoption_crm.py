"""Adoption du registre d'opposition CRM (garde B3) dans la base principale : migration studio v4.

Sans réseau ni modèle : uniquement SQLite.
"""
import sqlite3

from ai_studio import prospects
from ai_studio import schema_migrations as schema
from ai_studio.business.suppression import blocked, host_guard_present
from ai_studio.db import DB
from test_core import Base


def downgrade_to_v3(db):
    """Reconstruire une base v3 réelle (avant adoption) : objets crm_* retirés, registre ramené à 3."""
    objects = db.q("SELECT type, name FROM sqlite_master WHERE lower(name) GLOB 'crm_*' AND type IN ('trigger','view')")
    for row in objects:
        db.run(f'DROP {row["type"].upper()} "{row["name"]}"')
    for row in db.q("SELECT name FROM sqlite_master WHERE lower(name) GLOB 'crm_*' AND type='table'"):
        db.run(f'DROP TABLE "{row["name"]}"')
    for row in db.q("SELECT name FROM sqlite_master WHERE name GLOB 'marketing_campaign*' AND type='trigger'"):
        db.run(f'DROP TRIGGER "{row["name"]}"')                          # marketing (v6), postérieur à l'adoption
    for table in ("marketing_campaign_events", "marketing_campaign_recipients", "marketing_campaigns"):
        db.run(f"DROP TABLE {table}")
    db.run("ALTER TABLE inbox DROP COLUMN ticket_id")                    # support (v5), postérieur à l'adoption
    for row in db.q("SELECT type, name FROM sqlite_master WHERE name GLOB 'support_*' AND type='trigger'"):
        db.run(f'DROP TRIGGER "{row["name"]}"')
    db.run("DROP TABLE support_ticket_events")
    db.run("DROP TABLE support_tickets")
    db.run("DELETE FROM _hq_schema_migrations WHERE version>=4")
    db.run("PRAGMA user_version=3")


class CrmAdoptionTest(Base):
    def reopen(self):
        self.db.conn.close()
        self.db = DB(self.cfg.db_path)
        return self.db

    def test_new_database_has_native_guard(self):
        self.assertEqual(schema.check_version(self.db.conn, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
        self.assertIn("studio-crm-opposition-v3", schema.STUDIO_MIGRATIONS)
        self.assertTrue(host_guard_present(self.db.conn))

    def test_upgrade_keeps_history_and_imports_existing_stops(self):
        prospects.save(self.db, "Refus@Exemple.fr", "fictif")
        prospects.set_status(self.db, "refus@exemple.fr", "stop", "a demandé à ne plus être contacté")
        prospects.save(self.db, "client@exemple.fr", "fictif")
        prospects.set_status(self.db, "client@exemple.fr", "contacte")
        downgrade_to_v3(self.db)
        self.assertFalse(host_guard_present(self.db.conn))
        db = self.reopen()
        self.assertEqual(schema.check_version(db.conn, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
        self.assertTrue(host_guard_present(db.conn))
        self.assertEqual([r[0] for r in db.q("SELECT email FROM crm_suppressions")], ["refus@exemple.fr"])
        self.assertEqual(prospects.get(db, "client@exemple.fr")["status"], "contacte")
        self.assertTrue(blocked(db.conn, "refus@exemple.fr"))
        self.assertFalse(blocked(db.conn, "client@exemple.fr"))

    def test_opposition_is_permanent_after_adoption(self):
        prospects.save(self.db, "stop@exemple.fr", "fictif")
        prospects.set_status(self.db, "stop@exemple.fr", "stop")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("DELETE FROM crm_suppressions WHERE email='stop@exemple.fr'")
        # Un prospect recréé plus tard avec la même adresse reste en opposition.
        self.db.run("DELETE FROM prospects WHERE email='stop@exemple.fr'")
        prospects.save(self.db, "stop@exemple.fr", "fictif, nouvelle source")
        self.assertEqual(prospects.get(self.db, "stop@exemple.fr")["status"], "stop")

    def test_opened_v4_database_is_refused_by_v3_code(self):
        with self.assertRaises(schema.SchemaError):
            schema.check_version(self.db.conn, schema.STUDIO_MIGRATIONS[:3])

    def test_reopening_is_idempotent(self):
        prospects.save(self.db, "a@exemple.fr", "fictif")
        prospects.set_status(self.db, "a@exemple.fr", "stop")
        before = self.db.q("SELECT name FROM sqlite_master ORDER BY name")
        db = self.reopen()
        self.assertEqual([r[0] for r in db.q("SELECT name FROM sqlite_master ORDER BY name")], [r[0] for r in before])
        self.assertEqual(db.one("SELECT COUNT(*) FROM crm_suppressions")[0], 1)
        self.assertEqual(db.one("SELECT COUNT(*) FROM _hq_schema_migrations")[0], len(schema.STUDIO_MIGRATIONS))


if __name__ == "__main__":
    import unittest
    unittest.main()
