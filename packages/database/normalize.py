"""Shared Belagavi locality and property-type normalization for API and agent."""

from __future__ import annotations

from typing import Literal

TransactionKind = Literal["rent", "buy", "lease"]
PropertyKind = Literal["flat", "house", "plot", "shop", "office", "pg"]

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
    "anjaneyanagar": "anjaneya nagar",
    "ಅಂಜನೇಯನಗರ": "anjaneya nagar",
    "chidambarnagar": "chidambar nagar",
    "chougalewadi": "chougalewadi",
    "ganeshpur": "ganeshpur",
    "ಗಣೇಶಪುರ": "ganeshpur",
    "joshimal": "joshi mal",
    "kakatiroad": "kakati road",
    "khadebazar": "khade bazar",
    "lingarajcollegeroad": "lingaraj college road",
    "majagaon": "majagaon",
    "navage": "navage",
    "ramteerthnagar": "ramteerth nagar",
    "shastrinagar": "shastri nagar",
    "yellur": "yellur",
    "yermal": "yellur",
    "gogteinstitute": "git",
    "git": "git",
    "hubballi": "hubballi",
    "hubli": "hubballi",
    "ಹುಬ್ಬಳ್ಳಿ": "hubballi",
    "हुब्बल्ली": "hubballi",
    "हुबळी": "hubballi",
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
