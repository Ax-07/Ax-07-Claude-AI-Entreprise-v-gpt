"""Actual pinned P0/P2 services, disposable data, no production composition."""
from ai_studio.automation.design import candidate
from ai_studio.automation.workflows import Repository
from ai_studio.automation.offline_recovery import inspect_offline, FixtureArchive
from ai_studio import module_coordination as mc
from ai_studio.module_maintenance import require_covered, module_access, CoordinationError
from ai_studio.process_lock import acquire, MaintenanceBusy
from test_core import Base

class AutomationBoundaryTest(Base):
    def test_p0_v10_refusal_and_native_preflight_without_migration(self):
        path=self.cfg.data_dir/"automation.db"
        repo=Repository(path)
        repo.create(candidate("research",None),author="owner")
        before=path.read_bytes()
        self.db.conn.close()
        with acquire(self.cfg.db_path,exclusive=True):
            with self.assertRaises(MaintenanceBusy):
                with module_access(self.cfg):
                    self.fail("P0 bypass")
            with self.assertRaises(CoordinationError):
                require_covered(self.cfg)
            view=inspect_offline(path)
            self.assertEqual(view["schema_version"],10)
            self.assertEqual(view["workflows"],1)
            self.assertFalse(view["global_restore_allowed"])
        # The pinned host expects V9. No downgrade or implicit enrollment.
        with self.assertRaisesRegex(CoordinationError,"Schéma métier incompatible"):
            mc.inspect_profile(self.cfg)
        self.assertEqual(path.read_bytes(),before)

    def test_fixture_archive_under_p0_without_touching_shared_db(self):
        self.db.conn.close()
        original=self.cfg.db_path.read_bytes()
        with acquire(self.cfg.db_path,exclusive=True):
            with FixtureArchive() as fixture:
                wid=Repository(fixture.path).create(candidate("video",None),author="owner")
                archive,digest=fixture.capture()
                restored=fixture.restore(archive,expected_digest=digest,confirmed=True)
                self.assertEqual(Repository(restored).get(wid)["document"],candidate("video",None))
        self.assertEqual(self.cfg.db_path.read_bytes(),original)
