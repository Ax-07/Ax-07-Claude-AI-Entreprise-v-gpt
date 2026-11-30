import unittest
from distribution.packaging.windows_system_policy import SYSTEM_DLLS, filter_system_dlls, system_dll


class DistributionSystemPolicyTests(unittest.TestCase):
    def test_exact_43_and_vcruntime_retained(self):
        self.assertEqual(len(SYSTEM_DLLS), 43)
        entries = [(name, "C:/fixture/" + name, "BINARY") for name in sorted(SYSTEM_DLLS)]
        retained = [("VCRUNTIME140.dll", "C:/fixture/VCRUNTIME140.dll", "BINARY"),
                    ("VCRUNTIME140_1.dll", "C:/fixture/VCRUNTIME140_1.dll", "BINARY"),
                    ("python314.dll", "C:/fixture/python314.dll", "BINARY")]
        keep, removed = filter_system_dlls(entries + retained)
        self.assertEqual(keep, retained)
        self.assertEqual(removed, entries)
        self.assertTrue(system_dll("nested/UCRTBASE.DLL"))

    def test_unreviewed_or_aliased_refused(self):
        for entry in (("api-ms-win-unreviewed.dll", "C:/fixture/api-ms-win-unreviewed.dll", "BINARY"),
                      ("ucrtbase.dll", "C:/fixture/other.dll", "BINARY"),
                      ("ucrtbased.dll", "C:/fixture/ucrtbased.dll", "BINARY")):
            with self.assertRaises(ValueError):
                filter_system_dlls([entry])
