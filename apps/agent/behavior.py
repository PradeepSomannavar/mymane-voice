"""General conversation cues, turn timing, and idle handling. No fixed-phrase shortcuts."""

import asyncio
import re
from contextlib import aclosing

from livekit.agents.types import FlushSentinel

from apps.agent.profile import PROFILE

T = PROFILE.timing
V = PROFILE.voice
ACK = {
    "okay",
    "ok",
    "yes",
    "yeah",
    "right",
    "hmm",
    "uh huh",
    "ಹೌದು",
    "ಸರಿ",
    "ಹೂಂ",
    "ಹ್ಞೂ",
    "ಹ್ಮ್",
    "ಹಾ",
    "ಹಾಂ",
    "ಅದೇ",
    "ಅದೆ",
    "ಹ್ಮ್, ಸರಿ",
    "जी",
    "हाँ",
    "हां",
    "हो",
    "बरं",
    "ठीक है",
}
HOLD = re.compile(
    r"one minute|give me a (?:minute|moment)|hold on|let me check|ಒಂದು ನಿಮಿಷ|ಸ್ವಲ್ಪ ತಾಳಿ|एक मिनट|रुकिए|एक मिनिट|थांबा",
    re.IGNORECASE,
)
THINK = re.compile(
    r"let me think|thinking|ಯೋಚಿ|सोच|विचार|(?:^|\s)(?:um+|uh+|hmm+|ಅಂ|अं)$", re.IGNORECASE
)
CALM = re.compile(
    r"already told|confus|slow|frustrat|don't understand|ಮತ್ತೆ ಹೇಳಿ|ಗೊತ್ತಾಗ|ಅರ್ಥ ಆಗ|समझ|धीरे|समज|हळू|पहले ही|आधीच",
    re.IGNORECASE,
)
FAST = re.compile(r"hurry|quick|fast|ಬೇಗ|ತುರ್ತು|जल्दी|लवकर|घाई", re.IGNORECASE)
PRICE = re.compile(r"₹|\d|price|rent|budget|deposit|ಬೆಲೆ|ಬಾಡಿಗೆ|किराया|कीमत|भाड|किंमत", re.IGNORECASE)


def clean(text: str) -> str:
    return text.strip(" \n.,?!।…").casefold()


def listening_cue(text: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:ಹ್ಮ್|ಹ್ಮ|ಹೂಂ|ಹಾಂ|ಹಂ|ಹುಂ|hm+|ಹ್ಮ್‌|(?:ஹ்?)?(?:ம்)+|ஹம்)(?:[ ,]+(?:ಸರಿ|சரி|okay|ok))?",
            clean(text),
        )
    )


GREETING_ONLY = {
    "hello",
    "hi",
    "hey",
    "namaskara",
    "namaste",
    "ನಮಸ್ಕಾರ",
    "ನಮಸ್ತೆ",
    "ಹಲೋ",
    "ಹಲೊ",
    "नमस्कार",
    "नमस्ते",
}


def endpoint(text: str) -> float:
    text = clean(text)
    if text in GREETING_ONLY:
        return T.incomplete
    if listening_cue(text):
        return T.hesitation
    if text in ACK | {"no", "ಇಲ್ಲ", "नहीं", "नाही"}:
        return T.quick
    if re.search(r"(?:^|\s)(?:ಅಂದ್ರೆ|ಮತ್ತೆ|ಆದ್ರೆ|ಬಜೆಟ್|ಬಜೆಟ್ಟು|ಸುಮಾರು|ಹಾಗೂ|ಅಥವಾ)$", text):
        return T.incomplete
    if THINK.search(text):
        return T.hesitation
    if re.search(r"(?:^|\s)(?:in|and|around|about|for|is|ಮತ್ತು|ಅಂದರೆ|और|में|आणि|म्हणजे)$", text):
        return T.incomplete
    return T.details if len(text.split()) >= 9 else T.normal


def delivery(text: str) -> tuple[float, str, float]:
    if HOLD.search(text):
        return V.calm, "Acknowledge the pause briefly and wait.", T.hold
    if listening_cue(text) or THINK.search(clean(text)):
        return V.calm, "Give the caller time to think.", T.again
    if CALM.search(text):
        return V.calm, "Be patient, apologize briefly once if needed, and simplify.", 0
    if FAST.search(text):
        return V.brisk, "Answer directly in one short sentence.", 0
    if PRICE.search(text):
        return V.precise, "Speak prices and key details clearly at an unhurried pace.", 0
    return V.pace, "", 0


def pacing_cue(elapsed_seconds: float) -> str:
    """Keep inbound calls crisp and reliably under 3 minutes (target ~2 minutes)."""
    if elapsed_seconds >= 165.0:
        return (
            "Approaching 3-minute call limit. Do not ask new questions. "
            "Confirm our team will follow up by phone or WhatsApp and close warmly now."
        )
    if elapsed_seconds >= 130.0:
        return (
            "Call is over 2 minutes. Ask at most one final closing question "
            "(timeline, WhatsApp consent, or caller name) and prepare to close warmly."
        )
    return ""


async def quiet_tool_turn(stream, max_buffer: int = 24):
    """After an interruption, suppress speculative narration if a tool call arrives promptly."""
    pending = []
    async with aclosing(stream):
        async for part in stream:
            pending.append(part)
            delta = getattr(part, "delta", None)
            if delta and delta.tool_calls:
                for chunk in pending:
                    d = getattr(chunk, "delta", None)
                    if d and d.content:
                        chunk = chunk.model_copy(
                            update={"delta": d.model_copy(update={"content": None})}
                        )
                    if not isinstance(chunk, str):
                        yield chunk
                async for rest in stream:
                    yield rest
                return
            if len(pending) >= max_buffer:
                for chunk in pending:
                    yield chunk
                async for rest in stream:
                    yield rest
                return
        for chunk in pending:
            yield chunk


async def with_progress(stream, lang: str, started: float, sent: set[float]):
    """Keep one outstanding read. Only speak while waiting for the first useful delta."""
    loop = asyncio.get_running_loop()
    prompts = ((T.processing, PROFILE.processing), (T.progress, PROFILE.progress))
    async with aclosing(stream):
        while True:
            task = asyncio.create_task(anext(stream))
            try:
                for delay, words in prompts:
                    if delay in sent:
                        continue
                    done, _ = await asyncio.wait(
                        {task}, timeout=max(0, started + delay - loop.time())
                    )
                    if done:
                        break
                    sent.add(delay)
                    yield words.get(lang) + " "
                    yield FlushSentinel()
                try:
                    part = await task
                except StopAsyncIteration:
                    return
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            yield part
            delta = getattr(part, "delta", None)
            if isinstance(part, str) or (delta and (delta.content or delta.tool_calls)):
                async for remaining in stream:
                    yield remaining
                return


class Silence:
    """One interruptible idle schedule per call, independent of the model's chat history."""

    def __init__(self, session, agent, finish):
        self.session = session
        self.agent = agent
        self.finish = finish
        self.task = None
        self.prompting = False
        self.closed = False

    def cancel(self):
        if self.task:
            self.task.cancel()
            self.task = None

    def idle(self):
        return self.session.agent_state == "listening" and self.session.user_state != "speaking"

    def changed(self, event):
        if self.closed:
            return
        if self.session.user_state == "speaking" or self.session.agent_state == "thinking":
            self.cancel()
            self.prompting = False
        elif not self.prompting:
            if not self.idle():
                self.cancel()
            elif self.task is None:
                self.task = asyncio.create_task(self.run())

    def close(self, event):
        self.closed = True
        self.cancel()

    async def run(self):
        if getattr(self.agent, "closing", False):
            # Leave room for another turn, without restarting intake after a closing.
            await asyncio.sleep(T.goodbye)
            if self.idle():
                await self.finish()
            return
        previous = 0.0
        first = self.agent.wait or T.check
        for delay, prompt in (
            (first, PROFILE.check),
            (T.again, PROFILE.again),
            (T.goodbye, PROFILE.goodbye),
        ):
            await asyncio.sleep(delay - previous)
            if not self.idle():
                return
            self.prompting = True
            try:
                handle = self.session.say(
                    prompt.get(self.agent.locked or PROFILE.fallback_language),
                    add_to_chat_ctx=False,
                )
                await asyncio.shield(handle)
                if handle.interrupted:
                    return
            finally:
                self.prompting = False
            previous = T.check if prompt is PROFILE.check else delay
        if self.idle():
            await self.finish()


def repair_cue(text: str) -> bool:
    return bool(
        re.search(
            "ಹೇಳಿದ್ನ|ಹೇಳಿದ್ದ|ಹೇಳಿದೆನ|ಮೊದಲೇ ಹೇಳ|ಆಗಲೇ ಹೇಳ|ನಾನಾಗಲೇ ಹೇಳ|already told",
            clean(text),
        )
    )


def kannada_goodbye(text: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:ಸರಿ|ಆಯ್ತು|ok|okay|சரி)?[ ,]*(?:தேங்க்ஸ்|தாங்க்ஸ்|ಥ್ಯಾಂಕ್ಸ್|ಧನ್ಯವಾದಗಳು|thanks|thank you|ಬೈ)",
            clean(text),
        )
    )


def turn_hints(text: str, seller_price: int | None) -> str:
    """General per-turn grounding hints for the LLM (no hardcoded replies)."""
    words = clean(text)
    hints = [
        "Greeting already played. Skip introductions, area praise, and generic offers of help."
    ]
    if listening_cue(words) or words in ACK:
        hints.append(
            "A short acknowledgement is not a missing fact. If you asked an open question, "
            "rephrase it briefly once. Respect a real yes/no answer."
        )
    if repair_cue(words):
        hints.append(
            "Briefly apologize once, then resolve the correction immediately. "
            "Never ask again for a detail already given."
        )
    if seller_price:
        hints.append(
            f"Recorded asking price INR {seller_price}. A property type correction alone is NOT "
            "a price change. Do not repeat or update the price unless asked or corrected."
        )
    return " ".join(hints)
