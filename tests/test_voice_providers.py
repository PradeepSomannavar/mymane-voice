"""Tests for dual Sarvam / ElevenLabs TTS & STT provider switching."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from livekit.plugins import elevenlabs

from apps import config
from apps.agent import main


def test_config_missing_tracks_provider_keys(monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", "ws://127.0.0.1:7880")
    monkeypatch.setenv("LIVEKIT_API_KEY", "devkey")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "devsecret")
    monkeypatch.setenv("MYMANE_VOICE_ISOLATOR_MODE", "off")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.delenv("ELEVEN_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(config, "PROVIDER", "openai")

    # ElevenLabs TTS + STT needs ELEVEN_API_KEY, not SARVAM_API_KEY
    monkeypatch.setenv("TTS_PROVIDER", "elevenlabs")
    monkeypatch.setenv("STT_PROVIDER", "elevenlabs")
    assert config.missing() == ["ELEVEN_API_KEY"]

    # Either ELEVEN_API_KEY or ELEVENLABS_API_KEY satisfies ElevenLabs
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-test-key")
    assert config.missing() == []

    # Switching TTS back to Sarvam requires SARVAM_API_KEY again
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    assert config.missing() == ["SARVAM_API_KEY"]


def test_make_tts_and_stt_switch_between_sarvam_and_elevenlabs(monkeypatch):
    monkeypatch.setenv("ELEVEN_API_KEY", "el-test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice123")
    monkeypatch.setenv("ELEVENLABS_TTS_MODEL", "eleven_v3")

    el_tts = Mock(return_value="EL_TTS")
    sa_tts = Mock(return_value="SA_TTS")
    el_stt = Mock(return_value="EL_STT")
    sa_stt = Mock(return_value="SA_STT")
    monkeypatch.setattr(main.elevenlabs, "TTS", el_tts)
    monkeypatch.setattr(main.sarvam, "TTS", sa_tts)
    monkeypatch.setattr(main.elevenlabs, "STT", el_stt)
    monkeypatch.setattr(main.sarvam, "STT", sa_stt)

    # Env selects ElevenLabs when no DB override is present
    monkeypatch.setenv("TTS_PROVIDER", "elevenlabs")
    assert main.make_tts("bulbul:v4-flash", "chaitra_kn_conversation", 1.05, "kn") == "EL_TTS"
    el_tts.assert_called_with(
        voice_id="voice123",
        model="eleven_v3",
        api_key="el-test-key",
        language="kn",
        voice_settings=elevenlabs.VoiceSettings(
            stability=0.5,
            similarity_boost=0.75,
        ),
    )

    # DB override with explicit eleven_v3 model + Sarvam speaker falls back to ElevenLabs voice ID
    el_tts.reset_mock()
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    assert (
        main.make_tts("eleven_v3", "chaitra_kn_conversation", 1.05, "kn", from_db=True) == "EL_TTS"
    )
    el_tts.assert_called_with(
        voice_id="voice123",
        model="eleven_v3",
        api_key="el-test-key",
        language="kn",
        voice_settings=elevenlabs.VoiceSettings(
            stability=0.5,
            similarity_boost=0.75,
        ),
    )

    # DB override with Sarvam model uses Sarvam TTS
    assert (
        main.make_tts("bulbul:v4-flash", "chaitra_kn_conversation", 1.05, "kn", from_db=True)
        == "SA_TTS"
    )
    sa_tts.assert_called_once()

    # STT switches via STT_PROVIDER
    monkeypatch.setenv("STT_PROVIDER", "elevenlabs")
    assert main.make_stt() == "EL_STT"
    monkeypatch.setenv("STT_PROVIDER", "sarvam")
    assert main.make_stt() == "SA_STT"


def test_elevenlabs_language_update_avoids_sarvam_only_kwargs():
    voice = Mock(spec=elevenlabs.TTS)
    agent = main.Ananya(voice)

    async def run():
        await agent.on_user_turn_completed(
            SimpleNamespace(items=[]),
            SimpleNamespace(text_content="ನಮಸ್ಕಾರ, 2 BHK ಬೇಕು"),
        )

    asyncio.run(run())
    voice.update_options.assert_called_once_with(language="kn")


def test_speech_chunks_deduplicates_repeated_sentence_and_strips_casual_bye():
    from apps.agent.pronounce import speech_chunks, spoken

    async def fake_stream():
        yield "ತಿಂಗಳಿಗೆ ಎಷ್ಟ್ ಬಜೆಟ್ ನೋಡ್ತಿದ್ದೀರಾ?\n"
        yield "ತಿಂಗಳಿಗೆ ಎಷ್ಟ್ ಬಜೆಟ್ ನೋಡ್ತಿದ್ದೀರಾ?"

    async def collect():
        return [c async for c in speech_chunks(fake_stream(), "kn")]

    chunks = asyncio.run(collect())
    assert len(chunks) == 1
    assert "ತಿಂಗಳಿಗೆ ಎಷ್ಟ್ ಬಜೆಟ್ ನೋಡ್ತಿದ್ದೀರಾ?" in chunks[0]

    assert spoken("ಓಕೆ ರೋಹನ್, ನಮಸ್ಕಾರ. Bye.", "kn") == "ಓಕೆ ರೋಹನ್, ನಮಸ್ಕಾರ"
    assert spoken("ಸರಿ ರೋಹನ್, ಬೈ.", "kn") == "ಸರಿ ರೋಹನ್"
