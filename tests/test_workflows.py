"""Unit tests for Buy, Sell, Rent, Lease workflows and mid-call intent switching."""

from __future__ import annotations

import asyncio

from apps.agent.inventory import (
    DEFAULT_INVENTORY,
    normalize_locality,
    normalize_property_type,
)
from apps.agent.trial import TrialActions


def test_locality_and_property_normalization():
    assert normalize_locality("ಅನಗೋಳ") == "angol"
    assert normalize_locality("ಶಹಾಪುರ ಕಡೆ") == "shahapur"
    assert normalize_locality("Hindawadi") == "hindwadi"
    assert normalize_locality("टिळकवाडी") == "tilakwadi"
    assert normalize_property_type("ಸೈಟ್") == "plot"
    assert normalize_property_type("ಶಾಪ್") == "shop"
    assert normalize_property_type("2 BHK flat") == "flat"
    assert normalize_property_type("unknown-thing") is None


def test_purchase_and_lease_search_exclude_withdrawn():
    # S1 active (42L Angol plot), S4 withdrawn (35L Angol plot)
    angol_low = DEFAULT_INVENTORY.search_sales("Angol", "plot", 3600000)
    assert angol_low == []
    angol_ok = DEFAULT_INVENTORY.search_sales("ಅನಗೋಳ", "plot", 4500000)
    assert [r.reference for r in angol_ok] == ["S1"]
    assert angol_ok[0].dimensions == "30x40"
    assert [
        r.reference for r in DEFAULT_INVENTORY.search_sales("Anagol", "plot", 4500000, bedrooms=0)
    ] == ["S1"]

    # L1 active (Shahapur shop 28k), L3 withdrawn (Udyambag shop 20k)
    assert DEFAULT_INVENTORY.search_leases("Udyambag", "shop", 25000) == []
    shahapur_shop = DEFAULT_INVENTORY.search_leases("ಶಹಾಪುರ", "shop", 30000)
    assert [r.reference for r in shahapur_shop] == ["L1"]


def test_mid_call_intent_switch_clears_unrelated_filters():
    events: list[str] = []
    actions = TrialActions(events.append)

    async def run():
        # 1. Start as buyer looking for a 30x40 plot in Angol
        buy_res = await actions.search_purchase("Angol", "site", 4500000)
        assert "S1" in buy_res and "30x40" in buy_res and "Updated 2026-12-22" in buy_res
        assert actions.active_intent == "buy"
        assert actions.active_filters["max_inr"] == 4500000
        assert actions.filters is None

        # 2. Switch mid-call to renting a 2 BHK in Shahapur
        rent_res = await actions.rentals("Shahapur", 2, 15000)
        assert "R3" in rent_res and "14500" in rent_res
        assert actions.active_intent == "rent"
        assert "max_inr" not in actions.active_filters
        assert actions.filters == ("Shahapur", 2, 15000)

        # 3. Switch to selling a house -> clears rental filters
        sell_res = await actions.seller_intake(
            7000000, property_type="house", locality="Tilakwadi", raw_expression="70 lakh"
        )
        assert "7000000" in sell_res
        assert actions.active_intent == "sell"
        assert actions.filters is None
        assert actions.seller_price == 7000000
        assert actions.leads[-1].raw_expression == "70 lakh"

    asyncio.run(run())
    assert events == [
        "Purchase search · S1 matched",
        "Rental search · R3 matched",
        "Seller asking price captured for this trial",
    ]


def test_lessor_and_buyer_intake_preserve_raw_expression():
    events: list[str] = []
    actions = TrialActions(events.append)

    async def run():
        missing_rate = await actions.lessor_intake("shop", "Shahapur")
        assert "still missing" in missing_rate
        assert actions.leads == []

        res1 = await actions.lessor_intake(
            "shop", "Shahapur", expected_monthly_inr=25000, raw_expression="25k per month"
        )
        assert "Owner lease details saved" in res1
        assert actions.active_intent == "lease_offer"
        assert actions.leads[-1].raw_expression == "25k per month"

        # Replaying identical lead does not duplicate
        await actions.lessor_intake(
            "shop", "Shahapur", expected_monthly_inr=25000, raw_expression="25k per month"
        )
        assert len(actions.leads) == 1

        res2 = await actions.buyer_intake(
            "plot", "Vadgaon", max_inr=3000000, raw_expression="around 30 lakhs"
        )
        assert "No CRM record saved" in res2
        assert actions.active_intent == "buy"
        assert actions.leads[-1].amount_inr == 3000000
        assert actions.leads[-1].raw_expression == "around 30 lakhs"

    asyncio.run(run())
    assert events == [
        "Owner lease offer noted for this trial",
        "Buyer requirement noted for this trial",
    ]


def test_visit_and_staff_requests_are_safe_to_replay():
    events: list[str] = []
    actions = TrialActions(events.append)

    async def run():
        v1 = await actions.check_visit("S1", "tomorrow")
        v2 = await actions.check_visit("S1", "tomorrow")
        assert "No available slots" in v1 and "No booking made" in v2
        assert actions.checks == 2

        c1 = await actions.staff_request("callback")
        c2 = await actions.staff_request("callback")
        assert "simulated callback" in c1 and "simulated callback" in c2
        assert actions.requests == {"callback"}

    asyncio.run(run())
    assert events == [
        "Visit checked (S1) · No slots available",
        "Visit checked (S1) · No slots available",
        "Callback task simulated",
    ]
