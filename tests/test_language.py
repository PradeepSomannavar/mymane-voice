import asyncio
from unittest.mock import Mock

import pytest
from livekit.agents import llm

from apps.agent.language import NAMES, requested
from apps.agent.main import Ananya


@pytest.mark.parametrize(
    "phrase,code",
    [
        ("Can you speak in English?", "en"),
        ("Please switch to Kannada!", "kn"),
        ("ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡಿ", "kn"),
        ("हिंदी में बात कीजिए", "hi"),
        ("मराठीत बोला", "mr"),
        ("इंग्रजीत बोला", "en"),
        ("ಹಿಂದಿಯಲ್ಲಿ ಹೇಳಿ", "hi"),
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
