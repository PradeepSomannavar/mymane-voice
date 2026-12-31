"""Exercise the worker event contract without starting a provider session."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from apps.agent import main


def test_dispatch_and_metrics(monkeypatch):
    monkeypatch.setenv("MYMANE_VOICE_ISOLATOR_MODE", "off")
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.setenv("STT_PROVIDER", "sarvam")
    handlers = {}
    voice = Mock()
    session = SimpleNamespace(
        on=lambda event: lambda fn: handlers.setdefault(event, fn),
        start=AsyncMock(),
        say=AsyncMock(),
    )
    player = Mock(start=AsyncMock(), aclose=AsyncMock())
    factory = Mock(return_value=player)
    monkeypatch.setattr(main, "BackgroundAudioPlayer", factory)
    tts = Mock(return_value=voice)
    monkeypatch.setattr(main.sarvam, "TTS", tts)
    monkeypatch.setattr(main, "make_session", lambda v: session)
    publish = AsyncMock()
    room = SimpleNamespace(local_participant=SimpleNamespace(publish_data=publish))
    ctx = SimpleNamespace(
        add_shutdown_callback=Mock(),
        connect=AsyncMock(),
        room=room,
        wait_for_participant=AsyncMock(),
    )

    async def simulate():
        await main.entry(ctx)
        handlers["user_input_transcribed"](SimpleNamespace(is_final=True, language="kn-IN"))
        agent = session.start.call_args.kwargs["agent"]
        await agent.on_user_turn_completed(
            SimpleNamespace(items=[]), SimpleNamespace(text_content="ನಮಸ್ಕಾರ")
        )
        handlers["user_input_transcribed"](SimpleNamespace(is_final=True, language="en-IN"))
        await agent.on_user_turn_completed(
            SimpleNamespace(items=[]), SimpleNamespace(text_content="My budget is 20000")
        )
        assert agent.locked == "kn"
        session.say.assert_awaited_once_with("ನಮಸ್ಕಾರ, ಮೈ ಮನೆ ಟೀಮ್ ಇಂದ ಧ್ವನಿ ಮಾತಾಡ್ತಿದ್ದೀನಿ, ಹೇಗೆ ಹೆಲ್ಪ್ ಮಾಡಲಿ?")
        item = SimpleNamespace(
            type="message",
            role="assistant",
            text_content="sample",
            metrics={"e2e_latency": 0.6, "llm_node_ttft": 0.15},
        )
        handlers["conversation_item_added"](SimpleNamespace(item=item))
        handlers["session_usage_updated"](SimpleNamespace(usage=SimpleNamespace(model_usage=[])))
        session.agent_state = "speaking"
        handlers["user_state_changed"](SimpleNamespace(new_state="speaking"))
        handlers["user_state_changed"](SimpleNamespace(new_state="listening"))
        await asyncio.sleep(0)

    asyncio.run(simulate())
    player.start.assert_not_called()
    tts.assert_called_once_with(
        model="bulbul:v4-flash",
        speaker="chaitra_kn_conversation",
        pace=1.05,
        speech_sample_rate=16000,
        output_audio_codec="linear16",
        min_buffer_size=50,
        max_chunk_length=150,
        pitch=0.0,
        loudness=1.0,
        temperature=0.65,
        target_language_code="kn-IN",
    )
    assert session.start.call_args.kwargs["record"] is False
    audio_input = session.start.call_args.kwargs["room_options"].audio_input
    assert audio_input.sample_rate == 16000
    assert audio_input.num_channels == 1
    assert audio_input.frame_size_ms == 50
    assert audio_input.auto_gain_control is False
    assert audio_input.noise_cancellation is None
    voice.update_options.assert_any_call(target_language_code="kn-IN")
    packets = [json.loads(c.args[0]) for c in publish.call_args_list]
    assert packets[-2:] == [{"callerSpeaking": True}, {"callerSpeaking": False}]
    assert packets[0] == {
        "ready": True,
        "isolation": {"mode": "off", "active": False, "bypassed": False, "reason": ""},
    }
    assert packets[1] == {"role": "assistant", "text": "sample", "latency": 0.6, "ttft": 0.15}
    assert packets[2]["usage"]["input"] == 0
    assert all(c.kwargs["topic"] == "trial" for c in publish.call_args_list)


def test_sarvam_single_key(monkeypatch):
    monkeypatch.setattr(main.config, "PROVIDER", "sarvam")
    monkeypatch.setattr(main.config, "MODEL", "sarvam-105b-conversations")
    for key in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        monkeypatch.setenv(key, "test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    assert main.config.missing() == ["SARVAM_API_KEY"]
    monkeypatch.setenv("SARVAM_API_KEY", "test")
    assert not main.config.missing()
    constructor = Mock()
    monkeypatch.setattr(main.sarvam, "LLM", constructor)
    assert main.model() is constructor.return_value
    constructor.assert_called_once_with(
        model="sarvam-105b-conversations", base_url="https://api.sarvam.ai/v2", max_tokens=150
    )


def test_noise_guard_keeps_voice_interruptions(monkeypatch):
    load = Mock()
    session = Mock()
    monkeypatch.setattr(main.silero.VAD, "load", load)
    monkeypatch.setattr(main.sarvam, "STT", Mock())
    monkeypatch.setattr(main, "model", Mock())
    monkeypatch.setattr(main, "AgentSession", session)
    main.make_session(Mock())
    thresholds = load.call_args.kwargs
    assert thresholds["activation_threshold"] > thresholds["deactivation_threshold"]
    assert thresholds["prefix_padding_duration"] >= thresholds["min_speech_duration"] > 0.1
    options = session.call_args.kwargs["turn_handling"]["interruption"]
    assert options["enabled"] and options["min_words"] == 0
    assert options["resume_false_interruption"] is False
    assert options["min_duration"] >= 0.3


def test_language_lock_recovers_from_opening_english_noise():
    from apps.agent.language import resolve_language

    # Stray English coworker chatter during greeting sets an implicit English lock.
    locked, explicit = resolve_language("The email from yesterday.", None, False, "en")
    assert (locked, explicit) == ("en", False)

    # Real Hindi seller sentence recovers cleanly to Hindi.
    locked, explicit = resolve_language("मुझे अपना घर 70 लाख रुपये में बेचना है।", locked, explicit, "hi")
    assert (locked, explicit) == ("hi", False)

    # Borrowed English words do not switch away from Hindi.
    locked, explicit = resolve_language("70 lakh budget", locked, explicit, "en")
    assert (locked, explicit) == ("hi", False)

    # Marathi recovery from opening English chatter.
    mr_locked, mr_explicit = resolve_language(
        "नमस्कार, टिळकवाडीत दोन बेडरूमचा फ्लॅट भाड्याने हवा आहे.", "en", False, "mr"
    )
    assert (mr_locked, mr_explicit) == ("mr", False)

    # Kannada recovery from opening English chatter.
    kn_locked, kn_explicit = resolve_language("ಹಲೋ, ಶಹಾಪುರ ಕಡೆ 3 BHK ಫ್ಲಾಟ್ ಬೇಕಿತ್ತು.", "en", False, "kn")
    assert (kn_locked, kn_explicit) == ("kn", False)

    # Explicit English request locks firmly even if a Kannada phrase appears later.
    en_locked, en_explicit = resolve_language("Can you speak in English please?", "kn", False, "en")
    assert (en_locked, en_explicit) == ("en", True)
    still_en, still_explicit = resolve_language(
        "ಹಲೋ, ಟಿಳಕವಾಡಿ ಸೈಡ್ ಮನೆ ಬೇಕಿತ್ತು.", en_locked, en_explicit, "kn"
    )
    assert (still_en, still_explicit) == ("en", True)
