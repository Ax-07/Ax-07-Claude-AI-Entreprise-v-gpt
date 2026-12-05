"""Run native distribution tests unchanged; only OS-inapplicable cases are not selected."""
import os
import unittest

WINDOWS_ONLY = {
    "test_windows_acl_refuses_broad_grant", "test_windows_unsafe_aliases",
    "test_acl_root_unprotected_refused_without_repair", "test_real_native_window_event_and_cleanup",
}


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


def main():
    all_tests = list(flatten(unittest.defaultTestLoader.discover("tests", pattern="test_distribution_*.py")))
    omitted = [t for t in all_tests if os.name != "nt" and t._testMethodName in WINDOWS_ONLY]
    selected = [t for t in all_tests if t not in omitted]
    if len(all_tests) != 37 or len(omitted) != (0 if os.name == "nt" else 4):
        raise SystemExit("Native suite or OS applicability changed; review pin")
    print("Native distribution:", len(selected), "applicable;", len(omitted), "Windows-only inapplicable")
    for test in omitted:
        print("Non-applicable on Linux:", test.id())
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(selected))
    return 0 if result.wasSuccessful() and not result.skipped and result.testsRun == len(selected) else 1


if __name__ == "__main__":
    raise SystemExit(main())
