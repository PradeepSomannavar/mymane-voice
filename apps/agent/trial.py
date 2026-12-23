"""M1 synthetic fixtures and in-memory tools. No CRM, phone, calendar or storage access."""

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
    parking: str | None = None
    lift: bool | None = None
    deposit_inr: int | None = None


# Synthetic M1 trial inventory across Belagavi localities (R1 active, R2 withdrawn).
RENTALS = (
    Rental("R1", "Tilakwadi", 2, 17500, True),
    Rental("R2", "Tilakwadi", 2, 15000, False),
    Rental("R3", "Shahapur", 2, 14500, True, parking="two-wheeler", lift=False, deposit_inr=50000),
    Rental("R4", "Hindwadi", 3, 24000, True, parking="car", lift=True, deposit_inr=100000),
    Rental("R5", "Sadashiv Nagar", 2, 19000, True, parking="car", lift=True, deposit_inr=75000),
    Rental("R6", "Hanuman Nagar", 3, 22000, True, parking="car", lift=False, deposit_inr=80000),
)

LOCALITY_ALIASES: dict[str, str] = {
    "tilakwadi": "tilakwadi",
    "ತಿಳಕವಾಡಿ": "tilakwadi",
    "ಟಿಳಕವಾಡಿ": "tilakwadi",
    "ತಿಲಕವಾಡಿ": "tilakwadi",
    "तिलकवाड़ी": "tilakwadi",
    "टिळकवाडी": "tilakwadi",
    "तिलकवाडी": "tilakwadi",
    "पिळकवाडी": "tilakwadi",
    "shahapur": "shahapur",
    "ಶಹಾಪುರ": "shahapur",
    "ಶಹಾಪುರ್": "shahapur",
    "शाहपुर": "shahapur",
    "शहापूर": "shahapur",
    "hindwadi": "hindwadi",
    "ಹಿಂದವಾಡಿ": "hindwadi",
    "हिंदवाड़ी": "hindwadi",
    "हिंदवाडी": "hindwadi",
    "sadashivnagar": "sadashiv nagar",
    "ಸದಾಶಿವನಗರ": "sadashiv nagar",
    "सदाशिवनगर": "sadashiv nagar",
    "hanumannagar": "hanuman nagar",
    "ಹನುಮಾನ್‌ನಗರ": "hanuman nagar",
    "ಹನುಮಾನನಗರ": "hanuman nagar",
    "हनुमाननगर": "hanuman nagar",
}


def normalize_locality(locality: str) -> str:
    compact = "".join(locality.casefold().split())
    if compact in LOCALITY_ALIASES:
        return LOCALITY_ALIASES[compact]
    for alias, canonical in LOCALITY_ALIASES.items():
        if alias in compact:
            return canonical
    if "hindawadi" in compact or "hindwadi" in compact:
        return "hindwadi"
    if "tilak" in compact or "tilakwadi" in compact:
        return "tilakwadi"
    if "shahpur" in compact or "shahapur" in compact:
        return "shahapur"
    return locality.strip().casefold()


def _format_rental(row: Rental) -> str:
    extras = []
    if row.parking is not None:
        extras.append(f"parking: {row.parking}")
    if row.lift is not None:
        extras.append("lift: yes" if row.lift else "lift: no")
    if row.deposit_inr is not None:
        extras.append(f"deposit INR {row.deposit_inr}")
    detail = f" Details: {', '.join(extras)}." if extras else ""
    return (
        f"{row.reference}, {row.locality}, {row.bedrooms} BHK, "
        f"monthly rent INR {row.monthly_inr}.{detail} No visit slots."
    )


def search(locality: str, bedrooms: int, budget: int) -> str:
    name = normalize_locality(locality)
    matches = [
        row
        for row in RENTALS
        if row.active
        and row.locality.casefold() == name
        and row.bedrooms == bedrooms
        and row.monthly_inr <= budget
    ]
    if matches:
        return " ".join(_format_rental(row) for row in matches)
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
        if result.startswith("No active"):
            self.report("Rental search · No active match")
        else:
            ref = result.split(",", 1)[0]
            self.report(f"Rental search · {ref} matched")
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
