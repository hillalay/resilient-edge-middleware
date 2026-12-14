"""Application allocations and synthetic quotes; no live market prices."""

import copy

import pytest

from edge_middleware.evaluation.budget import money, verify_budget
from edge_middleware.evaluation.contracts import EXPERIMENTS, load

pytestmark = pytest.mark.unit


def baseline():
    return load(EXPERIMENTS / "configs/budget_baseline.json")


def test_application_arithmetic_and_pending_market_hardware_purchase():
    result = verify_budget(baseline())
    assert result["planned_total_try"] == "11700.00"
    assert result["planned_remaining_try"] == "300.00"
    assert result["current_total_try"] is None
    for key in (
        "current_market_price_verification",
        "hardware_compatibility",
        "purchase_readiness",
    ):
        assert result[key] == "PENDING"


@pytest.mark.parametrize("invalid", [1.1, True, "NaN", "Infinity", "-1.00", "0.001", "bad"])
def test_money_rejects_float_nonfinite_negative_and_subkurus(invalid):
    with pytest.raises(ValueError):
        money(invalid)


@pytest.mark.parametrize(
    "change",
    [
        {"quantity": True},
        {"quantity": 0},
        {"planned_total_try": "1.00"},
        {"current_total_try": "0.00"},
        {"budget_difference_try": "0.00"},
    ],
)
def test_invalid_line_arithmetic_or_unknown_quotes_cannot_pass(change):
    value = baseline()
    value["items"][0].update(change)
    with pytest.raises(ValueError):
        verify_budget(value)


def test_cap_and_duplicate_items_are_checked():
    value = baseline() | {"application_cap_try": "11000.00"}
    with pytest.raises(ValueError):
        verify_budget(value)
    value = baseline()
    value["items"].append(copy.deepcopy(value["items"][0]))
    with pytest.raises(ValueError):
        verify_budget(value)


def test_synthetic_quote_vat_shipping_and_decimal_difference():
    value = baseline()
    item = value["items"][0]
    item.update(
        current_unit_price_try="100.10",
        vat_included=False,
        vat_rate_fraction="0.20",
        shipping_cost_try="10.00",
        current_total_try="130.12",
        budget_difference_try="-6969.88",
        vendor="SYNTHETIC_TEST_ONLY",
        product_url="https://example.invalid/product",
        price_checked_at="2026-12-14",
    )
    result = verify_budget(value)
    assert result["current_market_price_verification"] == "PENDING"  # Six other quotes absent.
    item["current_total_try"] = "130.11"
    with pytest.raises(ValueError):
        verify_budget(value)


def test_missing_vat_or_shipping_prevents_market_confirmation():
    value = baseline()
    item = value["items"][0]
    item.update(
        current_unit_price_try="100.00",
        vendor="SYNTHETIC",
        product_url="https://example.invalid",
        price_checked_at="2026-12-14",
        vat_included=None,
    )
    assert verify_budget(value)["current_market_price_verification"] == "PENDING"
