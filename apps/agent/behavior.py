"""Local conversation cues and per-call timing. No raw utterances are persisted."""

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
    "hmm",
    "uh huh",
    "ಹೌದು",
    "ಸರಿ",
    "ಹೂಂ",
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


def clean(text):
    return text.strip(" \n.,?!।…").casefold()


def endpoint(text):
    text = clean(text)
    if text in ACK | {"no", "ಇಲ್ಲ", "नहीं", "नाही"}:
        return T.quick
    if THINK.search(text):
        return T.hesitation
    if re.search(r"(?:^|\s)(?:in|and|around|about|for|is|ಮತ್ತು|ಅಂದರೆ|और|में|आणि|म्हणजे)$", text):
        return T.incomplete
    return T.details if len(text.split()) >= 9 else T.normal


def delivery(text):
    if HOLD.search(text):
        return V.calm, "Acknowledge the pause briefly and wait.", T.hold
    if THINK.search(clean(text)):
        return V.calm, "Give the caller time to think.", T.again
    if CALM.search(text):
        return V.calm, "Be patient, acknowledge any mistake and simplify.", 0
    if FAST.search(text):
        return V.brisk, "Answer directly in one short sentence.", 0
    if PRICE.search(text):
        return V.precise, "Enunciate prices and important details clearly.", 0
    return V.pace, "", 0


async def with_progress(stream, lang, started, sent):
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
        previous = 0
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


def kannada_turn(text: str, seller_price: int | None) -> str:
    """Ground this turn without changing language selection or calling tools."""
    words = clean(text)
    hints = ["Greeting already played. Skip introductions, area praise and generic offers of help."]
    if seller_price:
        hints.append(
            f"Recorded asking price INR {seller_price}. A property correction alone is NOT "
            "a price change. Do not repeat or update the price unless asked or corrected. "
            "Never offer to publish."
        )
    if re.search(r"ಲೀಸ್|ಲೀಸ್ಗೆ|lease", words):
        hints.append(
            "If direction unclear ask only: ಲೀಸ್‌ಗೆ ಕೊಡ್ತಿದ್ದೀರಾ ಅಥವಾ ತಗೋಬೇಕಾ? Don't guess property type."
        )
    if "ಪಾರ್ಕಿಂಗ್" in words or "parking" in words:
        hints.append(
            "Address parking first: ಪಾರ್ಕಿಂಗ್ ಬಗ್ಗೆ ಮಾಹಿತಿ ಇಲ್ಲ. Then give updated search outcome."
        )
    if "ಕಾಲ್ ಮಾಡ" in words or "call back" in words:
        hints.append(
            "If requesting a callback use staff_request(callback), explain no callback and stop."
        )
    return " ".join(hints)


def kannada_goodbye(text: str) -> bool:
    return bool(
        re.fullmatch(r"(?:ಸರಿ|ಆಯ್ತು|ok)?[ ,]*(?:ಥ್ಯಾಂಕ್ಸ್|ಧನ್ಯವಾದಗಳು|thanks|thank you|ಬೈ)", clean(text))
    )
