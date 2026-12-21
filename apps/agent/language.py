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
    r"(?:please|i prefer|please use|use|i want|i would like) LANG|"
    r"(?:in )?LANG (?:please|only)|"
    r"LANG ?(?:ದಲ್ಲಿ|ಯಲ್ಲಿ|ನಲ್ಲಿ|ನಲ್ಲೇ|ದಲ್ಲೇ|alli|dalli|nalli|में|मे|मध्ये|ात|त|तून|mein|me|madhe)? ?"
    r"(?:ಮಾತಾಡಿ|ಮಾತನಾಡಿ|ಹೇಳಿ|ಮಾತನಾಡುತ್ತೀರಾ|ಮಾತಾಡ್ತೀರಾ|matadi|mathadi|heli|"
    r"बोलो|बोलिए|बोलिये|बात कीजिये|बात करें|बात करो|बात कीजिए|बात करिए|बोल सकते हैं|"
    r"बात कर सकते हैं|बोला|सांगा|बोलाल का|बोलू शकता का|bolo|boliye|bola|sanga))"
)


def requested(text: str) -> str | None:
    text = re.sub(r"[.,!?।…\s]+", " ", text.casefold()).strip()
    for code, aliases in ALIASES.items():
        pattern = COMMAND.replace("LANG", f"(?:{aliases})")
        if re.fullmatch(PREFIX + pattern + r"(?: please| now| from now on)?", text):
            return code
    return None
