import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from livekit.agents import stt
from pydantic import ValidationError

from apps.agent import behavior as b
from apps.agent.main import Agent, Ananya
from apps.agent.profile import PROFILE, Profile
from apps.agent.pronounce import spoken


@pytest.mark.parametrize(
    "path,value",
    [
        ("voice.pace", 9),
        ("voice.pitch", 0.51),
        ("voice.loudness", 3),
        ("voice.speaker", "priya"),
        ("voice.speaker", "01a0cf16-944c-78eb-9f80-81eb02c4bcb9"),
        ("timing.check", 20),
        ("timing.interrupt", -1),
        ("voice.misspelt", 1),
        ("timing.hold", 5),
        ("check.kn", " "),
    ],
)
def test_invalid_profile(path, value):
    data = PROFILE.model_dump()
    section, key = path.split(".")
    data[section][key] = value
    with pytest.raises(ValidationError):
        Profile.model_validate_json(json.dumps(data))


@pytest.mark.parametrize(
    "lang,amount",
    [
        ("en", "eighteen thousand rupees"),
        ("kn", "ಹದಿನೆಂಟು ಸಾವಿರ ರೂಪಾಯಿ"),
        ("hi", "अठारह हज़ार रुपये"),
        ("mr", "अठरा हजार रुपये"),
    ],
)
def test_spoken_amount(lang, amount):
    assert spoken("₹18,000", lang) == amount
    assert spoken("INR 18000", lang) == amount
    for text in ["₹25L", "₹1.25 Cr", "2 BHK", "1,250 sq.ft", "30×40", "10%"]:
        assert not any(c.isdigit() for c in spoken(text, lang))
    assert spoken("Tilakwadi", lang) == PROFILE.pronunciations["Tilakwadi"].get(lang)
    assert spoken("R1", lang) == "R1"


def test_kannada_greeting_and_brand():
    assert PROFILE.fallback_language == "kn"
    assert PROFILE.greeting.startswith("ಹಲೋ, ಮೈ ಮನೆ ಟೀಮ್ ಇಂದ ಧ್ವನಿ")
    assert "ಎಐ ಸಹಾಯಕಿ" not in PROFILE.greeting
    for lang, expected in {"kn": "ಮೈ ಮನೆ", "en": "My Ma Neh", "mr": "माय मने", "hi": "माय मने"}.items():
        assert spoken("MyMane", lang) == expected


def test_local_units():
    assert spoken("₹1.25 Cr", "en") == "one crore twenty five lakh rupees"
    assert spoken("₹12,500,000", "en") == spoken("₹1.25 Cr", "en")
    assert spoken("₹25L", "en") == "twenty five lakh rupees"
    assert spoken("₹1,25,00,000", "en") == spoken("₹1.25 Cr", "en")
    assert spoken("1,250 sq.ft", "en") == "one thousand two hundred fifty square feet"
    assert spoken("2 BHK 30×40 10%", "en") == "two B H K thirty by forty ten percent"


def test_cues():
    t = PROFILE.timing
    assert b.endpoint("yes") == t.quick
    assert b.endpoint("a flat in...") == t.incomplete
    assert b.endpoint("um...") == t.hesitation
    assert b.endpoint("I'm looking for a two bedroom flat with a balcony") == t.details
    assert b.delivery("एक मिनिट")[2] == t.hold
    assert b.delivery("I already told you my budget")[0] == PROFILE.voice.calm
    assert b.delivery("लवकर")[0] == PROFILE.voice.brisk
    assert b.delivery("ಬಾಡಿಗೆ")[0] == PROFILE.voice.precise


async def pieces(*parts):
    for part in parts:
        yield part


def test_stt_only_filters_overlapping_ack(monkeypatch):
    agent = Ananya(Mock())
    session = Mock(agent_state="speaking")
    monkeypatch.setattr(Ananya, "session", session)

    def stream(*args):
        return pieces(
            *(
                SimpleNamespace(
                    type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                    alternatives=[SimpleNamespace(text=s)],
                )
                for s in ["ಹೌದು", "wait", "actually I need a villa"]
            )
        )

    monkeypatch.setattr(Agent.default, "stt_node", stream)

    async def collect():
        return [ev.alternatives[0].text async for ev in agent.stt_node(None, None)]

    assert asyncio.run(collect()) == ["wait", "actually I need a villa"]
    session.agent_state = "listening"
    agent.overlap = True
    assert asyncio.run(collect())[0] == "wait"
    agent.overlap = False
    assert asyncio.run(collect())[0] == "ಹೌದು"


def test_chunked_price(monkeypatch):
    agent = Ananya(Mock())
    agent.locked = "en"
    monkeypatch.setattr(Agent.default, "tts_node", lambda agent, text, settings: text)

    async def collect():
        return "".join(
            [s async for s in agent.tts_node(pieces("₹1.", "25 Cr. Tilak", "wadi"), None)]
        )

    assert asyncio.run(collect()) == "one crore twenty five lakh rupees. Tilak Wadi"


def test_progress(monkeypatch):
    monkeypatch.setattr(b, "T", SimpleNamespace(processing=0.01, progress=0.02))

    async def slow():
        await asyncio.sleep(0.04)
        yield "result"

    async def run():
        start = asyncio.get_running_loop().time()
        sent = set()

        async def collect(stream):
            return [
                v async for v in b.with_progress(stream, "mr", start, sent) if isinstance(v, str)
            ]

        assert await collect(pieces("fast")) == ["fast"]
        assert await collect(slow()) == [
            PROFILE.processing.mr + " ",
            PROFILE.progress.mr + " ",
            "result",
        ]
        assert await collect(slow()) == ["result"]

    asyncio.run(run())


def test_silence_and_cancellation(monkeypatch):
    async def run():
        voice = SimpleNamespace(wait=60, locked="kn")
        session = Mock(agent_state="listening", user_state="listening")

        def say(*args, **kwargs):
            handle = asyncio.get_running_loop().create_future()
            handle.interrupted = False
            handle.set_result(None)
            return handle

        session.say.side_effect = say
        finish = AsyncMock()
        idle = b.Silence(session, voice, finish)
        idle.changed(None)
        task = idle.task
        session.user_state = "speaking"
        idle.changed(None)
        await asyncio.sleep(0)
        assert task.cancelled()
        session.say.assert_not_called()
        session.user_state = "listening"
        session.agent_state = "thinking"
        idle.changed(None)
        assert idle.task is None
        session.agent_state = "listening"
        sleep = AsyncMock()
        monkeypatch.setattr(b.asyncio, "sleep", sleep)
        await idle.run()
        assert [c.args[0] for c in sleep.await_args_list] == [60, 6, 13]
        assert [c.args[0] for c in session.say.call_args_list] == [
            PROFILE.check.kn,
            PROFILE.again.kn,
            PROFILE.goodbye.kn,
        ]
        finish.assert_awaited_once()

    asyncio.run(run())


def test_chaitra_fixed_speed():
    for text in ("Hello", "Please hurry", "I am confused", "Rent 18000"):
        assert b.delivery(text)[0] == 1.05


def test_early_audio_and_safe_boundaries():
    from apps.agent.pronounce import speech_chunks

    async def run():
        chunks = []

        async def stream():
            yield "ನಿಮಗೆ ಯಾವ ಏರಿಯಾದಲ್ಲಿ "
            assert chunks
            yield "ಮನೆ ಬೇಕು? "
            yield "₹17,"
            yield "500. Sadashiv "
            yield "Nagar"

        async for chunk in speech_chunks(stream(), "kn"):
            chunks.append(chunk)
        assert "".join(chunks) == spoken("ನಿಮಗೆ ಯಾವ ಏರಿಯಾದಲ್ಲಿ ಮನೆ ಬೇಕು? ₹17,500. Sadashiv Nagar", "kn")

    asyncio.run(run())


def test_office_audio_decodes():
    from apps.agent.main import office_bed

    async def run():
        stream = office_bed()
        try:
            frame = await anext(stream)
            assert frame.sample_rate == 48000 and frame.samples_per_channel > 0
        finally:
            await stream.aclose()

    asyncio.run(run())


def test_connected_kannada_team():
    from apps.agent.pronounce import speech_chunks

    async def run():
        chunks = [
            s async for s in speech_chunks(pieces("ಹಲೋ, ಮೈ ಮನೆ ಟೀಮ್ ", "ಇಂದ ಧ್ವನಿ ಮಾತಾಡ್ತಿದ್ದೀನಿ."), "kn")
        ]
        assert "".join(chunks) == "ಹಲೋ, ಮೈ ಮನೆ ಟೀಮಿಂದ ಧ್ವನಿ ಮಾತಾಡ್ತಿದ್ದೀನಿ."

    asyncio.run(run())


def test_kn_bhk_and_room_distinction():
    assert spoken("2 BHK", "kn") == "ಟೂ ಬಿ ಎಚ್ ಕೆ"
    assert spoken("2bhk", "kn") == "ಟೂ ಬಿ ಎಚ್ ಕೆ"
    assert spoken("ಎರಡು ಕೋಣೆಗಳು", "kn") == "ಎರಡು ಕೋಣೆಗಳು"
    assert spoken("₹2,000", "kn") == "ಎರಡು ಸಾವಿರ ರೂಪಾಯಿ"
    assert spoken("2 BHK", "en") == "two B H K"


def test_kannada_followups():
    assert spoken("70 ಲಕ್ಷ ರೂಪಾಯಿ", "kn") == "ಎಪ್ಪತ್ತು ಲಕ್ಷ ರೂಪಾಯಿ"
    assert spoken("1.5 ಕೋಟಿ", "kn") == "1.5 ಕೋಟಿ"
    assert "7000000" in b.kannada_turn("ಮನೆ ಅಲ್ಲ, ಸೈಟ್", 7000000)
    assert "ಪಾರ್ಕಿಂಗ್" in b.kannada_turn("ಪಾರ್ಕಿಂಗ್ ಇದೆಯಾ?", None)
    assert "ಕೊಡ್ತಿದ್ದೀರಾ" in b.kannada_turn("ಲೀಸ್ ಬಗ್ಗೆ ಕೇಳಬೇಕಿತ್ತು", None)
    assert b.kannada_goodbye("ಸರಿ, ಥ್ಯಾಂಕ್ಸ್.")
    assert b.kannada_goodbye("Okay, thanks.")
    assert not b.kannada_goodbye("ಥ್ಯಾಂಕ್ಸ್, ಇನ್ನೊಂದು ಪ್ರಶ್ನೆ")


def test_closing_requires_current_standalone_success():
    caller = SimpleNamespace(type="message", role="user")
    result = SimpleNamespace(
        type="function_call_output",
        name="staff_request",
        is_error=False,
        output="One simulated handover request only.",
    )
    assert "ಕನೆಕ್ಟ್" in b.trial_reply([caller, result])[0]
    assert b.trial_reply([caller, result, caller]) is None
    assert b.trial_reply([caller, result, result]) is None
    result.output = "One simulated callback request only."
    assert "ಕಾಲ್‌ಬ್ಯಾಕ್" in b.trial_reply([caller, result])[0]
    result.is_error = True
    assert b.trial_reply([caller, result]) is None


def test_closing_waits_without_reopening(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr(b.asyncio, "sleep", sleep)
    session = Mock(agent_state="listening", user_state="listening")
    finish = AsyncMock()
    asyncio.run(b.Silence(session, SimpleNamespace(closing=True), finish).run())
    sleep.assert_awaited_once_with(b.T.goodbye)
    session.say.assert_not_called()
    finish.assert_awaited_once()
    assert b.endpoint("ನನ್ನ ಬಜೆಟ್...") == b.T.incomplete


def test_rental_answer_uses_actual_result_and_stops():
    from apps.agent.trial import search

    caller = SimpleNamespace(type="message", role="user", text_content="ಪಾರ್ಕಿಂಗ್ ಇದೆಯಾ?")
    result = SimpleNamespace(
        type="function_call_output",
        name="rentals",
        is_error=False,
        output=search("Tilakwadi", 2, 18000),
    )
    answer, closing = b.trial_reply([caller, result])
    assert "17500" in answer and "ಪಾರ್ಕಿಂಗ್" in answer and "?" not in answer and not closing
    result.output = search("Tilakwadi", 2, 16000)
    answer, _ = b.trial_reply([caller, result])
    assert "ಸಿಗ್ತಿಲ್ಲ" in answer and "17500" not in answer and "?" not in answer


@pytest.mark.parametrize("cue", ["ಹ್ಮ್, ಸರಿ.", "ಹೂಂ", "hmm", "ಹಾಂ", "ஹ்ம்ம், சரி."])
def test_thinking_pause(cue):
    assert b.endpoint(cue) == b.T.hesitation
    assert b.delivery(cue)[0] == 1.05
    assert "acknowledgement" in b.kannada_turn(cue, None)


def test_confirmation_and_details_are_not_hesitation():
    assert b.endpoint("ಹೌದು") == b.T.quick
    assert not b.listening_cue("ಹ್ಮ್, ಹದಿನೆಂಟು ಸಾವಿರ")
    assert not b.listening_cue("ಹೌದಾ?")


def test_budget_pause_respects_the_last_question():
    def reply(line):
        return SimpleNamespace(type="message", role="assistant", text_content=line)

    first = reply("ತಿಂಗಳಿಗೆ ನಿಮ್ಮ ಬಜೆಟ್ ಎಷ್ಟಿರಬಹುದು?")
    second = reply(b.budget_pause("ಹ್ಮ್, ಸರಿ.", [first]))
    assert second.text_content == "ತಿಂಗಳಿಗೆ ಅಂದಾಜು ಎಷ್ಟು?"
    for text in ("ಇನ್ನೂ ಬಜೆಟ್ ಫಿಕ್ಸ್ ಮಾಡಿಲ್ಲ.", "ಗೊತ್ತಿಲ್ಲ", "ಹ್ಮ್"):
        assert b.budget_pause(text, [first, second]) == "ಪರವಾಗಿಲ್ಲ, ಬಜೆಟ್ ಆಮೇಲೆ ನೋಡೋಣ."
    assert b.budget_pause("ಸರಿ", [first, reply("ಪಾರ್ಕಿಂಗ್ ಬೇಕಾ?")]) is None
    assert b.budget_pause("ಹೌದು", [reply("ತಿಂಗಳಿಗೆ 18000 ಅಂದ್ರಾ?")]) is None
    assert b.budget_pause("ಬಜೆಟ್ ಫಿಕ್ಸ್ ಮಾಡಿಲ್ಲ, ಆಫೀಸಿಗೆ ಕನೆಕ್ಟ್ ಮಾಡಿ", [first]) is None
    assert b.budget_pause("ತಿಂಗಳಿಗೆ ಹದಿನೆಂಟು ಸಾವಿರ", [first, second]) is None
    assert b.budget_pause("ಗೊತ್ತಿಲ್ಲ", []) is None


def test_direct_opening_preserves_other_intents():
    rental = "ಹಲೋ, ತಿಳಕವಾಡಿ ಸೈಡ್ ಬಾಡಿಗೆಗೆ 2 ಬಿ.ಎಚ್.ಕೆ ಬೇಕಿತ್ತು."
    for bhk in ("ಬಿ.ಎಚ್.ಕೆ", "ಬಿಹೆಚ್ಕೆ", "ಬಿಎಚ್‌ಕೆ", "BHK", "ಬಿ ಎಚ್ ಕೆ"):
        assert b.intake_question(rental.replace("ಬಿ.ಎಚ್.ಕೆ", bhk)) == "ತಿಂಗಳಿಗೆ ಎಷ್ಟರೊಳಗೆ ನೋಡೋಣ?"
    assert b.intake_question("ನನ್ನ ಸೈಟ್ ಮಾರಬೇಕಿತ್ತು.") == "ಎಷ್ಟು ಬೆಲೆ ಅಂದ್ಕೊಂಡಿದ್ದೀರಾ?"
    for text in (
        rental + " ಬಜೆಟ್ 18000",
        rental + " ಪಾರ್ಕಿಂಗ್ ಇದೆಯಾ?",
        "ನನ್ನ ಸೈಟ್ ಮಾರಬೇಕು, ಕಾಲ್ ಮಾಡಿ",
        "ತಿಳಕವಾಡಿ ಸೈಡ್ 2 BHK ಬೇಕಿತ್ತು",
    ):
        assert b.intake_question(text) is None


def test_repair_only_after_frustration():
    from apps.agent.trial import search

    caller = SimpleNamespace(
        type="message", role="user", text_content="ನಾನಾಗಲೇ ಹೇಳಿದ್ನಲ್ಲ ಬಜೆಟ್ ಹದಿನಾರು ಸಾವಿರ"
    )
    result = SimpleNamespace(
        type="function_call_output",
        name="rentals",
        is_error=False,
        output=search("Tilakwadi", 2, 16000),
    )
    reply, _ = b.trial_reply([caller, result])
    assert reply.startswith("ಕ್ಷಮಿಸಿ,") and "ಹದಿನಾರು" not in reply
    caller.text_content = "ಹದಿನೆಂಟು ಸಾವಿರ"
    result.output = search("Tilakwadi", 2, 18000)
    reply, _ = b.trial_reply([caller, result])
    assert "17500" in reply and "ಕ್ಷಮಿಸಿ" not in reply and "BHK" not in reply


def test_interrupted_tool_turn_suppresses_only_narration():
    from livekit.agents.llm.llm import ChatChunk, ChoiceDelta, FunctionToolCall

    tool = FunctionToolCall(name="rentals", arguments="{}", call_id="search")
    text = ChatChunk(id="1", delta=ChoiceDelta(content="ಹುಡುಕ್ತೀನಿ"))
    action = ChatChunk(id="2", delta=ChoiceDelta(content=".", tool_calls=[tool]))
    end = ChatChunk(id="3")

    async def source(parts):
        for part in parts:
            yield part

    async def run():
        output = [part async for part in b.quiet_tool_turn(source([text, action, end]))]
        assert output[0].delta.content is None and output[1].delta.content is None
        assert output[1].delta.tool_calls == [tool] and output[2] == end
        assert [part async for part in b.quiet_tool_turn(source([text, end]))] == [text, end]
        assert text.delta.content == "ಹುಡುಕ್ತೀನಿ"
        assert len([part async for part in b.quiet_tool_turn(source([text] * 130))]) == 130

    asyncio.run(run())


def test_revised_budget_needs_unambiguous_rupees():
    for text in (
        "ಬಜೆಟ್ 16 ಲಕ್ಷ",
        "ಬಜೆಟ್ 16000, ಪಾರ್ಕಿಂಗ್ ಇದೆಯಾ?",
        "ಬಜೆಟ್ 16000 ಅಥವಾ 18000",
        "ಬಜೆಟ್ 16",
        "16000",
    ):
        assert b.revised_budget(text) is None
    assert b.revised_budget("ಆ ಬಜೆಟ್ 16,000 ಅಷ್ಟೇ.") == 16000
    assert b.revised_budget("ಅಯ್ಯೋ, ನಾನಾಗಲೇ ಹೇಳಿದ್ನಲ್ಲ, ಬಜೆಟ್ 16,000 ಅಷ್ಟೇ.") == 16000


def test_correction_rechecks_latest_rental_only():
    from livekit.agents import llm

    async def run():
        events = []
        agent = Ananya(None, events.append)
        agent.locked = "kn"
        ctx = llm.ChatContext()
        await agent.actions.rentals("Tilakwadi", 2, 18000)
        ctx.add_message(role="user", content="ಬಾಡಿಗೆಗೆ ಮನೆ ಬೇಕು")
        ctx.add_message(role="assistant", content="ಒಂದು ಆಪ್ಷನ್ ಇದೆ")
        agent.just_searched = True
        msg = ctx.add_message(role="user", content="ಅಯ್ಯೋ, ನಾನಾಗಲೇ ಹೇಳಿದ್ನಲ್ಲ, ಬಜೆಟ್ 16,000 ಅಷ್ಟೇ.")
        await agent.on_user_turn_completed(ctx, msg)
        assert agent.actions.filters == ("Tilakwadi", 2, 16000)
        assert "No active" in events[-1]
        assert agent.short_reply.count("ಕ್ಷಮಿಸಿ") == 1
        assert "16000" not in agent.short_reply
        for line in ("ಸೈಟ್ ಮಾರಬೇಕು", "ಬಜೆಟ್ 25000"):
            await agent.on_user_turn_completed(ctx, ctx.add_message(role="user", content=line))
        assert len(events) == 2

    asyncio.run(run())


def test_local_spoken_terms():
    assert spoken("2BHKಗೆ", "kn") == "ಟೂ ಬಿ ಎಚ್ ಕೆಗೆ"
    assert spoken("3 ಬಿಎಚ್‌ಕೆ", "kn") == "ತ್ರೀ ಬಿ ಎಚ್ ಕೆ"
    assert spoken("2 BHK", "en") == "two B H K"
    assert spoken("ಎರಡು ಕೋಣೆಗಳು", "kn") == "ಎರಡು ಕೋಣೆಗಳು"
    assert "ಮೂವತ್ತು ಬೈ ನಲವತ್ತು" in spoken("30×40 ಸೈಟ್", "kn")
    assert b.property_question("ಲಿಫ್ಟ್ ಮತ್ತೆ ಕಾರ್ ಪಾರ್ಕಿಂಗ್ ಇದೆಯಾ?") == "ಲಿಫ್ಟ್ ಮತ್ತೆ ಪಾರ್ಕಿಂಗ್ ಬಗ್ಗೆ ಇಲ್ಲಿ ಡೀಟೇಲ್ಸ್ ಇಲ್ಲ."
    assert b.property_question("deposit ಎಷ್ಟು?") == "ಡಿಪಾಸಿಟ್ ಬಗ್ಗೆ ಇಲ್ಲಿ ಡೀಟೇಲ್ಸ್ ಇಲ್ಲ."
    assert b.property_question("ಡಿಪಾಸಿಟ್ ಎಷ್ಟು? ಆಫೀಸಿಗೆ ಕನೆಕ್ಟ್ ಮಾಡಿ") is None
    assert b.property_question("ಬಜೆಟ್ 18000. parking ಇದೆಯಾ?") is None
    assert "Owner" in b.kannada_turn("ನನ್ನ ಶಾಪ್ ಲೀಸ್‌ಗೆ ಕೊಡ್ಬೇಕು", None)
    assert "acquire" in b.kannada_turn("ಸೈಟ್ ತಗೋಬೇಕು", None)
    assert "Owner" not in b.kannada_turn("rent ಬಗ್ಗೆ ಕಾಲ್ ಕೊಡಬೇಕು", None)
