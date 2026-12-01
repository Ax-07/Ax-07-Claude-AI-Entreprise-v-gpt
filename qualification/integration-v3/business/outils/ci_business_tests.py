"""Require the complete commercial matrix, without silently skipped tests."""
import unittest
def main():
    suite=unittest.defaultTestLoader.discover("tests")
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun!=485 or result.skipped:
        raise SystemExit("Recette commerciale incomplète : 485 tests requis sans exclusion.")
    raise SystemExit(0 if result.wasSuccessful() else 1)
if __name__=="__main__":
    main()
