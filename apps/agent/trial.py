"""M1 fixtures and in-memory tools. No CRM, phone, calendar or storage access."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from livekit.agents import function_tool


@dataclass(frozen=True)
class Rental:
    reference: str
    locality: str
    bedrooms: int
    monthly_inr: int
    active: bool


RENTALS = (
    Rental("R1", "Tilakwadi", 2, 17500, True),
    Rental("R2", "Tilakwadi", 2, 15000, False),
)


def search(locality: str, bedrooms: int, budget: int) -> str:
    name = "".join(locality.casefold().split())
    if name in {"ತಿಳಕವಾಡಿ", "ಟಿಳಕವಾಡಿ", "ತಿಲಕವಾಡಿ", "तिलकवाड़ी", "टिळकवाडी", "तिलकवाडी"}:
        name = "tilakwadi"
    for row in RENTALS:
        if (
            row.active
            and row.locality.casefold() == name
            and row.bedrooms == bedrooms
            and row.monthly_inr <= budget
        ):
            return (
                f"{row.reference}, {row.locality}, {row.bedrooms} BHK, "
                f"monthly rent INR {row.monthly_inr}. No visit slots."
            )
    return "No active match. State the result briefly and stop."


class TrialActions:
    def __init__(self, notify: Callable[[str], None] | None = None):
        self.notify = notify
        self.seller_price: int | None = None
        self.requests: set[str] = set()
        self.checks = 0
        self.filters: tuple[str, int, int] | None = None

    def report(self, label: str):
        if self.notify:
            self.notify(label)

    @function_tool
    async def rentals(self, locality: str, bedrooms: int, monthly_inr: int) -> str:
        """Search active rentals by locality, bedroom count and monthly ceiling in rupees."""
        self.filters = (locality, bedrooms, monthly_inr)
        result = search(locality, bedrooms, monthly_inr)
        self.report(
            "Rental search · No active match"
            if result.startswith("No active")
            else "Rental search · R1 matched"
        )
        return result

    @function_tool
    async def seller_intake(self, asking_inr: int) -> str:
        """Capture or correct the seller's explicit total asking price in rupees for this trial."""
        if asking_inr <= 0:
            return "Invalid asking price. Ask for clarification."
        if self.seller_price != asking_inr:
            self.seller_price = asking_inr
            self.report("Seller asking price captured for this trial")
        self.filters = None
        return f"Trial seller asking price INR {asking_inr}. No listing was published."

    @function_tool
    async def check_visit(self) -> str:
        """Check visit availability in the trial calendar for any requested date."""
        self.checks += 1
        self.report("Visit checked · No slots available")
        return "No available slots on any date. No booking made."

    @function_tool
    async def staff_request(self, kind: Literal["handover", "callback"]) -> str:
        """Simulate a human handover or callback only when explicitly requested. Never dials."""
        if kind not in ("handover", "callback"):
            return "Unsupported request. No action taken."
        if kind not in self.requests:
            self.requests.add(kind)
            self.report(
                "Callback task simulated" if kind == "callback" else "Human handover simulated"
            )
        return f"One simulated {kind} request only. No staff contacted. No real call or transfer."
