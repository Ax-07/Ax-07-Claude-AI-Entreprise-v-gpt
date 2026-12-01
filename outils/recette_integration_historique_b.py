"""Suites historiques directes et deux adaptations explicites au socle P0/P2."""

from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
loader=unittest.TestLoader()
base=ROOT/"qualification"/"integration-v3"
cases=(("cloud","test_multimedia_studio_source.py",12),
       ("cloud","contracts_finance_r05.py",17),
       ("studio","test_studio_projects.py",11),
       ("adapted","test_cloud_backup_p2.py",11),
       ("adapted","test_studio_archive_p0.py",11),
       ("studio","test_studio_effects.py",5))
ok=True
for module,pattern,expected in cases:
    folder=base/module/"tests"
    suite=loader.discover(str(folder),pattern=pattern,top_level_dir=str(folder))
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    ok=ok and result.wasSuccessful() and result.testsRun==expected and not result.skipped
raise SystemExit(0 if ok else 1)
