"""Offline economic scenario arithmetic, not accounting, pricing or activation.

All amounts are hypothetical euro cents excluding VAT. No I/O, network,
runtime import, billing, payment, vendor prices or automatic purchase.
"""
KINDS = frozenset({"initial_licence", "annual_maintenance", "subscription_month"})
MAX_INPUT = 10**9


def _amount(value):
    if type(value) is not int or not 0 <= value <= MAX_INPUT:
        raise ValueError("Expected bounded nonnegative integer")
    return value


def scenario(lines, fixed_cents, reserve_cents):
    fixed = _amount(fixed_cents)
    reserve = _amount(reserve_cents)
    if type(lines) is not list or not 1 <= len(lines) <= len(KINDS):
        raise ValueError("Invalid scenario")
    seen = set()
    revenue = variable = 0
    for line in lines:
        if type(line) is not dict or set(line) != {"kind", "units", "price_ht_cents", "variable_cents"}:
            raise ValueError("Invalid scenario line")
        kind = line["kind"]
        if type(kind) is not str or kind not in KINDS or kind in seen:
            raise ValueError("Invalid or repeated unit category")
        seen.add(kind)
        units = _amount(line["units"])
        revenue += units * _amount(line["price_ht_cents"])
        variable += units * _amount(line["variable_cents"])
    if "subscription_month" in seen and len(seen) != 1:
        raise ValueError("Compare licence and subscription in separate scenarios")
    return {"period_months": 12, "currency": "EUR", "hypothetical": True,
            "revenue_ht_cents": revenue, "variable_cents": variable,
            "contribution_cents": revenue - variable, "fixed_cents": fixed,
            "reserve_cents": reserve, "balance_before_tax_cents": revenue - variable - fixed - reserve,
            "vat_calculated": False, "commercial_approved": False,
            "spend_authorized": False}


def single_product_break_even(price_ht_cents, variable_cents, fixed_cents, reserve_cents):
    price, variable, fixed, reserve = map(_amount, (price_ht_cents, variable_cents,
                                                   fixed_cents, reserve_cents))
    margin = price - variable
    charges = fixed + reserve
    if charges == 0:
        return 0
    if margin <= 0:
        return None
    return (charges + margin - 1) // margin
