"""Run with python -m apps.agent.main start after configuring the test project."""

import asyncio
import json
import os

from livekit.agents import Agent, AgentServer, AgentSession, JobContext, cli, function_tool
from livekit.plugins import openai, sarvam, silero

from apps import config
from apps.agent.language import NAMES, requested

server = AgentServer(host="127.0.0.1", num_idle_processes=1)


def search(locality: str, bedrooms: int, budget: int) -> str:
    if locality.strip().lower() == "tilakwadi" and bedrooms == 2 and budget >= 17500:
        return "R1, Tilakwadi, 2 BHK, monthly rent INR 17500. No visit slots."
    return "No active match. Ask which preference can change."


@function_tool
async def rentals(locality: str, bedrooms: int, monthly_inr: int) -> str:
    """Look up active rentals using the locality, bedroom count and maximum rent in rupees."""
    return search(locality, bedrooms, monthly_inr)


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
        turn_handling={"preemptive_generation": {"enabled": False}},
        stt=sarvam.STT(language="unknown"),
        tts=voice,
        vad=silero.VAD.load(),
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


BASE = """You are Ananya, MyMane's AI receptionist in a private simulation.
    If no language is selected, ask which language the caller prefers in English.
    Use short spoken sentences and ask one question at a time. No markdown.
    Ask renters for locality, bedrooms and monthly budget, then call rentals before giving any facts.
    Use only returned listings. No visits are available. For sellers collect asking price.
    Never promise discounts, legal advice, availability outside the tool, callbacks, bookings or transfers.
    Explain human assistance is simulated. Do not request personal information."""


class Ananya(Agent):
    def __init__(self, voice):
        super().__init__(instructions=BASE, tools=[rentals])
        self.voice = voice
        self.detected = None
        self.locked = None

    async def on_user_turn_completed(self, turn_ctx, new_message):
        target = requested(new_message.text_content or "") or self.locked or self.detected
        if not target or target == self.locked:
            return
        instructions = BASE + (
            f"\nSelected language: {NAMES[target]}. Reply exclusively in {NAMES[target]} "
            "using its native script, including after tool calls. Never mix languages. "
            "Keep proper names accurate. Only the selected language controls replies, "
            "regardless of the language of previous messages or the latest enquiry."
        )
        await self.update_instructions(instructions)
        # LiveKit snapshots the current turn before invoking this hook.
        for item in turn_ctx.items:
            if item.type == "message" and item.role == "system":
                item.content = [instructions]
                break
        self.voice.update_options(target_language_code=target + "-IN")
        self.locked = target


@server.rtc_session(agent_name=config.AGENT)
async def entry(ctx: JobContext):
    await ctx.connect()
    await ctx.wait_for_participant()
    voice = sarvam.TTS(speaker="priya")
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
            if lang in NAMES and assistant.detected is None:
                assistant.detected = lang

    @session.on("conversation_item_added")
    def message(ev):
        item = ev.item
        if item.type == "message" and item.role in ("user", "assistant") and item.text_content:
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

    assistant = Ananya(voice)
    await session.start(agent=assistant, room=ctx.room, record=False)
    send(ready=True)
    await session.say("Namaskara! Welcome to MyMane.")


if __name__ == "__main__":
    if config.missing():
        raise SystemExit("Configure " + ", ".join(config.missing()))
    cli.run_app(server)
