import asyncio
from unittest.mock import Mock

import pytest
from livekit.agents import llm

from apps.agent.language import NAMES, requested, resolve_language
from apps.agent.main import Ananya


@pytest.mark.parametrize(
    "phrase,code",
    [
        ("Can you speak in English?", "en"),
        ("Please switch to Kannada!", "kn"),
        ("ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡಿ", "kn"),
        ("हिंदी में बात कीजिए", "hi"),
        ("मराठीत बोला", "mr"),
        ("मराठी बोलू शकतेस काय?", "mr"),
        ("तुम्ही मराठी बोलू शकता काय?", "mr"),
        ("इंग्रजीत बोला", "en"),
        ("ಹಿಂದಿಯಲ್ಲಿ ಹೇಳಿ", "hi"),
        ("ಹಾ ಇದೆ ಇದೆ. Hindi-ಯಲ್ಲಿ ಮಾತಾಡು.", "hi"),
        ("बोलना हिंदी में बात कर रहा हूँ।", "hi"),
        ("ಈಗ ಹಿಂದಿ, ಹಿಂದಿ, ಹಿಂದಿ ಒಳಗೆ ಮಾತಾಡಿ", "hi"),
        ("ನೀವು ಹಿಂದಿ ಮಾತಾಡ್ತೀರಾ?", "hi"),
        ("I want to talk in Hindi please", "hi"),
        ("I need an English medium school nearby", None),
        ("Don't switch to Hindi", None),
        ("Does the owner speak Kannada?", None),
        ("My budget is 20000", None),
    ],
)
def test_requests(phrase, code):
    assert requested(phrase) == code


def test_indian_language_lock_ignores_stt_script_slip():
    # Once locked to Marathi, a stray Kannada-script STT slip must not flip back to Kannada.
    lang, explicit = resolve_language(
        "ನನ್ನ ಹೆಸರು ಅದ್ರುಶ್.", locked="mr", explicit_lock=False, detected="kn"
    )
    assert lang == "mr"
    assert explicit is False
    # Accidental English lock still recovers to native script.
    lang2, explicit2 = resolve_language(
        "ನನಗೆ ಫ್ಲಾಟ್ ಬೇಕು", locked="en", explicit_lock=False, detected="kn"
    )
    assert lang2 == "kn"
    assert explicit2 is False


def test_every_language_pair():
    async def run():
        for initial in NAMES:
            for code, name in NAMES.items():
                voice = Mock()
                agent = Ananya(voice)
                assert agent.locked is None
                agent.detected = initial
                ctx = llm.ChatContext()
                system = ctx.add_message(role="system", content="initial")
                for text in ("Tilakwadi", f"Please speak in {name}", "My budget is 18000"):
                    msg = ctx.add_message(role="user", content=text)
                    await agent.on_user_turn_completed(ctx, msg)
                assert agent.locked == code
                assert name in system.text_content
                assert system.text_content == agent.instructions
                assert ctx.items[1].text_content == "Tilakwadi"
                assert [
                    c.kwargs["target_language_code"]
                    for c in voice.update_options.call_args_list
                    if "target_language_code" in c.kwargs
                ][-1] == code + "-IN"

    asyncio.run(run())
