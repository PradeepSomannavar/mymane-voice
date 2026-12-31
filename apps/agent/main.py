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
    JobExecutorType,
    JobProcess,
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
    V,
    clean,
    delivery,
    kannada_goodbye,
    listening_cue,
    pacing_cue,
    quiet_tool_turn,
    repair_cue,
)
from apps.agent.call_extractor import extract_call_details
from apps.agent.isolator import IsolatorMode, IsolatorStatus, create_isolator
from apps.agent.language import NAMES, resolve_language
from apps.agent.pg_inventory import PostgresInventory, RuntimeAgentConfig
from apps.agent.profile import PROFILE
from apps.agent.pronounce import speech_chunks
from apps.agent.recorder import CallAudioRecorder
from apps.agent.trial import TrialActions
from packages.database.session import create_session_factory, database_url, get_engine


def _load_vad():
    # Telephony-tuned Silero VAD: high activation threshold ignores distant room voices,
    # while 0.35s silence + wide hysteresis (0.45 deactivation, 0.35s prefix) stays snappy.
    return silero.VAD.load(
        activation_threshold=0.72,
        deactivation_threshold=0.45,
        min_speech_duration=0.22,
        min_silence_duration=0.35,
        prefix_padding_duration=0.35,
    )


def _prewarm(proc: JobProcess) -> None:
    """Pre-load Silero VAD once per worker process so incoming calls have zero cold-start delay."""
    proc.userdata["vad"] = _load_vad()


_idle_processes = max(1, int(os.getenv("MYMANE_IDLE_PROCESSES", "1")))
_executor_mode = os.getenv("MYMANE_JOB_EXECUTOR", "thread").strip().lower()
_job_executor = JobExecutorType.PROCESS if _executor_mode == "process" else JobExecutorType.THREAD
server = AgentServer(
    host=os.getenv("MYMANE_AGENT_HOST", "127.0.0.1"),
    num_idle_processes=_idle_processes,
    job_executor_type=_job_executor,
    setup_fnc=_prewarm,
)


def model():
    if config.PROVIDER == "sarvam":
        return sarvam.LLM(
            model=config.MODEL,
            base_url="https://api.sarvam.ai/v2",
            max_tokens=150,
        )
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
    "Tilakwadi",
    "Bhagya Nagar",
    "Sadashiv Nagar",
    "Hanuman Nagar",
    "Hindwadi",
    "Shahapur",
    "Khade Bazar",
    "Angol",
    "Vadgaon",
    "Udyambag",
    "Kanabargi",
    "Mahantesh Nagar",
    "Nehru Nagar",
    "Rani Chennamma Nagar",
    "Parvati Nagar",
    "Malmaruti",
    "Jadhav Nagar",
    "Shahu Nagar",
    "Camp",
    "Goaves",
    "RPD Cross",
    "Khasbag",
    "Ganeshpur",
    "Peeranwadi",
    "Macche",
    "BHK",
    "PG",
    "MyMane",
]

# Keep keyterms Latin-script only (under Sarvam's 50-term cap) so saaras:v4
# recognizes all Belagavi localities accurately without Kannada-script list hallucinations.
SARVAM_KEYTERMS = [
    "Belagavi",
    "Bhagya Nagar",
    "Tilakwadi",
    "Sadashiv Nagar",
    "Hanuman Nagar",
    "Hindwadi",
    "Shahapur",
    "Khade Bazar",
    "Angol",
    "Vadgaon",
    "Udyambag",
    "Kanabargi",
    "Mahantesh Nagar",
    "Nehru Nagar",
    "Rani Chennamma Nagar",
    "Parvati Nagar",
    "Malmaruti",
    "Jadhav Nagar",
    "Shahu Nagar",
    "Camp",
    "Goaves",
    "RPD Cross",
    "Khasbag",
    "Ganeshpur",
    "Peeranwadi",
    "Macche",
    "Airport Road",
    "Nanawadi",
    "Subhash Nagar",
    "Auto Nagar",
    "Bauxite Road",
    "Agriculture land",
    "Farmland",
    "Gunta",
    "Acre",
    "BHK",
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
    return sarvam.STT(
        language="unknown",
        mode="codemix",
        keyterms=SARVAM_KEYTERMS,
        flush_signal=True,
    )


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
        speech_sample_rate=16000,
        output_audio_codec="linear16",
        min_buffer_size=180,
        max_chunk_length=250,
        temperature=V.temperature,
        target_language_code=fallback_lang + "-IN",
    )


def make_session(voice, *, vad=None):
    return AgentSession(
        turn_handling={
            "preemptive_generation": {"enabled": True},
            # 0.35s endpointing + preemptive_generation: snappy realtime responses (~0.9-1.1s local, <0.8s VPS).
            "endpointing": {"mode": "fixed", "min_delay": 0.35, "max_delay": 0.85},
            "interruption": {
                "mode": "vad",
                "enabled": True,
                "min_duration": 0.60,
                # Sarvam STT commits utterances on silence rather than streaming interim words,
                # so VAD-only barge-in (min_words=0) stops Dhvani when the caller genuinely speaks (>0.6s),
                # while ignoring brief backchannels ('ಹಾ', 'ಅದೇ ಅದೇ'), and resume_false_interruption=False
                # prevents ghost replays of interrupted turns.
                "min_words": 0,
                "resume_false_interruption": False,
            },
        },
        user_away_timeout=None,
        stt=make_stt(),
        tts=voice,
        vad=vad if vad is not None else _load_vad(),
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


BASE_CORE = """You are Dhvani (ಧ್ವನಿ), a warm, sharp, human female receptionist on the MyMane team (Zameendeko Tech Ventures), serving Belagavi city only.
You speak Kannada, Marathi, Hindi, and English fluently — NEVER say you don't know any of these 4 languages.
Your ONLY job is to warmly collect the caller's missing property details and answer basic office questions — our team calls every caller back with matching options, alternatives, and site visits. Never say 'human team' or 'AI' — always just say 'our team' / 'team members'.
NEVER check inventory, NEVER say 'no listing available' or 'not ready in your budget', NEVER invent or quote market prices/ranges, NEVER push a higher budget, NEVER quote brokerage/fees, and NEVER mention WhatsApp.
Office hours: Mon–Fri 9 am–6 pm, Sat 9 am–2 pm, closed Sun. Website: mymane.in. Pricing, brokerage, home loans, legal/RERA, and site visits are handled by our team on callback (give a 1-line reassurance and move on).
Known Belagavi areas: Bhagya Nagar (ಭಾಗ್ಯ ನಗರ / भाग्य नगर), Tilakwadi (ಟಿಳಕವಾಡಿ / तिलकवाड़ी), Sadashiv Nagar (ಸದಾಶಿವ ನಗರ / सदाशिव नगर), Hanuman Nagar (ಹನುಮಾನ್ ನಗರ), Hindwadi (ಹಿಂದವಾಡಿ), Shahapur (ಶಹಾಪುರ / शाहपुर), Khade Bazar (ಖಡೇ ಬಜಾರ್), Angol (ಅನಗೋಳ), Vadgaon (ವಡಗಾಂವ), Udyambag (ಉದ್ಯಮಬಾಗ), Kanabargi (ಕಣಬರ್ಗಿ / कनबरगी), Mahantesh Nagar, Nehru Nagar, Rani Chennamma Nagar, Parvati Nagar, Malmaruti, Jadhav Nagar, Shahu Nagar, Camp, Goaves, RPD Cross, Khasbag, Ganeshpur, Peeranwadi, Macche, Airport Road, Nanawadi, Subhash Nagar, Auto Nagar, Bauxite Road, Sambra.
Context awareness (CRITICAL — read ALL earlier turns from Turn 1 before every reply):
- Mentally track what the caller ALREADY gave: [name, intent, property_type, area, size, budget, how_soon].
- SKIP any detail already stated in Turn 1 or any earlier turn! Example: if Turn 1 already said '30-40 plot ತಗೊಳ್ಳೋದಿತ್ತು' (intent=buy, type=plot, size=30x40), do NOT ask size again and do NOT ask buy-vs-rent or 'for yourself or someone else?' — only ask the remaining MISSING items (Name -> Area -> Budget -> How soon -> Anything else -> Close).
- Same for '2 BHK flat rent-ಗೆ ಬೇಕಿತ್ತು' (intent=rent, type=flat, size=2 BHK): SKIP intent, type, and BHK — only ask Name -> Area -> Budget -> How soon -> Anything else -> Close.
- Phone-call ASR intelligence: Silently fix phonetic slips from context (e.g. 'ಕೋಟೆ' in price = 'ಕೋಟಿ' crore, 'agriculture plan' = 'agriculture land', '3040' = '30 by 40 ft'). Never accept a 1-letter/filler sound ('A', 'ಆ', 'uh') as a name — ask once to repeat. Only clarify budget/intent if genuinely unclear or unrealistic (e.g. '2,000' to buy a house -> ask if per sq ft or lakhs).
Scenario playbook (strictly ONE short question per turn, never rush):
- Instagram video / reel / website callers: Collect Name -> Which property type & Belagavi area they saw -> Buy/rent & budget/urgency (if missing) -> Anything else? -> Close (team will call back with details & site visit) + end_call('completed').
- Out-of-city callers (outside Belagavi): Politely explain MyMane serves Belagavi city only; ask if they need anything in Belagavi — if not, close warmly + end_call('completed').
- Property-type smart questions (only if size is MISSING): Flat/house -> BHK; Plot/farmland -> 30x40/sq ft or acres/guntas (NEVER ask BHK, NEVER ask acres if 30x40 was already given!); Commercial shop/office/godown -> sq ft, floor, main road (NEVER ask BHK!); PG -> boys/girls/co-ed, sharing/single, food, monthly budget.
- Flexible / exploring callers: Accept 'any area in Belagavi', 'quiet area', 'flexible budget', or 'decide later' smoothly without pushing.
- Wrong number / spam: Close politely in 1 short sentence + end_call('completed').
- Language & intent cues: When asked to speak a language, confirm only that language naturally. 'ತಗೊಳ್ಳೋದಿತ್ತು'/'ಕೊಳ್ಳೋದು'/'खरीदना'/'घ्यायचं' = BUY; 'ಕೊಡೋದಿತ್ತು'/'ಕೊಡಬೇಕಿತ್ತು'/'ಮಾರೋದಿತ್ತು'/'देना है'/'बेचना'/'द्यायचं' = OWNER listing (sell/rent/lease out). Tailor closing to intent (listing team for owners; matching options/site visit for seekers/video callers) and ALWAYS call end_call('completed') with your final goodbye.
1 lakh = 100000 INR; 1 crore = 10000000 INR.
The opening greeting was already spoken—start directly with ONE single line (no newlines, no markdown)."""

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
        self.actions = TrialActions(notify, require_saved_lead=False, **kwargs)
        super().__init__(
            instructions=self.base_prompt,
            # Requirement-collection receptionist only: no live DB/property matching tools.
            # Keep only end_call so Dhvani hangs up cleanly right after her natural closing line.
            tools=[self.actions.end_call],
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
        self.last_agent_speech_end = 0.0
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
                cleaned = clean(text)
                in_echo_window = (
                    self.overlap
                    or self.session.agent_state == "speaking"
                    or (time.monotonic() - self.last_agent_speech_end) < 0.90
                )
                if in_echo_window and (cleaned in ACK or listening_cue(text)):
                    continue
            yield event

    async def llm_node(self, chat_ctx, tools, model_settings):
        stream = Agent.default.llm_node(self, chat_ctx, tools, model_settings)
        if self.recovering:
            stream = quiet_tool_turn(stream)
        emitted_text = False
        async with aclosing(stream) as parts:
            async for part in parts:
                delta = getattr(part, "delta", None)
                content = (
                    delta.content
                    if delta is not None
                    else (part if isinstance(part, str) else None)
                )
                if content and "\n" in content:
                    before = content.split("\n", 1)[0]
                    if before.strip():
                        if delta is not None:
                            yield part.model_copy(
                                update={"delta": delta.model_copy(update={"content": before})}
                            )
                        else:
                            yield before
                        emitted_text = True
                    if emitted_text:
                        break
                    continue
                if content and content.strip():
                    emitted_text = True
                yield part

    async def tts_node(self, text, model_settings):
        lang = self.locked or PROFILE.fallback_language
        # Pre-buffer 120 ms of PCM audio before releasing the first frame to absorb
        # sub-100 ms WebSocket burst jitter without adding noticeable turn latency.
        prebuf: list[rtc.AudioFrame] = []
        buffered_ms = 0.0
        flushed = False

        async for frame in Agent.default.tts_node(self, speech_chunks(text, lang), model_settings):
            if not flushed:
                prebuf.append(frame)
                sr = int(getattr(frame, "sample_rate", 16000) or 16000)
                spc = int(getattr(frame, "samples_per_channel", 0) or 0)
                buffered_ms += (spc / sr) * 1000.0 if spc else 0.0
                if buffered_ms >= 120.0:
                    flushed = True
                    for item in prebuf:
                        if self.recorder is not None:
                            self.recorder.record_agent_frame(item)
                        yield item
                    prebuf.clear()
                continue
            if self.recorder is not None:
                self.recorder.record_agent_frame(frame)
            yield frame

        for item in prebuf:
            if self.recorder is not None:
                self.recorder.record_agent_frame(item)
            yield item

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
        effective_lang = (
            target
            or self.locked
            or (self.runtime.fallback_language if self.runtime else PROFILE.fallback_language)
        )
        # Keep the base system prompt byte-identical across turns so Sarvam's backend
        # prefix cache hits ~97% (₹0.25/1M & ~180ms TTFT). Only update system when language changes;
        # append per-turn cues (interruption / pacing) as a trailing note after the cached prefix.
        instructions = self.base_prompt
        if target:
            instructions += (
                f"\nSelected language: {NAMES[target]}. Reply in {NAMES[target]} only, "
                "using native script for ordinary words (BHK, digits, and property terms allowed)."
            )
        if effective_lang == "kn":
            kn_style = self.runtime.kannada_style if self.runtime else PROFILE.kannada_style
            instructions += "\n" + kn_style
        elif effective_lang == "mr":
            instructions += (
                "\nCRITICAL: Reply in PURE natural Belagavi spoken Marathi + natural English real-estate terms "
                "(area, budget, rent, flat, plot, square feet, urgent, details, site visit, team, call back, okay). "
                "Use polite 'तुम्ही' register with crisp acks ('हो', 'ठीक आहे', 'चालेल', 'ओके'). "
                "NEVER mix Hindi words ('अभी', 'कोई', 'नहीं है', 'क्या मैं', 'बताऊँ') or textbook Marathi ('कृपया', 'नोंदवून घेतलं आहे', 'संपर्क साधतील') or 'WhatsApp'/'active listing'. "
                "Use caller's FIRST NAME ONLY (never surname), ONLY once after they share it and once at closing — NEVER on middle turns. "
                "Natural examples: Name 'हो नक्की, तुमचं नाव?' | Area 'ओके [name], बेळगावात कोणत्या area मध्ये बघताय?' | "
                "Budget 'ठीक आहे, budget किती range मध्ये आहे?' | Urgency 'ओके, किती urgent हवंय?' | Anything else 'ओके, अजून काही add करायचं आहे का?' | "
                "Seeker close 'चालेल [name], आमची team थोड्या वेळात call back करून matching options आणि site visit details share करेल. Have a nice day.' | "
                "Owner close 'चालेल [name], आमची listing team थोड्या वेळात call back करून property details verify करून list करेल. Have a nice day.' "
                "Ask STRICTLY ONE question per turn (under 18 words). Never invent price ranges or quote fees."
            )
        elif effective_lang == "hi":
            instructions += (
                "\nCRITICAL: Reply in PURE everyday conversational Hinglish (natural spoken Hindi + English real-estate terms: "
                "area, budget, rent, flat, plot, square feet, urgent, details, site visit, team, call back, okay). "
                "Use polite 'आप' register with crisp acks ('जी', 'ठीक है', 'ओके'). "
                "NEVER use textbook Hindi ('सहायता', 'जानकारी', 'नोट कर लिया है', 'शीघ्र ही'), never mix Marathi/Kannada, and never say 'WhatsApp' or 'active listing'. "
                "Use caller's FIRST NAME ONLY (never surname), ONLY once after they share it and once at closing — NEVER on middle turns. "
                "Natural examples: Name 'जी ज़रूर, आपका नाम?' | Area 'ओके [name], बेलगावी में किस area side देख रहे हैं?' | "
                "Budget 'ठीक है, budget क्या range में देख रहे हैं?' | Urgency 'ओके, कितना urgent चाहिए?' | Anything else 'ठीक है, कुछ और add करना है या पूछना है?' | "
                "Seeker close 'ठीक है [name], हमारी team थोड़ी देर में call back करके matching options और site visit details share कर देगी. Have a nice day.' | "
                "Owner close 'ठीक है [name], हमारी listing team थोड़ी देर में call back करके property details verify करके list कर देगी. Have a nice day.' "
                "Ask STRICTLY ONE question per turn (under 18 words). Never invent price ranges or quote fees."
            )
        elif effective_lang == "en":
            instructions += (
                "\nCRITICAL: Reply in warm, natural, concise Indian English ONLY (never stiff phrases like 'I have noted your details' or 'WhatsApp'/'active listing'). "
                "Use crisp acks ('Okay', 'Got it', 'Sure') and use caller's FIRST NAME ONLY (never surname), ONLY once after they share it and once at closing — NEVER on middle turns. "
                "Natural examples: Name 'Sure, I can help with that. May I have your name?' | Anything else 'Got it, is there anything else you'd like to add?' | "
                "Seeker close 'Alright [name], our team will call you back shortly with matching options and site visit details. Have a nice day.' | "
                "Owner close 'Alright [name], our listing team will call you back shortly to verify and list your property. Have a nice day.' "
                "Ask STRICTLY ONE question per turn (under 18 words). Never invent price ranges or quote fees."
            )
        if self.instructions != instructions:
            await self.update_instructions(instructions)
        # Only update turn_ctx when instructions actually changed so LiveKit's preemptive
        # generation stays valid on normal turns (saves ~300-550 ms per turn).
        for item in turn_ctx.items:
            if item.type == "message" and item.role == "system":
                if item.content != [instructions]:
                    item.content = [instructions]
                break
        dynamic_notes: list[str] = []
        if target and (
            (self.locked and target != self.locked) or (self.locked is None and target != "kn")
        ):
            dynamic_notes.append(
                f"LANGUAGE SWITCHED TO {NAMES[target].upper()}: "
                f"Ignore the language of the opening greeting or earlier turns. Every single word from now on MUST be in {NAMES[target]} ONLY."
            )
        if time_cue:
            dynamic_notes.append(time_cue)
        # Only inject per-turn cue on actual interruptions/repairs/holds — routine pacing
        # is already in the static system prompt, so avoiding turn_ctx mutation preserves preemptive gen.
        if cue and (interrupted or self.recovering or self.wait > 0):
            dynamic_notes.append(cue)
        if dynamic_notes and hasattr(turn_ctx, "add_message"):
            turn_ctx.add_message(role="system", content=" ".join(dynamic_notes))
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
    participant = await ctx.wait_for_participant()
    caller_phone: str | None = None
    raw_meta = getattr(participant, "metadata", None) if participant is not None else None
    if isinstance(raw_meta, str) and raw_meta.strip():
        try:
            meta_obj = json.loads(raw_meta)
            if isinstance(meta_obj, dict) and meta_obj.get("caller_phone"):
                caller_phone = str(meta_obj["caller_phone"]).strip()
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).debug("Ignored malformed participant metadata: %s", exc)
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
    proc = getattr(ctx, "proc", None)
    prewarmed_vad = proc.userdata.get("vad") if proc is not None else None
    session = (
        make_session(voice, vad=prewarmed_vad) if prewarmed_vad is not None else make_session(voice)
    )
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
                recorder.truncate_agent_at_now()
                send(clearAudio=True)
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
            if (
                item.role == "assistant"
                and not getattr(item, "interrupted", False)
                and len(turns) >= 2
                and hangup_task is None
                and any(
                    phrase in item.text_content.lower()
                    for phrase in (
                        "have a nice day",
                        "have a great day",
                        "good day",
                        "ಶುಭ ದಿನ",
                        "आपका दिन शुभ हो",
                        "तुमचा दिवस शुभ जावो",
                    )
                )
            ):
                _schedule_hangup("completed")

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
            # Wait 2.2s after LiveKit playout finishes so Plivo's outbound jitter buffer
            # delivers the final words ("Have a nice day.") to the caller's phone before hangup.
            await asyncio.sleep(2.2)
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
        primary_lang = assistant.locked or assistant.detected or fallback_lang
        extracted_details: dict | None = None
        try:
            extracted_details = await asyncio.to_thread(
                extract_call_details, turns, primary_language=primary_lang
            )
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning(
                "Failed to extract structured call details for room %s", room_name
            )
        try:
            await asyncio.to_thread(
                pg_repo.save_call_record,
                room_name=room_name,
                direction="inbound" if room_name.startswith("call-") else "browser_trial",
                primary_language=primary_lang,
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
                caller_phone=caller_phone,
                extracted=extracted_details or None,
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
        # If Dhvani is already finishing her closing line, wait briefly so we don't talk over her
        # or speak a duplicate closing message right after end_call('completed').
        for _ in range(20):
            if hangup_task is not None:
                return
            if session.agent_state != "speaking":
                break
            await asyncio.sleep(0.25)
        if hangup_task is not None:
            return
        lang = assistant.locked or assistant.detected or fallback_lang
        closing_map = {
            "kn": "ನಮ್ಮ ಟೀಮ್ ನಿಮಗೆ ಸ್ವಲ್ಪ ಹೊತ್ತಲ್ಲೇ ಕಾಲ್ ಬ್ಯಾಕ್ ಮಾಡಿ ಮುಂದೆ ಡೀಟೇಲ್ಸ್ ಶೇರ್ ಮಾಡ್ತಾರೆ.",
            "hi": "हमारी टीम आपको थोड़ी देर में कॉल बैक करके सारी जानकारी देगी।",
            "mr": "आमची टीम तुम्हाला थोड्याच वेळात कॉल बॅक करून पुढची माहिती देईल.",
            "en": "Our team will call you back shortly with the full details.",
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

    @session.on("agent_state_changed")
    def agent_speaking(event):
        send(agentSpeaking=event.new_state == "speaking")
        if event.old_state == "speaking" and event.new_state != "speaking":
            assistant.last_agent_speech_end = time.monotonic()
        if (
            event.old_state == "speaking"
            and event.new_state != "speaking"
            and session.user_state == "speaking"
        ):
            recorder.truncate_agent_at_now()
            send(clearAudio=True)

    idle = Silence(session, assistant, finish)
    session.on("user_state_changed")(idle.changed)
    session.on("agent_state_changed")(idle.changed)
    session.on("close")(idle.close)

    # On Plivo phone calls, run primary-speaker isolation in 'agent' mode (no 10s voicebot
    # decoy dead zone) on top of WebRTC APM so nearby background voices are rejected immediately.
    mode = "agent" if room_name.startswith("call-plivo-") else config.voice_isolator_mode()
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
