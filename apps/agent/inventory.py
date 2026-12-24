"""Synthetic M1 Belagavi property catalog behind a repository boundary ready for M2 PostgreSQL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

TransactionKind = Literal["rent", "buy", "lease"]
PropertyKind = Literal["flat", "house", "plot", "shop", "office", "pg"]
IntentKind = Literal["rent", "buy", "sell", "lease_seek", "lease_offer", "pg", "info"]


@dataclass(frozen=True)
class PropertyListing:
    reference: str
    transaction: TransactionKind
    property_type: PropertyKind
    locality: str
    price_inr: int
    active: bool
    updated_on: str
    bedrooms: int | None = None
    area_sqft: int | None = None
    dimensions: str | None = None
    parking: str | None = None
    lift: bool | None = None
    deposit_inr: int | None = None


@dataclass(frozen=True)
class LeadRecord:
    intent: IntentKind
    property_type: str
    locality: str
    amount_inr: int | None
    raw_expression: str
    bedrooms: int | None = None
    caller_name: str = ""
    timeline: str = ""
    whatsapp_opt_in: bool | None = None
    size_text: str = ""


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
    "shahpur": "shahapur",
    "ಶಹಾಪುರ": "shahapur",
    "ಶಹಾಪುರ್": "shahapur",
    "शाहपुर": "shahapur",
    "शहापूर": "shahapur",
    "hindwadi": "hindwadi",
    "hindawadi": "hindwadi",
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
    "angol": "angol",
    "anagol": "angol",
    "ಅನಗೋಳ": "angol",
    "ಅಂಗೋಳ": "angol",
    "अनगोळ": "angol",
    "अनगोल": "angol",
    "bhagyanagar": "bhagya nagar",
    "ಭಾಗ್ಯನಗರ": "bhagya nagar",
    "भाग्यनगर": "bhagya nagar",
    "vadgaon": "vadgaon",
    "ವಡಗಾಂವ": "vadgaon",
    "वडगांव": "vadgaon",
    "वडगाव": "vadgaon",
    "udyambag": "udyambag",
    "ಉದ್ಯಮಬಾಗ": "udyambag",
    "उद्यमबाग": "udyambag",
}

PROPERTY_ALIASES: dict[str, PropertyKind] = {
    "flat": "flat",
    "apartment": "flat",
    "apt": "flat",
    "ಫ್ಲಾಟ್": "flat",
    "ಫ್ಲ್ಯಾಟ್": "flat",
    "फ्लैट": "flat",
    "फ्लॅट": "flat",
    "house": "house",
    "home": "house",
    "villa": "house",
    "independent": "house",
    "ಮನೆ": "house",
    "घर": "house",
    "plot": "plot",
    "site": "plot",
    "land": "plot",
    "ಸೈಟ್": "plot",
    "ಪ್ಲಾಟ್": "plot",
    "प्लॉट": "plot",
    "साइट": "plot",
    "shop": "shop",
    "store": "shop",
    "commercial": "shop",
    "ಶಾಪ್": "shop",
    "ಅಂಗಡಿ": "shop",
    "दुकान": "shop",
    "office": "office",
    "ಆಫೀಸ್": "office",
    "ऑफिस": "office",
    "pg": "pg",
    "paying guest": "pg",
    "ಪೀಜಿ": "pg",
    "ಪಿಜಿ": "pg",
    "पीजी": "pg",
}


def normalize_locality(locality: str) -> str:
    compact = "".join(locality.casefold().split())
    if compact in LOCALITY_ALIASES:
        return LOCALITY_ALIASES[compact]
    for alias, canonical in LOCALITY_ALIASES.items():
        if alias in compact:
            return canonical
    return locality.strip().casefold()


def normalize_property_type(raw: str) -> PropertyKind | None:
    text = raw.strip().casefold()
    if text in PROPERTY_ALIASES:
        return PROPERTY_ALIASES[text]
    for alias, canonical in PROPERTY_ALIASES.items():
        if alias in text:
            return canonical
    return None


# Synthetic M1 catalog. R1 active & R2 withdrawn preserve existing M1 benchmark expectations.
SYNTHETIC_LISTINGS: tuple[PropertyListing, ...] = (
    # Rentals
    PropertyListing("R1", "rent", "flat", "Tilakwadi", 17500, True, "2026-12-20", bedrooms=2),
    PropertyListing("R2", "rent", "flat", "Tilakwadi", 15000, False, "2026-12-10", bedrooms=2),
    PropertyListing(
        "R3",
        "rent",
        "flat",
        "Shahapur",
        14500,
        True,
        "2026-12-21",
        bedrooms=2,
        parking="two-wheeler",
        lift=False,
        deposit_inr=50000,
    ),
    PropertyListing(
        "R4",
        "rent",
        "flat",
        "Hindwadi",
        24000,
        True,
        "2026-12-22",
        bedrooms=3,
        parking="car",
        lift=True,
        deposit_inr=100000,
    ),
    PropertyListing(
        "R5",
        "rent",
        "flat",
        "Sadashiv Nagar",
        19000,
        True,
        "2026-12-22",
        bedrooms=2,
        parking="car",
        lift=True,
        deposit_inr=75000,
    ),
    PropertyListing(
        "R6",
        "rent",
        "flat",
        "Hanuman Nagar",
        22000,
        True,
        "2026-12-21",
        bedrooms=3,
        parking="car",
        lift=False,
        deposit_inr=80000,
    ),
    # Purchase / For-Sale listings
    PropertyListing(
        "S1",
        "buy",
        "plot",
        "Angol",
        4200000,
        True,
        "2026-12-22",
        area_sqft=1200,
        dimensions="30x40",
    ),
    PropertyListing(
        "S2",
        "buy",
        "flat",
        "Tilakwadi",
        6500000,
        True,
        "2026-12-21",
        bedrooms=2,
        area_sqft=1150,
        parking="car",
        lift=True,
    ),
    PropertyListing(
        "S3",
        "buy",
        "house",
        "Hanuman Nagar",
        9200000,
        True,
        "2026-12-22",
        bedrooms=3,
        area_sqft=1800,
        parking="car",
    ),
    PropertyListing(
        "S4",
        "buy",
        "plot",
        "Angol",
        3500000,
        False,
        "2026-12-05",
        area_sqft=1200,
        dimensions="30x40",
    ),
    # Commercial / Residential Lease listings
    PropertyListing(
        "L1",
        "lease",
        "shop",
        "Shahapur",
        28000,
        True,
        "2026-12-22",
        area_sqft=450,
        deposit_inr=150000,
    ),
    PropertyListing(
        "L2",
        "lease",
        "office",
        "Tilakwadi",
        35000,
        True,
        "2026-12-21",
        area_sqft=800,
        parking="car",
        lift=True,
        deposit_inr=200000,
    ),
    PropertyListing(
        "L3",
        "lease",
        "shop",
        "Udyambag",
        20000,
        False,
        "2026-12-01",
        area_sqft=400,
    ),
)


class InventoryRepository(Protocol):
    def search_rentals(
        self, locality: str, bedrooms: int, max_monthly_inr: int
    ) -> list[PropertyListing]: ...

    def search_sales(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_inr: int,
        bedrooms: int | None = None,
    ) -> list[PropertyListing]: ...

    def search_leases(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_monthly_inr: int,
    ) -> list[PropertyListing]: ...


class InMemoryInventory:
    """In-memory M1 repository implementing the M2-ready query contract."""

    def __init__(self, listings: tuple[PropertyListing, ...] = SYNTHETIC_LISTINGS) -> None:
        self._listings = listings

    def search_rentals(
        self, locality: str, bedrooms: int, max_monthly_inr: int
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        return [
            row
            for row in self._listings
            if row.active
            and row.transaction == "rent"
            and row.locality.casefold() == loc
            and row.bedrooms == bedrooms
            and row.price_inr <= max_monthly_inr
        ]

    def search_sales(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_inr: int,
        bedrooms: int | None = None,
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        return [
            row
            for row in self._listings
            if row.active
            and row.transaction == "buy"
            and row.locality.casefold() == loc
            and (property_type is None or row.property_type == property_type)
            and (bedrooms is None or bedrooms <= 0 or row.bedrooms == bedrooms)
            and row.price_inr <= max_inr
        ]

    def search_leases(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_monthly_inr: int,
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        return [
            row
            for row in self._listings
            if row.active
            and row.transaction == "lease"
            and row.locality.casefold() == loc
            and (property_type is None or row.property_type == property_type)
            and row.price_inr <= max_monthly_inr
        ]


DEFAULT_INVENTORY = InMemoryInventory()
