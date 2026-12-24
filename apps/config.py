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
VOICE_ISOLATOR_REVISION = "e5799ee4a33539658cc349a6d1b063694e382e87"
VOICE_ISOLATOR_MODES = ("off", "agent", "voicebot")


def voice_isolator_mode() -> str:
    raw = os.getenv("MYMANE_VOICE_ISOLATOR_MODE", "voicebot").strip().lower()
    return raw if raw in VOICE_ISOLATOR_MODES else "invalid"


def voice_isolator_dir() -> Path:
    custom = os.getenv("MYMANE_VOICE_ISOLATOR_DIR", "").strip()
    if custom:
        return Path(custom)
    return ROOT / ".local" / "voice-isolator" / VOICE_ISOLATOR_REVISION


def voice_isolator_ready(model_dir: Path | None = None, mode: str | None = None) -> bool:
    selected = voice_isolator_mode() if mode is None else mode
    if selected == "off":
        return True
    if selected not in ("agent", "voicebot"):
        return False
    directory = voice_isolator_dir() if model_dir is None else model_dir
    required = ["config.json", "step.onnx", "enroll.onnx"]
    if selected == "voicebot":
        required.append("resources/voicebot_decoy.npy")
    return all((directory / rel).is_file() for rel in required)


def missing():
    keys = ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "SARVAM_API_KEY"]
    if PROVIDER == "openai":
        keys.append("OPENAI_API_KEY")
    elif PROVIDER == "compatible":
        keys.extend(["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"])
    elif PROVIDER != "sarvam":
        return ["LLM_PROVIDER"]
    if voice_isolator_mode() not in VOICE_ISOLATOR_MODES:
        keys.append("MYMANE_VOICE_ISOLATOR_MODE")
    return [key for key in keys if not os.getenv(key, "").strip()]


def rates():
    import math

    try:
        values = {k: float(os.getenv("INR_" + k, "")) for k in RATES}
    except ValueError:
        return None
    return values if all(math.isfinite(x) and x >= 0 for x in values.values()) else None


PLIVO_REQUIRED = (
    "PLIVO_AUTH_ID",
    "PLIVO_AUTH_TOKEN",
    "PLIVO_PHONE_NUMBER",
    "LIVEKIT_SIP_DOMAIN",
)


def plivo_missing() -> list[str]:
    return [key for key in PLIVO_REQUIRED if not os.getenv(key, "").strip()]


def plivo_allowed_ips() -> list[str]:
    raw = os.getenv("PLIVO_SIP_ALLOWED_IPS", "")
    return [part.strip() for part in raw.split(",") if part.strip()]
