"""Application-budget arithmetic, separate from market and purchase approval."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any


def money(value: Any) -> Decimal:
    if not isinstance(value, str):
        raise ValueError("money must be a decimal string, not a binary float")
    try:
        amount = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("invalid monetary amount") from error
    if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal("0.01")):
        raise ValueError("nonnegative finite amount with at most two decimals required")
    return amount


def verify_budget(budget: dict[str, Any]) -> dict[str, Any]:
    if budget.get("schema_version") != "g1.4.budget.v1":
        raise ValueError("unsupported budget version")
    cap = money(budget["application_cap_try"])
    planned = Decimal(0)
    current = Decimal(0)
    missing = []
    identifiers = set()
    items = budget["items"]
    if not items:
        raise ValueError("budget requires items")
    for item in items:
        if item["item_id"] in identifiers:
            raise ValueError("duplicate budget item")
        identifiers.add(item["item_id"])
        quantity = item["quantity"]
        if type(quantity) is not int or quantity < 1:
            raise ValueError("positive integer quantity required")
        line = quantity * money(item["planned_unit_price_try"])
        if line != money(item["planned_total_try"]):
            raise ValueError("planned quantity x unit price mismatch")
        planned += line
        quote = item["current_unit_price_try"]
        if quote is None:
            if item["current_total_try"] is not None or item["budget_difference_try"] is not None:
                raise ValueError("unknown quote must not have invented totals")
            missing.append(item["item_id"])
            continue
        base = quantity * money(quote)
        if not item["vendor"] or not item["product_url"] or not item["price_checked_at"]:
            raise ValueError("current quote requires vendor, product URL and checked date")
        vat = item["vat_included"]
        shipping = item["shipping_cost_try"]
        if type(vat) is not bool or shipping is None:
            missing.append(item["item_id"])
            continue
        if vat is False:
            try:
                rate = Decimal(item["vat_rate_fraction"])
            except (InvalidOperation, TypeError) as error:
                raise ValueError("explicit VAT rate required") from error
            if not rate.is_finite() or not 0 <= rate <= 1:
                raise ValueError("invalid VAT rate")
            base *= 1 + rate
        gross = base.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) + money(shipping)
        if money(item["current_total_try"]) != gross:
            raise ValueError("current total does not include declared VAT and shipping")
        difference = Decimal(item["budget_difference_try"])
        if not difference.is_finite() or difference != gross - line:
            raise ValueError("incorrect current/planned budget difference")
        current += gross
    if planned != money(budget["planned_total_try"]) or planned > cap:
        raise ValueError("invalid planned aggregate or application cap exceeded")
    complete = not missing
    compatible = all(item["compatibility_status"] == "VERIFIED" for item in items)
    return {
        "planned_budget_arithmetic": "PASS",
        "planned_total_try": f"{planned:.2f}",
        "planned_remaining_try": f"{cap - planned:.2f}",
        "current_market_price_verification": "PASS" if complete else "PENDING",
        "current_total_try": f"{current:.2f}" if complete else None,
        "current_remaining_try": f"{cap - current:.2f}" if complete else None,
        "hardware_compatibility": "PASS" if compatible else "PENDING",
        "purchase_readiness": "PASS"
        if complete and current <= cap and compatible and budget["advisor_approved"] is True
        else "PENDING",
        "missing_quote_items": missing,
    }
