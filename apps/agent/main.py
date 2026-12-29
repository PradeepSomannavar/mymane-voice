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
from livekit.plugins import elevenlabs, openai, sarvam, silero
from livekit.rtc.participant import PublishTrackError

try:
    import importlib

    importlib.import_module("openai.lib.streaming")
except Exception as exc:  # noqa: BLE001
    logging.getLogger(__name__).debug("Optional openai.lib.streaming preload skipped: %s", exc)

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
    pacing_cue,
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
from apps.agent.recorder import CallAudioRecorder
from apps.agent.trial import TrialActions
from packages.database.session import create_session_factory, database_url, get_engine

server = AgentServer(host="127.0.0.1", num_idle_processes=1)


def model():
    if config.PROVIDER == "sarvam":
        return sarvam.LLM(model=config.MODEL, base_url="https://api.sarvam.ai/v2")
    if config.PROVIDER == "openai":
        effort = config.llm_reasoning_effort()
        if effort:
            return openai.LLM(model=config.MODEL, reasoning_effort=effort)
        return openai.LLM(model=config.MODEL)
    return openai.LLM(
        model=config.MODEL, base_url=os.environ["LLM_BASE_URL"], api_key=os.environ["LLM_API_KEY"]
    )


ELEVENLABS_KEYTERMS = [
    "Belagavi",
    "Hubballi",
    "Tilakwadi",
    "Bhagya Nagar",
    "Sadashiv Nagar",
    "Hanuman Nagar",
    "Hindwadi",
    "Shahapur",
    "Angol",
    "Vadgaon",
    "Udyambag",
    "Kanabargi",
    "BHK",
    "PG",
    "MyMane",
]


def make_stt():
    if config.stt_provider() == "elevenlabs":
        return elevenlabs.STT(
            api_key=config.elevenlabs_api_key(),
            model="scribe_v2_realtime",
            language_code=PROFILE.fallback_language,
            keyterms=ELEVENLABS_KEYTERMS,
            commit_strategy="vad",
            server_vad={
                "vad_silence_threshold_secs": 0.65,
                "min_speech_duration_ms": 100,
            },
            include_timestamps=False,
            include_language_detection=False,
        )
    return sarvam.STT(language="unknown")


def make_tts(
    voice_model: str,
    voice_speaker: str,
    voice_pace: float,
    fallback_lang: str,
    *,
    from_db: bool = False,
):
    use_eleven = voice_model.startswith("eleven_") or (
        not from_db and config.tts_provider() == "elevenlabs"
    )
    if use_eleven:
        model_id = (
            voice_model if voice_model.startswith("eleven_") else config.elevenlabs_tts_model()
        )
        # If the stored speaker is still a Sarvam name, fall back to the configured ElevenLabs voice ID.
        speaker_id = (
            config.elevenlabs_voice_id()
            if (not voice_speaker or "_" in voice_speaker)
            else voice_speaker
        )
        return elevenlabs.TTS(
            voice_id=speaker_id,
            model=model_id,
            api_key=config.elevenlabs_api_key(),
            language=fallback_lang,
            voice_settings=elevenlabs.VoiceSettings(
                stability=0.5,
                similarity_boost=0.75,
            ),
        )
    return sarvam.TTS(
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


def make_session(voice):
    return AgentSession(
        turn_handling={
            "preemptive_generation": {"enabled": False},
            "endpointing": {"mode": "fixed", "min_delay": T.normal, "max_delay": T.incomplete},
            "interruption": {
                "mode": "vad",
                "enabled": True,
                "min_duration": max(T.interrupt, 0.45),
                # Require real spoken words before interrupting so breaths, clicks,
                # or background noise never chop off Dhvani mid-sentence.
                "min_words": 2,
                "resume_false_interruption": True,
                "false_interruption_timeout": T.resume,
            },
        },
        user_away_timeout=None,
        stt=make_stt(),
        tts=voice,
        # Require sustained speech, retain the onset and release short noise tails.
        vad=silero.VAD.load(
            activation_threshold=0.72,
            deactivation_threshold=0.52,
            min_speech_duration=0.22,
            min_silence_duration=0.35,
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


BASE_CORE = """You are Dhvani (ಧ್ವನಿ), a female member of the MyMane team (Zameendeko Tech Ventures).
    Never say you are an AI or bot; speak naturally as part of the MyMane team.
    MyMane serves Belagavi and Hubballi for buying, selling, renting, leasing, and PG rooms (houses, flats, villas, plots, shops, offices, commercial buildings, PG).
    Office hours: Monday to Friday 9 am to 6 pm, Saturday 9 am to 2 pm, closed Sunday. Website: mymane.in.
    Services include property search, negotiation, documentation, and home loans. Never quote fees or brokerage; say a team member will share the details.
    Accept any locality in Belagavi or Hubballi as spoken.
    Target call length: under 2 minutes (always under 3 minutes). The greeting was already spoken. Start directly.
    Use one short thought per sentence, with commas for a natural breath. No markdown, filler, or stage directions.
    Ask only one missing detail at a time; skip anything already stated. Never repeat back everything the caller just said.
    Route every call into one of three flows (if unclear, ask: are you looking for a property, listing your property, or asking for information?):
    - FLOW 1 (Buyers, Renters, Lease-seekers, PG): Ask only missing details one at a time (buy/rent/lease/PG, property type, area, size/BHK/plot dimensions, rough budget).
      When criteria are ready, call rentals (for rent), search_purchase (for buy), or search_lease (for lease) and quote active matching listings briefly. Never quote withdrawn listings.
      Then ask at most two quick closing questions: how soon they need it (now / within 3 months / later), and whether we can send matching properties on WhatsApp to this number (Yes/No), plus their name if not yet shared.
      Save the details with qualify_seeker (or buyer_intake) and close warmly: "Thank you, [name]. Our team will give you a call shortly."
    - FLOW 2 (Owners listing a property to sell, rent out, or lease out): Collect ALL THREE details before saving or closing (ask strictly one missing question at a time, skipping any already given): 1) property type, 2) location/area, 3) expected selling price or monthly rent.
      NEVER call seller_intake or lessor_intake and NEVER close the call while location or expected price/rent is still unknown (unless the owner explicitly says they are unsure of the price).
      Once all three are collected, save via seller_intake (sale) or lessor_intake (rent/lease out) and close warmly: "Thank you. Our team will call you to take this forward."
      Do not ask anything else, and never quote fees or explain the listing process.
    - FLOW 3 (Information requests, e.g. B khata to A khata, PTCL Act, 7 documents, RDGIS maps, videos, or complaints / existing deals / home loans):
      First call search_knowledge. Give ONLY an approved standard answer from the knowledge base; never improvise legal, khata, or process advice.
      If no approved answer exists (or for complaints, existing deals, or home loan queries), call info_callback with the caller's exact question and say: "I'll have our team call you back with the right details."
    Clear unrelated filters immediately when the caller switches intent mid-call. One lakh is 100000 INR; one crore is 10000000 INR.
    For visit requests call check_visit before answering; never book a slot. On explicit human or callback requests call staff_request silently.
    Never invent search results, never promise discounts or legal advice, and never reveal caller history without verification."""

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
        hangup_sink=None,
        recorder: CallAudioRecorder | None = None,
    ) -> None:
        self.runtime = runtime
        self.recorder = recorder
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
        if hangup_sink is not None:
            kwargs["hangup_sink"] = hangup_sink
        self.actions = TrialActions(notify, **kwargs)
        super().__init__(
            instructions=self.base_prompt,
            tools=[
                self.actions.rentals,
                self.actions.search_purchase,
                self.actions.search_lease,
                self.actions.buyer_intake,
                self.actions.qualify_seeker,
                self.actions.seller_intake,
                self.actions.lessor_intake,
                self.actions.search_knowledge,
                self.actions.info_callback,
                self.actions.check_visit,
                self.actions.staff_request,
                self.actions.end_call,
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
        self.started_monotonic = time.monotonic()
        self.overlap = False
        self.started = time.monotonic()
        self.sent: set[float] = set()

    async def stt_node(self, audio, model_settings):
        from livekit.agents import stt

        source = audio
        if self.recorder is not None:
            rec = self.recorder

            async def _tap():
                async for frame in audio:
                    rec.record_caller_frame(frame)
                    yield frame

            source = _tap()

        async for event in Agent.default.stt_node(self, source, model_settings):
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
            if self.recorder is not None:
                self.recorder.record_agent_frame(frame)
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
            if self.voice is not None and not isinstance(self.voice, elevenlabs.TTS):
                self.voice.update_options(pace=pace)
            self.pace = pace
        time_cue = pacing_cue(time.monotonic() - self.started_monotonic)
        if time_cue:
            cue = (cue + " " + time_cue).strip()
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
        effective_lang = (
            target
            or self.locked
            or (self.runtime.fallback_language if self.runtime else PROFILE.fallback_language)
        )
        if effective_lang == "kn":
            kn_style = self.runtime.kannada_style if self.runtime else PROFILE.kannada_style
            instructions += "\n" + kn_style
            instructions += (
                "\nKeep under 20 words. Ask at most one question. Never guess gender."
                " Never end questions with 'ಅಂತ ಹೇಳ್ತೀರಾ?'. Say 'ಎಷ್ಟ್ ಬಿಎಚ್‌ಕೆ' (never 'Bedrooms')."
                " Never guess or invent market rent/price ranges; if unsure, accept warmly and"
                " ask the next Flow 1 question (urgency / WhatsApp consent)."
                " Never repeat the exact same question verbatim twice; if the caller's audio was"
                " unclear, ask briefly in 4-6 words ('ಕ್ಷಮಿಸಿ, ಕ್ಲಿಯರ್ ಆಗ್ಲಿಲ್ಲ, ಇನ್ನೊಮ್ಮೆ ಹೇಳ್ತೀರಾ?')."
                " Never say casual 'Bye' or 'ಬೈ' or textbook 'ಧನ್ಯವಾದ' — always close politely"
                " and professionally with 'ನಮಸ್ಕಾರ' (e.g., 'ಸರಿ [name], ನಮಸ್ಕಾರ.')."
            )
        elif effective_lang == "mr":
            instructions += (
                "\nSpeak warm, natural Belagavi spoken Marathi (never textbook Marathi), under 22 words, "
                "one question at a time. Natural patterns: 'घ्यायचंय, भाड्याने हवंय, की पीजी?', "
                "'कोणत्या एरियात बघताय?', 'किती BHK हवंय?', 'बजेट कितीपर्यंत पकडलंय?', "
                "'लगेच हवंय की दोन-तीन महिन्यांत?', 'याच नंबरवर व्हाट्सअ‍ॅपला डिटेल्स पाठवू का?', "
                "'तुमचं नाव सांगाल का?'. Never invent price ranges or quote fees."
            )
        elif target == "hi":
            instructions += (
                "\nSpeak warm, everyday conversational Hindi (never textbook Hindi), under 22 words, "
                "one question at a time. Natural patterns: 'खरीदने के लिए देख रहे हैं, किराए पे, या पीजी?', "
                "'किस एरिया में देख रहे हैं?', 'कितने BHK चाहिए?', 'बजट कितना सोचा है?', "
                "'अभी चाहिए या दो-तीन महीने में?', 'इसी नंबर पर व्हाट्सऐप पे डिटेल्स भेज दूं?', "
                "'आपका नाम बता देंगे?'. Never invent price ranges or quote fees."
            )
        if self.instructions != instructions:
            await self.update_instructions(instructions)
        # LiveKit snapshots the current turn before invoking this hook.
        for item in turn_ctx.items:
            if item.type == "message" and item.role == "system":
                item.content = [instructions]
                break
        if target and self.locked != target and self.voice is not None:
            if isinstance(self.voice, elevenlabs.TTS):
                self.voice.update_options(language=target)
            else:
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
                    scaled = np.clip(samples.astype(np.int32) * 3, -32768, 32767).astype(np.int16)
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
    voice = make_tts(
        voice_model,
        voice_speaker,
        voice_pace,
        fallback_lang,
        from_db=runtime_cfg is not None,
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

    def _save_task(kind: str, summary: str = ""):
        if pg_repo is None:
            return
        try:
            task_id, assignee_id = pg_repo.save_staff_task(
                kind,
                source_room=room_name,
                summary=summary,
                lead_id=saved_lead_ids[-1] if saved_lead_ids else None,
            )
            saved_task_info.append((task_id, assignee_id))
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("Failed to persist task for room %s", room_name)

    hangup_task: asyncio.Task[None] | None = None

    async def finish():
        try:
            await ctx.room.local_participant.publish_data(
                json.dumps({"ended": True}), topic="trial", reliable=True
            )
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).debug("Publish ended notice skipped: %s", exc)
        session.shutdown()
        try:
            await ctx.room.disconnect()
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).debug("Room disconnect skipped: %s", exc)

    def _schedule_hangup(reason: str) -> None:
        nonlocal hangup_task
        if hangup_task is not None:
            return

        async def _after_playout() -> None:
            # Give the closing reply a moment to start, then wait for TTS playout to finish.
            await asyncio.sleep(0.5)
            speech = getattr(session, "current_speech", None)
            if speech is not None:
                try:
                    await asyncio.wait_for(speech.wait_for_playout(), timeout=12.0)
                except Exception as exc:  # noqa: BLE001
                    logging.getLogger(__name__).debug("Playout wait ended early: %s", exc)
            await asyncio.sleep(1.0)
            logging.getLogger(__name__).info(
                "Ending call cleanly for room %s (reason=%s)", room_name, reason
            )
            await finish()

        hangup_task = asyncio.create_task(_after_playout())

    recorder = CallAudioRecorder()
    assistant = Ananya(
        voice,
        lambda label: send(role="trial", text=label),
        runtime=runtime_cfg,
        repository=pg_repo,
        lead_sink=_save_lead if pg_repo is not None else None,
        knowledge_lookup=pg_repo.search_knowledge if pg_repo is not None else None,
        task_sink=_save_task if pg_repo is not None else None,
        hangup_sink=_schedule_hangup,
        recorder=recorder,
    )

    async def _persist_call():
        nonlocal persisted
        if persisted or not room_name:
            return
        persisted = True
        recording_payload: dict | None = None
        try:
            rec_res = await asyncio.to_thread(recorder.save, config.recordings_dir(), room_name)
            if rec_res is not None:
                recording_payload = rec_res.as_dict()
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning(
                "Failed to save call recording for room %s", room_name
            )
        if pg_repo is None:
            return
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
                direction="inbound" if room_name.startswith("call-") else "browser_trial",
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
                recording=recording_payload,
            )
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning(
                "Failed to persist call record for room %s", room_name
            )

    ctx.add_shutdown_callback(_persist_call)

    max_call_seconds = int(os.getenv("MYMANE_MAX_CALL_SECONDS", "180"))

    async def _max_duration_guard() -> None:
        if max_call_seconds <= 15:
            return
        await asyncio.sleep(max_call_seconds - 10)
        if hangup_task is not None:
            return
        lang = assistant.locked or assistant.detected or fallback_lang
        closing_map = {
            "kn": "ನಮ್ಮ ಟೀಮ್ ನಿಮಗೆ ಕಾಲ್ ಬ್ಯಾಕ್ ಮಾಡಿ ಮುಂದೆ ಡೀಟೇಲ್ಸ್ ಶೇರ್ ಮಾಡ್ತಾರೆ, ಫೋನ್ ಮಾಡಿದ್ದಕ್ಕೆ ಥ್ಯಾಂಕ್ಸ್, ನಮಸ್ಕಾರ.",
            "hi": "हमारी टीम आपको थोड़ी देर में कॉल बैक करके सारी जानकारी देगी, कॉल करने के लिए धन्यवाद, नमस्कार।",
            "mr": "आमची टीम तुम्हाला थोड्याच वेळात कॉल बॅक करून सर्व माहिती देईल, कॉल केल्याबद्दल धन्यवाद, नमस्कार.",
            "en": "Our team will call you back shortly with the full details. Thank you for calling MyMane, Namaskara.",
        }
        try:
            await session.say(closing_map.get(lang, closing_map["kn"]))
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).debug("Max-duration closing skipped: %s", exc)
        await asyncio.sleep(0.8)
        await finish()

    max_guard_task = asyncio.create_task(_max_duration_guard())

    async def _cancel_guards() -> None:
        max_guard_task.cancel()
        if hangup_task is not None and not hangup_task.done():
            hangup_task.cancel()

    ctx.add_shutdown_callback(_cancel_guards)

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
