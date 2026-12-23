"""Run with python -m apps.agent.main start after configuring the test project."""

import asyncio
import json
import logging
import os
import time
from contextlib import aclosing

import numpy as np
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    AudioConfig,
    BackgroundAudioPlayer,
    BuiltinAudioClip,
    JobContext,
    cli,
    room_io,
)
from livekit.agents.utils.audio import audio_frames_from_file
from livekit.plugins import openai, sarvam, silero
from livekit.rtc.participant import PublishTrackError

from apps import config
from apps.agent.behavior import (
    ACK,
    Silence,
    T,
    V,
    budget_pause,
    clean,
    delivery,
    endpoint,
    intake_question,
    kannada_goodbye,
    kannada_turn,
    listening_cue,
    property_question,
    quiet_tool_turn,
    rental_answer,
    repair_cue,
    revised_budget,
    trial_reply,
    with_progress,
)
from apps.agent.isolator import IsolatorMode, IsolatorStatus, create_isolator
from apps.agent.language import NAMES, resolve_language
from apps.agent.profile import PROFILE
from apps.agent.pronounce import speech_chunks
from apps.agent.trial import TrialActions

server = AgentServer(host="127.0.0.1", num_idle_processes=1)


def model():
    if config.PROVIDER == "sarvam":
        return sarvam.LLM(model=config.MODEL, base_url="https://api.sarvam.ai/v2")
    if config.PROVIDER == "openai":
        return openai.LLM(model=config.MODEL)
    return openai.LLM(
        model=config.MODEL, base_url=os.environ["LLM_BASE_URL"], api_key=os.environ["LLM_API_KEY"]
    )


def make_session(voice: sarvam.TTS):
    return AgentSession(
        turn_handling={
            "preemptive_generation": {"enabled": False},
            "endpointing": {"mode": "fixed", "min_delay": T.normal, "max_delay": T.incomplete},
            "interruption": {
                "mode": "vad",
                "enabled": True,
                "min_duration": T.interrupt,
                # Sarvam may only finalize words after several seconds. Pause on voice,
                # then let false-interruption recovery resume unconfirmed speech.
                "min_words": 0,
                "resume_false_interruption": True,
                "false_interruption_timeout": T.resume,
            },
        },
        user_away_timeout=None,
        stt=sarvam.STT(language="unknown"),
        tts=voice,
        # Require sustained speech, retain the onset and release short noise tails.
        vad=silero.VAD.load(
            activation_threshold=0.65,
            deactivation_threshold=0.50,
            min_speech_duration=0.16,
            min_silence_duration=0.38,
            prefix_padding_duration=0.35,
        ),
        llm=model(),
    )


def usage(items):
    counts = {"input": 0, "output": 0, "characters": 0, "audio": 0.0}
    for item in items:
        if item.type == "llm_usage":
            counts["input"] += item.input_tokens
            counts["output"] += item.output_tokens
        elif item.type == "stt_usage":
            counts["audio"] += item.audio_duration
        elif item.type == "tts_usage":
            counts["characters"] += item.characters_count
    return counts


BASE = (
    """You are Dhvani (ಧ್ವನಿ), MyMane's AI receptionist in a private simulation.
    If no language is selected, ask which language the caller prefers in the fallback language.
    The greeting was already spoken. Start directly. Use one short thought per sentence.
    Use commas for a breath between connected phrases. No markdown, filler or spoken stage directions.
    Only ask a question when a missing detail blocks the requested action. Never add a courtesy question.
    Once answered, stop. Never suggest a visit unless asked. After tool success give just the result.
    Do not read internal notes like slot availability unless asked. For staff requests use the tool silently.
    Ask renters only for missing locality, bedroom count or monthly budget, one at a time.
    When all three are known, call rentals before answering, including after any change.
    Bedrooms are not total rooms. Unknown details like parking and deposit must stay unknown.
    For lease enquiries first clarify offering vs seeking unless already clear. Never assume a flat.
    Distinguish buyers, sellers, renters and owners offering a lease. Never imply a search for unsupported inventory.
    Use only returned active listings. Never quote a withdrawn property. Clear unrelated filters on intent changes.
    For a seller with a clear asking price call seller_intake immediately. One lakh is 100000 INR.
    Multiply the lakh count by 100000 or crore count by 10000000. Check the zeros before calling.
    Ask for clarification if an amount or period is uncertain. Never use a rent budget as a sale price.
    For any visit request call check_visit before answering. Do not book.
    On explicit human or callback requests call staff_request immediately with handover or callback.
    If a caller asks for both a visit and a human, use both tools. Explain the simulation.
    Never promise discounts, legal advice, availability outside the tool, callbacks, bookings or transfers.
    Explain human assistance is simulated. Do not request personal information. Never invent search results. If a lookup fails, explain the failure and offer to retry."""
    + "\n"
    + f"Fallback language: {NAMES[PROFILE.fallback_language]}. "
    + PROFILE.personality
    + "\n"
    + PROFILE.rules
)


class Ananya(Agent):
    def __init__(self, voice, notify=None) -> None:
        self.actions = TrialActions(notify)
        super().__init__(
            instructions=BASE,
            tools=[
                self.actions.rentals,
                self.actions.seller_intake,
                self.actions.check_visit,
                self.actions.staff_request,
            ],
        )
        self.voice = voice
        self.detected: str | None = None
        self.locked: str | None = None
        self.explicit_lock = False
        self.wait = 0
        self.pace = V.pace
        self.interruptions = 0
        self.closing = False
        self.recovering = False
        self.just_searched = False
        self.short_reply: str | None = None
        self.goodbye = False
        self.overlap = False
        self.started = time.monotonic()
        self.sent: set[float] = set()

    async def stt_node(self, audio, model_settings):
        from livekit.agents import stt

        async for event in Agent.default.stt_node(self, audio, model_settings):
            if (
                event.type
                in (stt.SpeechEventType.INTERIM_TRANSCRIPT, stt.SpeechEventType.FINAL_TRANSCRIPT)
                and event.alternatives
            ):
                text = event.alternatives[0].text
                if (self.overlap or self.session.agent_state == "speaking") and (
                    clean(text) in ACK or listening_cue(text)
                ):
                    continue
                self.session.update_options(endpointing_opts={"min_delay": endpoint(text)})
            yield event

    async def llm_node(self, chat_ctx, tools, model_settings):
        if self.short_reply:
            yield self.short_reply
            return
        if self.goodbye:
            yield "ಆಯ್ತು, ಧನ್ಯವಾದಗಳು."
            return
        if self.locked == "kn" and (reply := trial_reply(chat_ctx.items)):
            self.just_searched = (
                next(
                    (m.name for m in reversed(chat_ctx.items) if m.type == "function_call_output"),
                    None,
                )
                == "rentals"
            )
            line, self.closing = reply
            yield line
            return
        stream = Agent.default.llm_node(self, chat_ctx, tools, model_settings)
        if self.recovering:
            stream = quiet_tool_turn(stream)
        async with aclosing(
            with_progress(stream, self.locked or PROFILE.fallback_language, self.started, self.sent)
        ) as parts:
            async for part in parts:
                yield part

    async def tts_node(self, text, model_settings):
        lang = self.locked or PROFILE.fallback_language

        async for frame in Agent.default.tts_node(self, speech_chunks(text, lang), model_settings):
            yield frame

    async def on_user_turn_completed(self, turn_ctx, new_message):
        text = new_message.text_content or ""
        target, self.explicit_lock = resolve_language(
            text, self.locked, self.explicit_lock, self.detected
        )
        self.started = asyncio.get_running_loop().time()
        self.sent = set()
        self.goodbye = target == "kn" and kannada_goodbye(text)
        self.short_reply = budget_pause(text, turn_ctx.items) if target == "kn" else None
        previous = next(
            (m for m in reversed(turn_ctx.items) if m.type == "message" and m.role == "assistant"),
            None,
        )
        opening = not any(
            m.type == "message" and m.role == "user" and m.id != new_message.id
            for m in turn_ctx.items
        )
        if target == "kn" and not self.short_reply:
            self.short_reply = property_question(text)
        if target == "kn" and opening:
            self.short_reply = intake_question(text) or self.short_reply
        can_correct = self.just_searched
        self.just_searched = False
        if (
            target == "kn"
            and can_correct
            and self.actions.filters
            and (amount := revised_budget(text))
        ):
            locality, beds, _ = self.actions.filters
            result = await self.actions.rentals(locality, beds, amount)
            self.short_reply = rental_answer(text, result)
            self.just_searched = True
        self.closing = self.goodbye
        pace, cue, self.wait = delivery(text)
        interrupted = previous is not None and getattr(previous, "interrupted", False)
        self.recovering = target == "kn" and (interrupted or repair_cue(text))
        if interrupted:
            cue += " Caller interrupted. Drop the unfinished line. Answer their new point first, using corrected facts. Never restart the greeting."
        elif self.interruptions >= 2:
            cue += " Keep the next answer particularly brief."
        if pace != self.pace:
            if self.voice is not None:
                self.voice.update_options(pace=pace)
            self.pace = pace
        instructions = BASE + "\n" + cue
        if target:
            instructions += (
                f"\nSelected language: {NAMES[target]}. Keep every sentence in {NAMES[target]}, "
                "including after tool calls. Familiar property terms, BHK, digits and names "
                "are allowed within a sentence. Use native script for ordinary words. "
                "Keep proper names accurate. Only the selected language controls replies, "
                "regardless of the language of previous messages or the latest enquiry."
            )
        if target == "kn":
            instructions += "\n" + PROFILE.kannada_style
            instructions += (
                "\nKeep under 30 words. Ask at most one question. Never guess gender."
                " Don't summarize the enquiry before asking. If just the rent ceiling is missing,"
                " say only ತಿಂಗಳಿಗೆ ಎಷ್ಟರೊಳಗೆ ನೋಡೋಣ? If unclear, confirm only what is uncertain."
                " At most two budget questions. If undecided accept immediately and stop."
                " Do not claim availability before a search. Without a budget never search. No further questions after a refusal or wrong number."
            )
            instructions += "\n" + kannada_turn(text, self.actions.seller_price)
        if self.instructions != instructions:
            await self.update_instructions(instructions)
        # LiveKit snapshots the current turn before invoking this hook.
        for item in turn_ctx.items:
            if item.type == "message" and item.role == "system":
                item.content = [instructions]
                break
        if target and self.locked != target and self.voice is not None:
            self.voice.update_options(target_language_code=target + "-IN")
        self.locked = target


async def office_bed():
    # The bundled clip measures about -55 dBFS RMS. Bring it to -37 dBFS
    # before applying the profile's 18% mix, targeting about -52 dBFS.
    path = BuiltinAudioClip.OFFICE_AMBIENCE.path()
    while True:
        async with aclosing(audio_frames_from_file(path)) as frames:
            async for frame in frames:
                samples = np.frombuffer(frame.data, dtype=np.int16)
                scaled = np.clip(samples.astype(np.int32) * 8, -32768, 32767).astype(np.int16)
                yield rtc.AudioFrame(
                    scaled.tobytes(),
                    frame.sample_rate,
                    frame.num_channels,
                    frame.samples_per_channel,
                )


@server.rtc_session(agent_name=config.AGENT)
async def entry(ctx: JobContext):
    await ctx.connect()
    await ctx.wait_for_participant()
    voice = sarvam.TTS(
        model=V.model,
        pitch=V.pitch if V.model == "bulbul:v4-flash" else None,
        loudness=V.loudness if V.model == "bulbul:v4-flash" else None,
        speaker=V.speaker,
        pace=V.pace,
        min_buffer_size=30,
        temperature=V.temperature,
        target_language_code=PROFILE.fallback_language + "-IN",
    )
    session = make_session(voice)
    pending = set()

    def send(**fields):
        task = asyncio.create_task(
            ctx.room.local_participant.publish_data(
                json.dumps(fields), topic="trial", reliable=True
            )
        )
        pending.add(task)
        task.add_done_callback(pending.discard)

    @session.on("user_input_transcribed")
    def language(ev):
        if ev.is_final and ev.language:
            lang = str(ev.language).split("-")[0].lower()
            if lang in NAMES:
                assistant.detected = lang

    @session.on("conversation_item_added")
    def message(ev):
        item = ev.item
        if item.type == "message" and item.role in ("user", "assistant") and item.text_content:
            if item.role == "assistant" and getattr(item, "interrupted", False):
                assistant.interruptions += 1
            metrics = item.metrics or {}
            send(
                role=item.role,
                text=item.text_content,
                latency=metrics.get("e2e_latency"),
                ttft=metrics.get("llm_node_ttft"),
            )

    @session.on("session_usage_updated")
    def updated(ev):
        send(usage=usage(ev.usage.model_usage))

    @session.on("error")
    def failure(ev):
        if not ev.error.recoverable:
            send(error=True)

    assistant = Ananya(voice, lambda label: send(role="trial", text=label))

    async def finish():
        await ctx.room.local_participant.publish_data(
            json.dumps({"ended": True}), topic="trial", reliable=True
        )
        session.shutdown()

    @session.on("user_state_changed")
    def overlap(event):
        send(callerSpeaking=event.new_state == "speaking")
        if event.new_state == "speaking":
            assistant.overlap = session.agent_state == "speaking"

    idle = Silence(session, assistant, finish)
    session.on("user_state_changed")(idle.changed)
    session.on("agent_state_changed")(idle.changed)
    session.on("close")(idle.close)

    mode = config.voice_isolator_mode()
    iso_mode: IsolatorMode = (
        "agent" if mode == "agent" else "voicebot" if mode == "voicebot" else "off"
    )
    isolator = create_isolator(
        mode,
        config.voice_isolator_dir(),
        on_bypass=lambda reason: send(
            isolation=IsolatorStatus(
                mode=iso_mode,
                active=False,
                bypassed=True,
                reason=reason,
            ).as_dict()
        ),
    )
    if isolator is not None:
        ctx.add_shutdown_callback(isolator.aclose)
        await isolator.prepare_async()

    room_options = room_io.RoomOptions(
        audio_input=room_io.AudioInputOptions(
            sample_rate=16000,
            num_channels=1,
            frame_size_ms=50,
            auto_gain_control=False,
            noise_cancellation=isolator if isolator and isolator.enabled else None,
        )
    )
    await session.start(agent=assistant, room=ctx.room, room_options=room_options, record=False)
    if PROFILE.office_volume:
        player = BackgroundAudioPlayer(
            ambient_sound=AudioConfig(office_bed(), volume=PROFILE.office_volume, fade_in=0.4)
        )
        ctx.add_shutdown_callback(player.aclose)
        try:
            await player.start(room=ctx.room)
        except (OSError, RuntimeError, PublishTrackError):
            logging.getLogger(__name__).warning("Office audio unavailable, continuing with speech")
    iso_status = (
        isolator.status.as_dict()
        if isolator is not None
        else IsolatorStatus(mode="off", active=False, bypassed=False).as_dict()
    )
    send(ready=True, isolation=iso_status)
    await session.say(PROFILE.greeting)


if __name__ == "__main__":
    if config.missing():
        raise SystemExit("Configure " + ", ".join(config.missing()))
    cli.run_app(server)
