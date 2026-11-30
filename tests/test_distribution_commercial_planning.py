import unittest

from distribution.planning.economics import scenario, single_product_break_even


def line(kind, units, price, variable):
    return {"kind": kind, "units": units, "price_ht_cents": price,
            "variable_cents": variable}


class CommercialPlanningTests(unittest.TestCase):
    def test_initial_and_maintenance_hypothetical(self):
        result = scenario([line("initial_licence", 10, 10000, 2000),
                           line("annual_maintenance", 4, 2500, 1000)], 50000, 5000)
        self.assertEqual(result["revenue_ht_cents"], 110000)
        self.assertEqual(result["variable_cents"], 24000)
        self.assertEqual(result["contribution_cents"], 86000)
        self.assertEqual(result["balance_before_tax_cents"], 31000)
        self.assertIs(result["hypothetical"], True)
        for key in ("vat_calculated", "commercial_approved", "spend_authorized"):
            self.assertIs(result[key], False)

    def test_subscription_period_and_negative_balance(self):
        result = scenario([line("subscription_month", 12, 1000, 500)], 9000, 1000)
        self.assertEqual(result["period_months"], 12)
        self.assertEqual(result["revenue_ht_cents"], 12000)
        self.assertEqual(result["balance_before_tax_cents"], -4000)
        zero = scenario([line("subscription_month", 0, 1000, 500)], 0, 0)
        self.assertEqual(zero["balance_before_tax_cents"], 0)

    def test_invalid_inputs_and_no_mixed_or_duplicate_categories(self):
        good = line("initial_licence", 1, 1000, 200)
        for bad in (-1, True, 1.0, "1", 10**9 + 1):
            with self.assertRaises(ValueError):
                scenario([line("initial_licence", bad, 1000, 200)], 0, 0)
            with self.assertRaises(ValueError):
                scenario([good], bad, 0)
        for lines in ([], [good, good], [good, line("subscription_month", 1, 1, 1)],
                      [line("unknown", 1, 1, 1)], [{**good, "vendor": "unknown"}]):
            with self.assertRaises(ValueError):
                scenario(lines, 0, 0)

    def test_break_even_exact_ceiling_and_no_finite_threshold(self):
        self.assertEqual(single_product_break_even(1000, 700, 1000, 1), 4)
        self.assertEqual(single_product_break_even(1000, 700, 900, 0), 3)
        self.assertIsNone(single_product_break_even(100, 100, 1, 0))
        self.assertIsNone(single_product_break_even(100, 101, 1, 0))
        self.assertEqual(single_product_break_even(100, 100, 0, 0), 0)

    def test_documented_six_scenarios_exact_and_unapproved(self):
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "docs/commercialisation/SCENARIOS_I.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIs(data["approved"], False)
        expected = {"licence-prudent": -620000, "abonnement-prudent": -820000,
                    "licence-central": 505000, "abonnement-central": 140000,
                    "licence-haut": 2380000, "abonnement-haut": 1580000}
        self.assertEqual(len(data["scenarios"]), 6)
        self.assertEqual({row["id"] for row in data["scenarios"]}, set(expected))
        for row in data["scenarios"]:
            result = scenario(row["lines"], row["fixed_cents"], row["reserve_cents"])
            for key, value in row["expected"].items():
                self.assertEqual(result[key], value)
            self.assertEqual(result["balance_before_tax_cents"], expected[row["id"]])
            for key in ("vat_calculated", "commercial_approved", "spend_authorized"):
                self.assertIs(result[key], False)

    def test_documented_subscription_sensitivity(self):
        def balance(units, variable):
            return scenario([line("subscription_month", units, 2500, variable)],
                            1200000, 100000)["balance_before_tax_cents"]
        self.assertEqual(balance(720, 500), 140000)
        self.assertEqual(balance(576, 500), -148000)
        self.assertEqual(balance(720, 600), 68000)
        self.assertEqual(balance(576, 600), -205600)
        self.assertEqual(single_product_break_even(2500, 500, 1200000, 100000), 650)
