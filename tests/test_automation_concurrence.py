"""Opérations Automation concurrentes (lot 1 de la feuille de route) : la seconde attend la première
au lieu d'abandonner après 1 s (503 vus sous Windows en CI) ; une vraie maintenance refuse toujours aussitôt."""
import threading
import time

from ai_studio import process_lock
from ai_studio.automation import native_entry
from ai_studio.automation.native_contract import HostMaintenance
from test_core import Base


class AutomationConcurrence(Base):
    def setUp(self):
        super().setUp()
        with native_entry.native_profile(self.cfg, create=True):      # stockage Automation créé
            pass

    def test_la_seconde_operation_attend_la_premiere(self):
        events = []

        def first():
            with native_entry.native_profile(self.cfg):
                events.append("debut")
                time.sleep(1.5)                                      # plus que l'ancienne attente de 1 s
                events.append("fin")

        def second():
            try:
                with native_entry.native_profile(self.cfg):
                    events.append("seconde")
            except HostMaintenance:
                events.append("503")

        a = threading.Thread(target=first)
        a.start()
        while not events:
            time.sleep(0.01)
        b = threading.Thread(target=second)
        b.start()
        a.join()
        b.join()
        self.assertEqual(events, ["debut", "fin", "seconde"])
        self.assertGreater(native_entry.COMMON_WAIT_SECONDS, 1)

    def test_maintenance_refuse_sans_attendre(self):
        from unittest.mock import patch

        def busy(*_a, **_k):
            raise process_lock.MaintenanceBusy("maintenance en cours")
        started = time.monotonic()
        with patch.object(process_lock, "acquire", busy):
            with self.assertRaises(HostMaintenance):
                with native_entry.native_profile(self.cfg):
                    pass
        self.assertLess(time.monotonic() - started, 1)

    def test_ecriture_attend_un_autre_processus_au_dela_de_5_s(self):
        """Stockage Automation tenu en écriture 5,5 s par un autre accès : l'écriture suivante attend
        (« database is locked » vu sous Windows en CI avec l'ancienne limite de 5 s)."""
        import sqlite3
        from contextlib import closing
        from ai_studio.automation.workflows import Repository, WRITE_WAIT_SECONDS
        path = self.dir / "automation-essai.db"
        Repository(path)
        held = threading.Event()

        def hold():
            with closing(sqlite3.connect(str(path), isolation_level=None)) as db:
                db.execute("BEGIN IMMEDIATE")
                held.set()
                time.sleep(5.5)
                db.rollback()
        t = threading.Thread(target=hold)
        t.start()
        held.wait()
        started = time.monotonic()
        Repository(path)                                   # lève OperationalError avec l'ancienne limite
        self.assertGreater(time.monotonic() - started, 5)
        t.join()
        self.assertGreater(WRITE_WAIT_SECONDS, 5)
