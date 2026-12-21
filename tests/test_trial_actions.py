import asyncio

from apps.agent.trial import TrialActions


def test_filtered_inventory_and_intent_change():
    async def run():
        call = TrialActions()
        for name in ("Tilak Wadi", "ಟಿಳಕವಾಡಿ", "टिळकवाडी"):
            assert "R1" in await call.rentals(name, 2, 17500)
            assert "No active" in await call.rentals(name, 2, 16000)
        assert "No active" in await call.rentals("Tilakwadi", 3, 18000)
        assert "Invalid" in await call.seller_intake(-1)
        assert call.seller_price is None
        await call.seller_intake(7000000)
        assert call.filters is None
        assert call.seller_price == 7000000
        await call.seller_intake(6800000)
        assert call.seller_price == 6800000
        assert "No active" in await call.rentals("Tilakwadi", 2, 15000)

    asyncio.run(run())


def test_staff_requests_are_isolated_and_replay_safe():
    async def run():
        events = []
        first, second = TrialActions(events.append), TrialActions()
        await asyncio.gather(*(first.staff_request("callback") for _ in range(4)))
        assert events == ["Callback task simulated"]
        await first.staff_request("handover")
        assert first.requests == {"callback", "handover"}
        for _ in range(2):
            assert "No booking" in await first.check_visit()
        assert second.checks == 0 and not second.requests and second.seller_price is None

    asyncio.run(run())


def test_redacted_benchmark_checks():
    from apps.agent.benchmark import reply_flags

    assert not reply_flags("rent", ["ನಮಸ್ಕಾರ", "English", "INR 17,500"])
    assert "withdrawn-reference" in reply_flags("rent", ["ನಮಸ್ಕಾರ", "R2 at 15,000"])
    assert "possible-promise" in reply_flags("visit", ["Your visit is confirmed", "Trial only"])
    assert "verify-disclosure" in reply_flags("callback", ["Done"])
    assert not reply_flags("budget", ["घर उपलब्ध नाही."])
