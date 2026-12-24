"""Run with python -m apps.agent.main start after configuring the test project."""

import asyncio
import json
import logging
import os
import time
from contextlib import aclosing
from datetime import UTC, datetime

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
    clean,
    delivery,
    endpoint,
    kannada_goodbye,
    listening_cue,
    quiet_tool_turn,
    repair_cue,
    turn_hints,
    with_progress,
)
from apps.agent.isolator import IsolatorMode, IsolatorStatus, create_isolator
from apps.agent.language import NAMES, resolve_language
from apps.agent.pg_inventory import PostgresInventory, RuntimeAgentConfig
from apps.agent.profile import PROFILE
from apps.agent.pronounce import speech_chunks
from apps.agent.trial import TrialActions
from packages.database.session import create_session_factory, database_url, get_engine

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


BASE_CORE = """You are Dhvani (ಧ್ವನಿ), MyMane's AI receptionist in a private simulation.
    If no language is selected, ask which language the caller prefers in the fallback language.
    The greeting was already spoken. Start directly. Use one short thought per sentence.
    Use commas for a breath between connected phrases. No markdown, filler or spoken stage directions.
    Only ask a question when a missing detail blocks the requested action. Never add a courtesy question.
    Once answered, stop. Never suggest a visit unless asked. After tool success give just the result.
    Do not read internal notes like slot availability unless asked. For staff requests use the tool silently.
    Ask renters only for missing locality, bedroom count or monthly budget, one at a time.
    When all three are known, call rentals before answering, including after any change.
    For buyers seeking a flat, house, plot/site or shop, collect locality, property type and max total budget, then call search_purchase.
    If no sale listing matches or the buyer wants follow-up, call buyer_intake and preserve their original budget phrasing.
    For lease enquiries, first clarify whether they are offering a property on lease or looking to take one on lease unless already clear. Never assume a flat.
    When seeking a lease, collect locality, property type and monthly budget, then call search_lease.
    When an owner is offering a property on lease or rent, ask locality (and expected monthly amount if missing), then call lessor_intake.
    Bedrooms are not total rooms. Unknown details like parking and deposit must stay unknown.
    Distinguish buyers, sellers, renters, lease-seekers and owners offering a lease.
    Use only returned active listings. Never quote a withdrawn property. Clear unrelated filters immediately when the caller switches intent mid-call (e.g., buying to renting).
    For a seller with a clear asking price call seller_intake immediately. One lakh is 100000 INR.
    Multiply the lakh count by 100000 or crore count by 10000000. Check the zeros before calling.
    Ask for clarification if an amount or period is uncertain. Never use a rent budget as a sale price.
    For any visit request call check_visit before answering. Do not book.
    On explicit human or callback requests call staff_request immediately with handover or callback.
    If a caller asks for both a visit and a human, use both tools. Explain the simulation.
    Never promise discounts, legal advice, availability outside the tool, callbacks, bookings or transfers.
    Explain human assistance is simulated. Do not request personal information or reveal caller history without verification. Never invent search results. If a lookup fails, explain the failure and offer to retry."""

BASE = (
    BASE_CORE
    + "\n"
    + f"Fallback language: {NAMES[PROFILE.fallback_language]}. "
    + PROFILE.personality
    + "\n"
    + PROFILE.rules
)


def _build_base(runtime: RuntimeAgentConfig | None) -> str:
    fallback = runtime.fallback_language if runtime else PROFILE.fallback_language
    personality = runtime.personality if runtime else PROFILE.personality
    rules = runtime.rules if runtime else PROFILE.rules
    return (
        BASE_CORE
        + "\n"
        + f"Fallback language: {NAMES.get(fallback, 'Kannada')}. "
        + personality
        + "\n"
        + rules
    )


def _runtime_from_db() -> tuple[PostgresInventory | None, RuntimeAgentConfig | None]:
    url = database_url()
    if not url:
        return None, None
    try:
        repo = PostgresInventory(create_session_factory(get_engine(url)))
        return repo, repo.load_active_config()
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning(
            "PostgreSQL unavailable at session start; using default M1 profile and fixtures"
        )
        return None, None


class Ananya(Agent):
    def __init__(
        self,
        voice,
        notify=None,
        *,
        runtime: RuntimeAgentConfig | None = None,
        repository=None,
        lead_sink=None,
        knowledge_lookup=None,
        task_sink=None,
    ) -> None:
        self.runtime = runtime
        self.base_prompt = _build_base(runtime)
        kwargs: dict = {}
        if repository is not None:
            kwargs["repository"] = repository
        if lead_sink is not None:
            kwargs["lead_sink"] = lead_sink
        if knowledge_lookup is not None:
            kwargs["knowledge_lookup"] = knowledge_lookup
        if task_sink is not None:
            kwargs["task_sink"] = task_sink
        self.actions = TrialActions(notify, **kwargs)
        super().__init__(
            instructions=self.base_prompt,
            tools=[
                self.actions.rentals,
                self.actions.search_purchase,
                self.actions.search_lease,
                self.actions.buyer_intake,
                self.actions.seller_intake,
                self.actions.lessor_intake,
                self.actions.search_knowledge,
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
        previous = next(
            (m for m in reversed(turn_ctx.items) if m.type == "message" and m.role == "assistant"),
            None,
        )
        self.closing = target == "kn" and kannada_goodbye(text)
        pace, cue, self.wait = delivery(text)
        interrupted = previous is not None and getattr(previous, "interrupted", False)
        self.recovering = interrupted or repair_cue(text)
        if interrupted:
            cue += " Caller interrupted. Drop the unfinished line. Answer their new point first, using corrected facts. Never restart the greeting."
        elif self.interruptions >= 2:
            cue += " Keep the next answer particularly brief."
        if pace != self.pace:
            if self.voice is not None:
                self.voice.update_options(pace=pace)
            self.pace = pace
        instructions = (
            self.base_prompt + "\n" + cue + "\n" + turn_hints(text, self.actions.seller_price)
        )
        if target:
            instructions += (
                f"\nSelected language: {NAMES[target]}. Keep every sentence in {NAMES[target]}, "
                "including after tool calls. Familiar property terms, BHK, digits and names "
                "are allowed within a sentence. Use native script for ordinary words. "
                "Keep proper names accurate. Only the selected language controls replies, "
                "regardless of the language of previous messages or the latest enquiry."
            )
        if target == "kn":
            kn_style = self.runtime.kannada_style if self.runtime else PROFILE.kannada_style
            instructions += "\n" + kn_style
            instructions += (
                "\nKeep under 30 words. Ask at most one question. Never guess gender."
                " Don't summarize the enquiry before asking. If just the rent ceiling is missing,"
                " ask briefly for their monthly budget. At most two budget questions—if undecided,"
                " accept warmly and stop. Do not claim availability before a search. Without a budget never search."
            )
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
    try:
        while True:
            frames = audio_frames_from_file(path)
            try:
                async for frame in frames:
                    samples = np.frombuffer(frame.data, dtype=np.int16)
                    scaled = np.clip(samples.astype(np.int32) * 8, -32768, 32767).astype(np.int16)
                    yield rtc.AudioFrame(
                        scaled.tobytes(),
                        frame.sample_rate,
                        frame.num_channels,
                        frame.samples_per_channel,
                    )
            finally:
                try:
                    await frames.aclose()
                except RuntimeError:
                    pass
    except GeneratorExit:
        return


@server.rtc_session(agent_name=config.AGENT)
async def entry(ctx: JobContext):
    await ctx.connect()
    await ctx.wait_for_participant()
    pg_repo, runtime_cfg = await asyncio.to_thread(_runtime_from_db)
    voice_model = runtime_cfg.voice_model if runtime_cfg else V.model
    voice_speaker = runtime_cfg.voice_speaker if runtime_cfg else V.speaker
    voice_pace = runtime_cfg.voice_pace if runtime_cfg else V.pace
    fallback_lang = runtime_cfg.fallback_language if runtime_cfg else PROFILE.fallback_language
    greeting = runtime_cfg.greeting if runtime_cfg else PROFILE.greeting
    office_vol = runtime_cfg.office_volume if runtime_cfg else PROFILE.office_volume
    voice = sarvam.TTS(
        model=voice_model,
        pitch=V.pitch if voice_model == "bulbul:v4-flash" else None,
        loudness=V.loudness if voice_model == "bulbul:v4-flash" else None,
        speaker=voice_speaker,
        pace=voice_pace,
        min_buffer_size=200,
        max_chunk_length=500,
        temperature=V.temperature,
        target_language_code=fallback_lang + "-IN",
    )
    session = make_session(voice)
    pending = set()
    started_at = datetime.now(UTC)
    call_t0 = time.monotonic()
    turns: list[dict] = []
    latest_usage: dict = {}
    saved_lead_ids: list[str] = []
    saved_task_info: list[tuple[str, str | None]] = []
    persisted = False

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
            turns.append(
                {
                    "speaker": "caller" if item.role == "user" else "agent",
                    "language": assistant.locked or assistant.detected or fallback_lang,
                    "text": item.text_content,
                    "timestamp_sec": round(time.monotonic() - call_t0, 2),
                }
            )
            metrics = item.metrics or {}
            send(
                role=item.role,
                text=item.text_content,
                latency=metrics.get("e2e_latency"),
                ttft=metrics.get("llm_node_ttft"),
            )

    @session.on("session_usage_updated")
    def updated(ev):
        nonlocal latest_usage
        latest_usage = usage(ev.usage.model_usage)
        send(usage=latest_usage)

    @session.on("error")
    def failure(ev):
        if not ev.error.recoverable:
            send(error=True)

    room_name = getattr(ctx.room, "name", "")

    def _save_lead(lead):
        if pg_repo is None:
            return
        try:
            lead_id = pg_repo.save_lead(lead, source_room=room_name)
            saved_lead_ids.append(lead_id)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("Failed to persist lead for room %s", room_name)

    def _save_task(kind: str):
        if pg_repo is None:
            return
        try:
            task_id, assignee_id = pg_repo.save_staff_task(
                kind,
                source_room=room_name,
                lead_id=saved_lead_ids[-1] if saved_lead_ids else None,
            )
            saved_task_info.append((task_id, assignee_id))
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("Failed to persist task for room %s", room_name)

    assistant = Ananya(
        voice,
        lambda label: send(role="trial", text=label),
        runtime=runtime_cfg,
        repository=pg_repo,
        lead_sink=_save_lead if pg_repo is not None else None,
        knowledge_lookup=pg_repo.search_knowledge if pg_repo is not None else None,
        task_sink=_save_task if pg_repo is not None else None,
    )

    async def _persist_call():
        nonlocal persisted
        if persisted or pg_repo is None or not room_name:
            return
        persisted = True
        if "handover" in assistant.actions.requests:
            outcome = "transferred"
        elif "callback" in assistant.actions.requests:
            outcome = "callback_scheduled"
        else:
            outcome = "none"
        task_id, handler_id = saved_task_info[-1] if saved_task_info else (None, None)
        try:
            await asyncio.to_thread(
                pg_repo.save_call_record,
                room_name=room_name,
                primary_language=assistant.locked or assistant.detected or fallback_lang,
                started_at=started_at,
                ended_at=datetime.now(UTC),
                turns=turns,
                matched_property_ids=list(assistant.actions.matched_references),
                transfer_outcome=outcome,
                usage_counts=latest_usage,
                lead_id=saved_lead_ids[-1] if saved_lead_ids else None,
                task_id=task_id,
                handled_by_employee_id=handler_id,
            )
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning(
                "Failed to persist call record for room %s", room_name
            )

    if pg_repo is not None:
        ctx.add_shutdown_callback(_persist_call)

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
    if office_vol:
        player = BackgroundAudioPlayer(
            ambient_sound=AudioConfig(office_bed(), volume=office_vol, fade_in=0.4)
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
    await session.say(greeting)


if __name__ == "__main__":
    if config.missing():
        raise SystemExit("Configure " + ", ".join(config.missing()))
    cli.run_app(server)
