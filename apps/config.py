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
VOICE_PROVIDERS = ("sarvam", "elevenlabs")
DEFAULT_ELEVENLABS_VOICE_ID = "1qEiC6qsybMkmnNdVMbK"
DEFAULT_ELEVENLABS_TTS_MODEL = "eleven_v3"


def llm_reasoning_effort() -> str | None:
    raw = os.getenv("LLM_REASONING_EFFORT", "").strip().lower()
    if raw:
        return raw
    m = MODEL.strip().lower()
    if m.startswith(("gpt-6", "gpt-5", "o1", "o3", "o4")):
        return "none"
    return None


def tts_provider() -> str:
    raw = os.getenv("TTS_PROVIDER", "sarvam").strip().lower()
    return raw if raw in VOICE_PROVIDERS else "invalid"


def stt_provider() -> str:
    raw = os.getenv("STT_PROVIDER", "sarvam").strip().lower()
    return raw if raw in VOICE_PROVIDERS else "invalid"


def elevenlabs_api_key() -> str:
    return (os.getenv("ELEVEN_API_KEY", "") or os.getenv("ELEVENLABS_API_KEY", "")).strip()


def elevenlabs_voice_id() -> str:
    return os.getenv("ELEVENLABS_VOICE_ID", "").strip() or DEFAULT_ELEVENLABS_VOICE_ID


def elevenlabs_tts_model() -> str:
    return os.getenv("ELEVENLABS_TTS_MODEL", "").strip() or DEFAULT_ELEVENLABS_TTS_MODEL


def voice_isolator_mode() -> str:
    raw = os.getenv("MYMANE_VOICE_ISOLATOR_MODE", "voicebot").strip().lower()
    return raw if raw in VOICE_ISOLATOR_MODES else "invalid"


def voice_isolator_dir() -> Path:
    custom = os.getenv("MYMANE_VOICE_ISOLATOR_DIR", "").strip()
    if custom:
        return Path(custom)
    return ROOT / ".local" / "voice-isolator" / VOICE_ISOLATOR_REVISION


def recordings_dir() -> Path:
    custom = os.getenv("MYMANE_RECORDINGS_DIR", "").strip()
    if custom:
        return Path(custom)
    return ROOT / "recordings"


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
    keys = ["LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"]
    tts_p = tts_provider()
    stt_p = stt_provider()
    if tts_p not in VOICE_PROVIDERS:
        keys.append("TTS_PROVIDER")
    if stt_p not in VOICE_PROVIDERS:
        keys.append("STT_PROVIDER")
    if PROVIDER == "sarvam" or tts_p == "sarvam" or stt_p == "sarvam":
        keys.append("SARVAM_API_KEY")
    if PROVIDER == "openai":
        keys.append("OPENAI_API_KEY")
    elif PROVIDER == "compatible":
        keys.extend(["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"])
    elif PROVIDER != "sarvam":
        return ["LLM_PROVIDER"]
    if voice_isolator_mode() not in VOICE_ISOLATOR_MODES:
        keys.append("MYMANE_VOICE_ISOLATOR_MODE")
    missing_keys = [key for key in keys if not os.getenv(key, "").strip()]
    if (tts_p == "elevenlabs" or stt_p == "elevenlabs") and not elevenlabs_api_key():
        missing_keys.append("ELEVEN_API_KEY")
    return missing_keys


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
