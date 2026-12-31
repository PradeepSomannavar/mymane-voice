"""Conservative spoken language commands for the browser trial."""

import re

NAMES = {"en": "English", "kn": "Kannada", "hi": "Hindi", "mr": "Marathi"}
ALIASES = {
    "en": "english|ಇಂಗ್ಲಿಷ್|ಇಂಗ್ಲೀಷ್|ಇಂಗ್ಲಿಷ|इंग्लिश|इंग्रजी|अंग्रेजी|अंग्रेज़ी",
    "kn": "kannada|ಕನ್ನಡ|कन्नड़|कन्नड|कन्नड़",
    "hi": "hindi|ಹಿಂದಿ|हिंदी|हिन्दी",
    "mr": "marathi|ಮರಾಠಿ|मराठी",
}
PREFIX = (
    r"(?:(?:wait|please|can you|could you|would you|can we|let us|let's|i want to|"
    r"कृपया|क्या आप|आप|ದಯವಿಟ್ಟು|ನೀವು|तुम्ही|प्लीज) )*"
)
VERB = r"(?:speak|talk|reply|answer|respond|continue|switch|change|communicate)"
COMMAND = (
    r"(?:" + VERB + r" (?:to |in |only in )?LANG|"
    r"(?:please|i prefer|please use|use|i want|i would like|want to talk in|want to speak in) LANG|"
    r"(?:in )?LANG (?:please|only)|"
    r"LANG ?(?:ದಲ್ಲಿ|ಯಲ್ಲಿ|ನಲ್ಲಿ|ನಲ್ಲೇ|ದಲ್ಲೇ|ಒಳಗೆ|ಒಳಗ್|ಒಳಗ|ನಾಗ|ನಾಗೆ|alli|dalli|nalli|olage|olag|"
    r"में|मे|मध्ये|ात|त|तून|mein|me|madhe)? ?"
    r"(?:ಮಾತಾಡಿ|ಮಾತನಾಡಿ|ಮಾತಾಡು|ಮಾತನಾಡು|ಹೇಳಿ|ಮಾತನಾಡುತ್ತೀರಾ|ಮಾತಾಡ್ತೀರಾ|ಮಾತಾಡ್ತೀರಿ|ಮಾತಾಡಬಹುದಾ|ಬರುತ್ತಾ|ಬರುತ್ತೆ|matadi|mathadi|heli|"
    r"बोलो|बोलिए|बोलिये|बात कीजिये|बात करें|बात करो|बात कीजिए|बात करिए|बात कर रहा हूँ|बात कर रही हूँ|बात करनी है|बोल सकते हैं|बात कर सकते हैं|"
    r"बोला|सांगा|बोलाल का|बोलू शकता का|बोलू शकता काय|बोलू शकतेस का|बोलू शकतेस काय|बोलू शकशील का|बोलता येते का|येतं का|येते का|येतं काय|bolo|boliye|bola|sanga))"
)
NEGATION_OR_THIRD_PARTY = re.compile(
    r"\b(?:don't|dont|do not|never|owner|broker|landlord|tenant|friend|son|daughter)\b|ಬೇಡ|मत|नको"
)


KN_WORDS = re.compile(r"[\u0C80-\u0CFF]+")
DEV_WORDS = re.compile(r"[\u0900-\u097F]+")
MR_CUES = re.compile(r"आहे|नाही|हवा|हवी|पाहिजे|भाड|माझ|तुम्ह|मला|मध्ये|पर्यंत|बोल|सांगा")
HI_CUES = re.compile(r"है|हैं|नहीं|चाहिए|किराय|मेरा|मुझे|आप|में|तक|बेचना|खरीदना")


def script_language(text: str, stt_hint: str | None = None) -> str | None:
    """Detect a clear non-Latin script turn (Kannada, Hindi, or Marathi)."""
    kn = len(KN_WORDS.findall(text))
    dev = len(DEV_WORDS.findall(text))
    if kn >= 2 and kn >= dev:
        return "kn"
    if dev >= 2 and dev > kn:
        if stt_hint in ("hi", "mr"):
            return stt_hint
        if MR_CUES.search(text) and not HI_CUES.search(text):
            return "mr"
        return "hi"
    return None


def resolve_language(
    text: str,
    locked: str | None,
    explicit_lock: bool,
    detected: str | None,
) -> tuple[str | None, bool]:
    """Select reply language without letting stray English noise trap an Indian-language caller.

    Rules:
    - Explicit requests (`requested(text)`) always switch and set `explicit_lock=True`.
    - Borrowed English words or Latin-only turns never switch away from an Indian language.
    - A clear native-script phrase (Kannada/Hindi/Marathi) can recover from an accidental
      auto-detected lock (such as background English chatter during the greeting).
    """
    if req := requested(text):
        return req, True
    native = script_language(text, detected)
    if locked is None:
        return native or detected, False
    # Only auto-recover if locked accidentally to English (e.g. background English chatter).
    # Once locked to an Indian language (kn/mr/hi), never flip to another Indian language
    # on an STT script slip — require an explicit language request instead.
    if not explicit_lock and locked == "en" and native:
        return native, False
    return locked, explicit_lock


def requested(text: str) -> str | None:
    text = re.sub(r"[.,!?।…\-\s]+", " ", text.casefold()).strip()
    if not text or NEGATION_OR_THIRD_PARTY.search(text):
        return None
    for code, aliases in ALIASES.items():
        pattern = COMMAND.replace("LANG", f"(?:{aliases})")
        if re.search(r"(?:^| )" + pattern + r"(?: please| now| from now on)?(?:$| )", text):
            return code
    return None
