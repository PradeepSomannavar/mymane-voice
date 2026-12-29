"""Speech-only rendering. Do not mutate a listing, a tool call or the chat history."""

import re
from decimal import Decimal

from apps.agent.profile import PROFILE

SMALL = {
    "en": [
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
    ],
    "kn": [
        "ಸೊನ್ನೆ",
        "ಒಂದು",
        "ಎರಡು",
        "ಮೂರು",
        "ನಾಲ್ಕು",
        "ಐದು",
        "ಆರು",
        "ಏಳು",
        "ಎಂಟು",
        "ಒಂಬತ್ತು",
        "ಹತ್ತು",
        "ಹನ್ನೊಂದು",
        "ಹನ್ನೆರಡು",
        "ಹದಿಮೂರು",
        "ಹದಿನಾಲ್ಕು",
        "ಹದಿನೈದು",
        "ಹದಿನಾರು",
        "ಹದಿನೇಳು",
        "ಹದಿನೆಂಟು",
        "ಹತ್ತೊಂಬತ್ತು",
    ],
    "hi": [
        "शून्य",
        "एक",
        "दो",
        "तीन",
        "चार",
        "पाँच",
        "छह",
        "सात",
        "आठ",
        "नौ",
        "दस",
        "ग्यारह",
        "बारह",
        "तेरह",
        "चौदह",
        "पंद्रह",
        "सोलह",
        "सत्रह",
        "अठारह",
        "उन्नीस",
        "बीस",
        "इक्कीस",
        "बाईस",
        "तेईस",
        "चौबीस",
        "पच्चीस",
        "छब्बीस",
        "सत्ताईस",
        "अट्ठाईस",
        "उनतीस",
        "तीस",
        "इकतीस",
        "बत्तीस",
        "तैंतीस",
        "चौंतीस",
        "पैंतीस",
        "छत्तीस",
        "सैंतीस",
        "अड़तीस",
        "उनतालीस",
        "चालीस",
        "इकतालीस",
        "बयालीस",
        "तैंतालीस",
        "चवालीस",
        "पैंतालीस",
        "छियालीस",
        "सैंतालीस",
        "अड़तालीस",
        "उनचास",
        "पचास",
        "इक्यावन",
        "बावन",
        "तिरपन",
        "चौवन",
        "पचपन",
        "छप्पन",
        "सत्तावन",
        "अट्ठावन",
        "उनसठ",
        "साठ",
        "इकसठ",
        "बासठ",
        "तिरसठ",
        "चौंसठ",
        "पैंसठ",
        "छियासठ",
        "सड़सठ",
        "अड़सठ",
        "उनहत्तर",
        "सत्तर",
        "इकहत्तर",
        "बहत्तर",
        "तिहत्तर",
        "चौहत्तर",
        "पचहत्तर",
        "छिहत्तर",
        "सतहत्तर",
        "अठहत्तर",
        "उन्नासी",
        "अस्सी",
        "इक्यासी",
        "बयासी",
        "तिरासी",
        "चौरासी",
        "पचासी",
        "छियासी",
        "सत्तासी",
        "अट्ठासी",
        "नवासी",
        "नब्बे",
        "इक्यानवे",
        "बानवे",
        "तिरानवे",
        "चौरानवे",
        "पचानवे",
        "छियानवे",
        "सत्तानवे",
        "अट्ठानवे",
        "निन्यानवे",
    ],
    "mr": [
        "शून्य",
        "एक",
        "दोन",
        "तीन",
        "चार",
        "पाच",
        "सहा",
        "सात",
        "आठ",
        "नऊ",
        "दहा",
        "अकरा",
        "बारा",
        "तेरा",
        "चौदा",
        "पंधरा",
        "सोळा",
        "सतरा",
        "अठरा",
        "एकोणीस",
        "वीस",
        "एकवीस",
        "बावीस",
        "तेवीस",
        "चोवीस",
        "पंचवीस",
        "सव्वीस",
        "सत्तावीस",
        "अठ्ठावीस",
        "एकोणतीस",
        "तीस",
        "एकतीस",
        "बत्तीस",
        "तेहतीस",
        "चौतीस",
        "पस्तीस",
        "छत्तीस",
        "सदतीस",
        "अडतीस",
        "एकोणचाळीस",
        "चाळीस",
        "एकेचाळीस",
        "बेचाळीस",
        "त्रेचाळीस",
        "चव्वेचाळीस",
        "पंचेचाळीस",
        "सेहेचाळीस",
        "सत्तेचाळीस",
        "अठ्ठेचाळीस",
        "एकोणपन्नास",
        "पन्नास",
        "एकावन्न",
        "बावन्न",
        "त्रेपन्न",
        "चौपन्न",
        "पंचावन्न",
        "छप्पन्न",
        "सत्तावन्न",
        "अठ्ठावन्न",
        "एकोणसाठ",
        "साठ",
        "एकसष्ट",
        "बासष्ट",
        "त्रेसष्ट",
        "चौसष्ट",
        "पासष्ट",
        "सहासष्ट",
        "सदुसष्ट",
        "अडुसष्ट",
        "एकोणसत्तर",
        "सत्तर",
        "एकाहत्तर",
        "बहात्तर",
        "त्र्याहत्तर",
        "चौऱ्याहत्तर",
        "पंच्याहत्तर",
        "शहात्तर",
        "सत्याहत्तर",
        "अठ्ठ्याहत्तर",
        "एकोणऐंशी",
        "ऐंशी",
        "एक्याऐंशी",
        "ब्याऐंशी",
        "त्र्याऐंशी",
        "चौऱ्याऐंशी",
        "पंच्याऐंशी",
        "शहाऐंशी",
        "सत्त्याऐंशी",
        "अठ्ठ्याऐंशी",
        "एकोणनव्वद",
        "नव्वद",
        "एक्याण्णव",
        "ब्याण्णव",
        "त्र्याण्णव",
        "चौऱ्याण्णव",
        "पंच्याण्णव",
        "शहाण्णव",
        "सत्त्याण्णव",
        "अठ्ठ्याण्णव",
        "नव्याण्णव",
    ],
}
UNITS = {
    "en": ("crore", "lakh", "thousand", "hundred", "rupees", "square feet", "by", "percent"),
    "kn": ("ಕೋಟಿ", "ಲಕ್ಷ", "ಸಾವಿರ", "ನೂರು", "ರೂಪಾಯಿ", "ಚದರ ಅಡಿ", "ಬೈ", "ಶೇಕಡಾ"),
    "hi": ("करोड़", "लाख", "हज़ार", "सौ", "रुपये", "वर्ग फुट", "बाय", "प्रतिशत"),
    "mr": ("कोटी", "लाख", "हजार", "शे", "रुपये", "चौरस फूट", "बाय", "टक्के"),
}


def number(n: int, lang: str) -> str:
    if n < len(SMALL[lang]):
        return SMALL[lang][n]
    if n < 100:
        tens, ones = divmod(n, 10)
        if lang == "kn":
            if not ones:
                return [
                    "ಇಪ್ಪತ್ತು",
                    "ಮೂವತ್ತು",
                    "ನಲವತ್ತು",
                    "ಐವತ್ತು",
                    "ಅರವತ್ತು",
                    "ಎಪ್ಪತ್ತು",
                    "ಎಂಬತ್ತು",
                    "ತೊಂಬತ್ತು",
                ][tens - 2]
            return (
                ["ಇಪ್ಪತ್ತ", "ಮೂವತ್ತ", "ನಲವತ್ತ", "ಐವತ್ತ", "ಅರವತ್ತ", "ಎಪ್ಪತ್ತ", "ಎಂಬತ್ತ", "ತೊಂಬತ್ತ"][tens - 2]
                + " "
                + number(ones, lang)
            )
        head = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"][
            tens - 2
        ]
        return head + " " + number(ones, lang) if ones else head
    for i, div in enumerate((10000000, 100000, 1000, 100)):
        if n < div:
            continue
        count, rest = divmod(n, div)
        head = number(count, lang) + " " + UNITS[lang][i]
        if div == 100 and lang == "kn":
            head = [
                "ನೂರು",
                "ಇನ್ನೂರು",
                "ಮುನ್ನೂರು",
                "ನಾಲ್ಕುನೂರು",
                "ಐನೂರು",
                "ಆರುನೂರು",
                "ಏಳುನೂರು",
                "ಎಂಟುನೂರು",
                "ಒಂಬೈನೂರು",
            ][count - 1]
            if rest:
                head = head[:-1]
        if div == 100 and lang == "mr":
            head = "शंभर" if count == 1 else number(count, lang) + "शे"
        return head + " " + number(rest, lang) if rest else head
    raise ValueError("Invalid amount")


VALUE = r"(?:\d{1,3}(?:,\d{2})+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)"
AMOUNT_RANGE = re.compile(
    rf"(?:₹|\bINR\b|\bRs\.?)\s*({VALUE}(?:\.\d+)?)\s*"
    r"(crores?|cr|lakhs?|lac|l|ಕೋಟಿ|ಲಕ್ಷ|करोड़|कोटी|लाख)?\s*[–—-]\s*"
    rf"(?:₹|\bINR\b|\bRs\.?)?\s*({VALUE}(?:\.\d+)?)\s*"
    r"(crores?|cr|lakhs?|lac|l|ಕೋಟಿ|ಲಕ್ಷ|करोड़|कोटी|लाख)?\b",
    re.IGNORECASE,
)
AMOUNT = re.compile(
    rf"(?:₹|\bINR\b|\bRs\.?)\s*({VALUE}(?:\.\d+)?)(?!\d|[,.]\d)"
    r"(?:\s*(crores?|cr|lakhs?|lac|l|ಕೋಟಿ|ಲಕ್ಷ|करोड़|कोटी|लाख)\b)?"
    r"(?:\s*(?:rupees|ರೂಪಾಯಿ|रुपये))?",
    re.IGNORECASE,
)
TRAILING_AMOUNT = re.compile(
    rf"(?<![\w.,₹])({VALUE}(?:\.\d+)?)(?!\d|[,.]\d)"
    r"(?:\s*(crores?|cr|lakhs?|lac|l|ಕೋಟಿ|ಲಕ್ಷ|करोड़|कोटी|लाख)\b)?"
    r"\s*(?:\bINR\b|\bRs\.?|ರೂ\.)",
    re.IGNORECASE,
)
MEASURE = re.compile(
    rf"(?<![\w.,])({VALUE})\s*(bhk\b|sq\.?\s*ft\b|square feet\b|%|[x×]\s*\d+\b)", re.IGNORECASE
)


def spoken(text: str, lang: str) -> str:
    unit = UNITS[lang]

    def _amount_value(raw_num: str, raw_suffix: str | None) -> int | None:
        if len(raw_num) > 24:
            return None
        suffix = (raw_suffix or "").lower()
        multiplier = 1
        if suffix:
            multiplier = 10000000 if suffix.startswith(("cr", "ಕೋಟಿ", "करोड़", "कोटी")) else 100000
        value = Decimal(raw_num.replace(",", "")) * multiplier
        if value != int(value) or value > 10**12:
            return None
        return int(value)

    def money_range(m):
        low = _amount_value(m[1], m[2] or m[4])
        high = _amount_value(m[3], m[4] or m[2])
        if low is None or high is None:
            return m[0]
        if lang == "kn":
            return f"{number(low, lang)} ರಿಂದ {number(high, lang)} {unit[4]}"
        if lang == "hi":
            return f"{number(low, lang)} से {number(high, lang)} {unit[4]}"
        if lang == "mr":
            return f"{number(low, lang)} ते {number(high, lang)} {unit[4]}"
        return f"{number(low, lang)} to {number(high, lang)} {unit[4]}"

    def money(m):
        val = _amount_value(m[1], m[2])
        if val is None:
            return m[0]
        return number(val, lang) + " " + unit[4]

    def measure_bhk(count):
        digit = ("", "ಒನ್", "ಟೂ", "ತ್ರೀ", "ಫೋರ್", "ಫೈವ್", "ಸಿಕ್ಸ್", "ಸೆವೆನ್", "ಎಯ್ಟ್", "ನೈನ್")[count]
        return (
            digit
            + " "
            + (PROFILE.pronunciations["BHK"].kn if "BHK" in PROFILE.pronunciations else "ಬಿಎಚ್‌ಕೆ")
        )

    def measure(m):
        if len(m[0]) > 40:
            return m[0]
        count = int(m[1].replace(",", ""))
        n = number(count, lang)
        suffix = m[2].lower()
        if suffix.startswith(("x", "×")):
            return f"{n} {unit[6]} {number(int(suffix[1:]), lang)}"
        if suffix == "%":
            return unit[7] + " " + n if lang == "kn" else n + " " + unit[7]
        return n + " " + ("BHK" if suffix == "bhk" else unit[5])

    if lang == "kn":
        # Preserve Kannada case suffixes attached to ಲಕ್ಷ / ಕೋಟಿ (e.g. '₹68 ಲಕ್ಷಕ್ಕೆ' -> 'ಅರವತ್ತೆಂಟು ಲಕ್ಷಕ್ಕೆ').
        text = re.sub(
            r"(?:₹|\bINR\b|\bRs\.?)\s*(\d{1,3})\s*(ಲಕ್ಷ|ಕೋಟಿ)(ಕ್ಕೆ|ಗೆ|ದ|ದಿಂದ|ದಲ್ಲಿ|ನ|ವರೆಗೆ)",
            lambda m: f"{number(int(m[1]), lang)} {m[2]}{m[3]}",
            text,
            flags=re.IGNORECASE,
        )
        # Keep the Kannada case ending attached to the spoken final letter.
        text = re.sub(
            r"(?<![\w.,])([1-9])\s*(?:bhk|ಬಿ[. ]*(?:ಎಚ್|ಹೆಚ್)[‌ .]*ಕೆ)(?:‌|-)?(ಗೆ|ನಲ್ಲಿ|ಯಲ್ಲಿ|ನ|ಗಾಗಿ)?(?![a-z0-9])",
            lambda m: measure_bhk(int(m[1])) + (m[2] or ""),
            text,
            flags=re.IGNORECASE,
        )
    text = AMOUNT_RANGE.sub(money_range, text)
    text = MEASURE.sub(measure, TRAILING_AMOUNT.sub(money, AMOUNT.sub(money, text)))
    if lang == "kn":
        text = re.sub(
            r"(?<![\w.,])(\d{1,2})(?=\s+(?:ಲಕ್ಷ|ಕೋಟಿ))",
            lambda m: number(int(m[1]), lang),
            text,
        )
    for term, words in PROFILE.pronunciations.items():
        text = re.sub(
            r"(?<!\w)" + re.escape(term) + r"(?!\w)",
            words.get(lang).replace("\\", "\\\\"),
            text,
            flags=re.IGNORECASE,
        )
    if lang == "kn":
        # Convert bare comma-formatted numbers (e.g. 16,000) to clean Kannada words so
        # TTS does not insert awkward 'ದ' connectors before following words like 'ಮತ್ತೆ'.
        text = re.sub(
            r"(?<![\w.,₹])(\d{1,3}(?:,\d{2})+,\d{3}|\d{1,3}(?:,\d{3})+)(?!\d|[,.]\d)",
            lambda m: number(int(m[1].replace(",", "")), lang),
            text,
        )
        # Fix common STT-echoed Belagavi spellings, tighten colloquial Kannada contractions,
        # avoid TTS-stumbled textbook plurals, and strip repetitive filler.
        text = re.sub(r"ತಿಳಕವಡಿ|ತಿಲಕ್‌?ವಾಡಿ|ತಿಲಕವಾಡಿ", "ತಿಳಕವಾಡಿ", text)
        text = re.sub(r"ಹಿಂದುವಾರಿ|ಹಿಂದ್‌?ವಾಡಿ", "ಹಿಂದವಾಡಿ", text)
        text = re.sub(r"ಫ್ಲಾಟ್‌?ಗಳು", "ಫ್ಲಾಟ್", text)
        text = re.sub(r"ಸಿಗುತ್ತಿವೆ", "ಇದೆ", text)
        text = re.sub(r"ಹೊಂದುವ\s+ಆಯ್ಕೆಗಳು", "ಒಳ್ಳೇ ಆಪ್ಷನ್", text)
        text = re.sub(r"ಕಳಿಸುತ್ತೇವೆ", "ಕಳಿಸ್ತೀವಿ", text)
        text = re.sub(r"\bಎಷ್ಟು\s+ಬಿಎಚ್‌ಕೆ", "ಎಷ್ಟ್ ಬಿಎಚ್‌ಕೆ", text)
        text = re.sub(r"\s+ಅಂತ\s+ಹೇಳ್ತೀರಾ\s*\?", "?", text)
        # Never end a professional Kannada customer call with casual 'Bye' / 'ಬೈ'.
        text = re.sub(r"(?:[.,!?\s]+)?(?:\bbye\b|ಬೈ)[.,!?\s]*$", "", text, flags=re.IGNORECASE)
    return text


# Flush only at complete sentence boundaries once enough text has accumulated so short
# replies stay in one continuous TTS generation without timbre shifts between clauses.
SENTENCE_END = re.compile(r"[!?।\n]|(?<!\bRs)(?<!\bsq)\.(?=\s)", re.IGNORECASE)
PROTECTED = re.compile(r"₹|\d|\b(?:INR|Rs)\b", re.IGNORECASE)
_NORM_SPACE = re.compile(r"[\s.,?!।…]+")


def _norm_phrase(phrase: str) -> str:
    return _NORM_SPACE.sub(" ", phrase).strip().casefold()


async def speech_chunks(text, lang):
    pending = ""
    seen: set[str] = set()
    prefixes = tuple(key.casefold().split()[0] for key in PROFILE.pronunciations if " " in key)
    async for chunk in text:
        pending += chunk
        while (match := SENTENCE_END.search(pending)) and match.end() >= 35:
            phrase, pending = pending[: match.end()], pending[match.end() :]
            out = spoken(phrase, lang)
            key = _norm_phrase(out)
            if key and key not in seen:
                seen.add(key)
                yield out
        if len(pending) < 80 or PROTECTED.search(pending):
            continue
        # The last word may be an unfinished model token.
        first, sep, last = pending.rpartition(" ")
        if sep and first.strip() and first.split()[-1].casefold() not in prefixes:
            out = spoken(first + sep, lang)
            key = _norm_phrase(out)
            if key and key not in seen:
                seen.add(key)
                yield out
            pending = last
    if pending:
        out = spoken(pending, lang)
        key = _norm_phrase(out)
        if key and key not in seen:
            yield out
