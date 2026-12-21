import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
AGENT = "mymane-trial"
PROVIDER = os.getenv("LLM_PROVIDER", "sarvam")
MODEL = os.getenv("LLM_MODEL") or (
    "sarvam-105b-conversations" if PROVIDER == "sarvam" else "gpt-4o-mini"
)
RATES = ("ROOM_MIN", "STT_MIN", "TTS_1K", "INPUT_1M", "OUTPUT_1M")


def missing():
    keys = ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "SARVAM_API_KEY"]
    if PROVIDER == "openai":
        keys.append("OPENAI_API_KEY")
    elif PROVIDER == "compatible":
        keys.extend(["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"])
    elif PROVIDER != "sarvam":
        return ["LLM_PROVIDER"]
    return [key for key in keys if not os.getenv(key, "").strip()]


def rates():
    import math

    try:
        values = {k: float(os.getenv("INR_" + k, "")) for k in RATES}
    except ValueError:
        return None
    return values if all(math.isfinite(x) and x >= 0 for x in values.values()) else None
