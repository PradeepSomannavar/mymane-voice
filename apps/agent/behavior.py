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
    "ಹ್ಮ್",
    "ಹಾಂ",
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


def clean(text):
    return text.strip(" \n.,?!।…").casefold()


def listening_cue(text: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:ಹ್ಮ್|ಹ್ಮ|ಹೂಂ|ಹಾಂ|ಹಂ|ಹುಂ|hm+|ಹ್ಮ್‌|(?:ஹ்?)?(?:ம்)+|ஹம்)(?:[ ,]+(?:ಸರಿ|சரி|okay|ok))?",
            clean(text),
        )
    )


def endpoint(text):
    text = clean(text)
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


def delivery(text):
    if HOLD.search(text):
        return V.calm, "Acknowledge the pause briefly and wait.", T.hold
    if listening_cue(text) or THINK.search(clean(text)):
        return V.calm, "Give the caller time to think.", T.again
    if CALM.search(text):
        return V.calm, "Be patient, acknowledge any mistake and simplify.", 0
    if FAST.search(text):
        return V.brisk, "Answer directly in one short sentence.", 0
    if PRICE.search(text):
        return V.precise, "Enunciate prices and important details clearly.", 0
    return V.pace, "", 0


async def quiet_tool_turn(stream):
    """After a correction, suppress speculative narration if a tool will answer."""
    pending = []
    async with aclosing(stream):
        async for part in stream:
            pending.append(part)
            delta = getattr(part, "delta", None)
            if delta and delta.tool_calls:
                # Preserve tool calls and usage even when text shares a chunk.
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
            if len(pending) >= 128:
                for chunk in pending:
                    yield chunk
                async for rest in stream:
                    yield rest
                return
        for chunk in pending:
            yield chunk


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
        if getattr(self.agent, "closing", False):
            # Leave room for another turn, without restarting intake after a closing.
            await asyncio.sleep(T.goodbye)
            if self.idle():
                await self.finish()
            return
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


def missing_details(words: str) -> str:
    """The trial rows contain no amenity or fee fields."""
    topics = [
        name
        for pattern, name in (
            ("ಲಿಫ್ಟ್|lift|elevator", "ಲಿಫ್ಟ್"),
            ("ಪಾರ್ಕಿ|parking", "ಪಾರ್ಕಿಂಗ್"),
            ("ಡಿಪಾ|ಡೆಪಾ|deposit", "ಡಿಪಾಸಿಟ್"),
            ("ಮೆಂಟೆನನ್ಸ್|maintenance", "ಮೆಂಟೆನನ್ಸ್"),
            ("ಬ್ರೋಕರೇಜ್|brokerage", "ಬ್ರೋಕರೇಜ್"),
        )
        if re.search(pattern, words)
    ]
    if not topics:
        return ""
    return " ಮತ್ತೆ ".join(topics) + " ಬಗ್ಗೆ ಇಲ್ಲಿ ಡೀಟೇಲ್ಸ್ ಇಲ್ಲ."


def property_question(text: str) -> str | None:
    """Answer standalone fee and facility questions without restarting intake."""
    words = clean(text)
    topic = r"(?:ಕಾರ್ |car )?(?:ಲಿಫ್ಟ್|lift|ಪಾರ್ಕಿಂಗ್|parking|ಡಿಪಾಸಿಟ್|deposit|ಮೆಂಟೆನನ್ಸ್|maintenance|ಬ್ರೋಕರೇಜ್|brokerage)"
    if re.fullmatch(
        rf"(?:ಅಲ್ಲಿ )?{topic}(?:[ ,]+(?:ಮತ್ತೆ |ಮತ್ತು |and |& )?{topic})* (?:ಇದೆಯಾ|ಇದ್ಯಾ|ಎಷ್ಟು|ಎಷ್ಟಿದೆ|ಇದೆಯೇ)",
        words,
    ):
        return missing_details(words)
    return None


def kannada_turn(text: str, seller_price: int | None) -> str:
    """Ground this turn without changing language selection or calling tools."""
    words = clean(text)
    hints = ["Greeting already played. Skip introductions, area praise and generic offers of help."]
    if listening_cue(words) or words in ACK:
        hints.append(
            "A short acknowledgement is not a missing fact. If you asked an open question, "
            "rephrase it briefly once. Respect a real yes/no answer to a direct confirmation."
        )
    if repair_cue(words):
        hints.append(
            "Briefly apologize once, then resolve the correction. Never ask again for a supplied detail."
        )
    if seller_price:
        hints.append(
            f"Recorded asking price INR {seller_price}. A property correction alone is NOT "
            "a price change. Do not repeat or update the price unless asked or corrected. "
            "Never offer to publish."
        )
    lease = re.search("ಲೀಸ|lease", words)
    if (
        re.search("ಕೊಡ್ಬೇಕ|ಕೊಡಬೇಕ|ಕೊಡ್ತಿದ್|ಕೊಡೋಕೆ", words)
        and (lease or re.search("ಬಾಡಿಗೆ|ರೆಂಟ್|rent", words))
        and not re.search("ನಂಬರ್|ನಂಬರು|ಫೋನ್|ಕಾಲ್|number|phone|call", words)
    ):
        hints.append(
            "Owner offering their property. Ask where it is, never where they're looking. No listing promises."
        )
    elif re.search("ತಗೋಬೇಕ|ತಗೋಕೆ|ತಗೊಬೇಕ|ತಗೋಣ|ಖರೀದಿ", words) and re.search(
        "ಸೈಟ್|ಮನೆ|ಫ್ಲಾಟ್|ಪ್ಲಾಟ್|ಶಾಪ್|site|plot|flat|shop|house", words
    ):
        hints.append(
            "They want to acquire a property. Never ask whether selling. If buying, ask only the missing area."
        )
    elif lease:
        hints.append("Only if direction is unknown in the conversation ask: ಲೀಸ್‌ಗೆ ಕೊಡ್ತಿದ್ದೀರಾ, ತಗೋಬೇಕಾ?")
    if re.search("ರೇಟ್|rate|ಬೆಲೆ", words) and re.search("ಗೊತ್ತಾ|ಎಷ್ಟು|ಎಷ್ಟಿದೆ|ಹೇಳಿ", words):
        hints.append(
            "For market rates only: no verified rate. Answer only that and stop. Never offer a plot search."
        )
    if details := missing_details(words):
        hints.append(
            f"If asked, answer directly: {details} No further question. Search again if a rental filter changed."
        )
    if "ಕಾಲ್ ಮಾಡ" in words or "call back" in words:
        hints.append(
            "If requesting a callback use staff_request(callback), explain no callback and stop."
        )
    return " ".join(hints)


# Only fast-path complete, simple requests for the supported trial locality.
# Other clauses (including amounts, corrections and handoffs) go to the model.
RENTAL_OPEN = re.compile(
    r"(?:(?:ಹಲೋ|ನಮಸ್ಕಾರ|ನನಗೆ|ನಮಗೆ)[ ,]+)*"
    r"(?:ತಿಳಕವಾಡಿ|ಟಿಳಕವಾಡಿ|ತಿಲಕವಾಡಿ|tilakwadi)(?:ಯಲ್ಲಿ| ಸೈಡ್| ಕಡೆ| ಹತ್ತಿರ)?[ ,]+"
    r"(?:(?:ಬಾಡಿಗೆಗೆ|ರೆಂಟ್‌ಗೆ|ರೆಂಟಿಗೆ) )?"
    r"(?:[1-9]|ಟೂ|ಒನ್|ತ್ರೀ|ಎರಡು|ಮೂರು) *(?:bhk|ಬಿ[. ]*(?:ಎಚ್|ಹೆಚ್|ಹೆಚ್‌|ಎಚ್‌|ಎಚ|ಹೆಚ)[. ]*ಕೆ)"
    r"(?: (?:ಮನೆ|ಫ್ಲಾಟ್))?(?: (?:ಬಾಡಿಗೆಗೆ|ರೆಂಟ್‌ಗೆ|ರೆಂಟಿಗೆ))? (?:ಬೇಕು|ಬೇಕಿತ್ತು|ಬೇಕಾಗಿತ್ತು)"
)


def intake_question(text: str) -> str | None:
    words = clean(text)
    if RENTAL_OPEN.fullmatch(words) and re.search("ಬಾಡಿಗೆಗೆ|ರೆಂಟ್‌ಗೆ|ರೆಂಟಿಗೆ", words):
        return "ತಿಂಗಳಿಗೆ ಎಷ್ಟರೊಳಗೆ ನೋಡೋಣ?"
    if re.fullmatch(r"(?:ನನ್ನ |ನಮ್ಮ )?(?:ಸೈಟ್|ಮನೆ|ಫ್ಲಾಟ್|ಪ್ಲಾಟ್) (?:ಮಾರಬೇಕಿತ್ತು|ಮಾರಬೇಕು)", words):
        return "ಎಷ್ಟು ಬೆಲೆ ಅಂದ್ಕೊಂಡಿದ್ದೀರಾ?"
    return None


def repair_cue(text: str) -> bool:
    return bool(re.search("ಹೇಳಿದ್ನ|ಹೇಳಿದ್ದ|ಹೇಳಿದೆನ|ಮೊದಲೇ ಹೇಳ|ಆಗಲೇ ಹೇಳ|ನಾನಾಗಲೇ ಹೇಳ|already told", clean(text)))


def budget_pause(text: str, items) -> str | None:
    """Handle only standalone pauses following a monthly budget question."""
    words = clean(text)
    unsure = re.fullmatch(
        r"(?:(?:ಇನ್ನೂ|ಇನ್ನು|ನನ್ನ|ಬಜೆಟ್|ಬಜೆಟ್ಟು|budget|ಫಿಕ್ಸ್|ಫಿಕ್ಸು|fix|ನಾನು|ಅದು|ಈಗ|ಇನ್ನ)|[ ,])*"
        r"(?:ಮಾಡಿಲ್ಲ|ಮಾಡಿಲ್ಲಾ|ಆಗಿಲ್ಲ|ಗೊತ್ತಿಲ್ಲ|ಗೊತ್ತಿಲ್ಲಾ|ನಿರ್ಧರಿಸಿಲ್ಲ|ತೀರ್ಮಾನಿಸಿಲ್ಲ|decide ಮಾಡಿಲ್ಲ)",
        words,
    )
    if not unsure and not listening_cue(words) and words not in {"ಸರಿ", "சரி", "ಹೌದು", "okay", "ok"}:
        return None
    questions = []
    for msg in reversed(items):
        if msg.type != "message" or msg.role != "assistant":
            continue
        line = msg.text_content or ""
        if not re.search(r"ಎಷ್ಟ", line) or not re.search("ತಿಂಗಳ|ಬಜೆಟ್|ರೆಂಟ್|budget", line):
            break
        questions.append(line)
        if len(questions) == 2:
            break
    if not questions:
        return None
    if unsure or len(questions) == 2:
        return "ಪರವಾಗಿಲ್ಲ, ಬಜೆಟ್ ಆಮೇಲೆ ನೋಡೋಣ."
    return "ತಿಂಗಳಿಗೆ ಅಂದಾಜು ಎಷ್ಟು?" if "ತಿಂಗಳ" in questions[0] else "ತಿಂಗಳಿಗೆ ಎಷ್ಟರೊಳಗೆ?"


def kannada_goodbye(text: str) -> bool:
    return bool(
        re.fullmatch(
            r"(?:ಸರಿ|ಆಯ್ತು|ok|okay|சரி)?[ ,]*(?:தேங்க்ஸ்|தாங்க்ஸ்|ಥ್ಯಾಂಕ್ಸ್|ಧನ್ಯವಾದಗಳು|thanks|thank you|ಬೈ)",
            clean(text),
        )
    )


def trial_reply(items) -> tuple[str, bool] | None:
    """Use only a successful, standalone result in the current user turn."""
    results = []
    for item in reversed(items):
        if item.type == "message" and item.role == "user":
            break
        if item.type == "function_call_output":
            results.append(item)
    else:
        return None
    if len(results) != 1 or results[0].is_error:
        return None
    result = results[0]
    if result.name == "seller_intake" and result.output.startswith(
        "Trial seller asking price INR "
    ):
        return "ಆಯ್ತು, ಬೆಲೆ ನೋಟ್ ಮಾಡ್ಕೊಂಡಿದ್ದೀನಿ. ಇನ್ನೂ ಲಿಸ್ಟ್ ಆಗಿಲ್ಲ.", False
    if result.name == "rentals" and (
        answer := rental_answer(item.text_content or "", result.output)
    ):
        return answer, False
    if result.name != "staff_request":
        return None
    if "simulated callback request" in results[0].output:
        return "ಇದು ಟೆಸ್ಟ್ ಕಾಲ್. ಇಲ್ಲಿಂದ ಕಾಲ್‌ಬ್ಯಾಕ್ ರಿಕ್ವೆಸ್ಟ್ ಹೋಗಲ್ಲ.", True
    if "simulated handover request" in results[0].output:
        return "ಇದು ಟೆಸ್ಟ್ ಕಾಲ್. ಇಲ್ಲಿಂದ ಆಫೀಸಿಗೆ ಕನೆಕ್ಟ್ ಮಾಡೋಕಾಗಲ್ಲ.", True
    return None


def revised_budget(text: str) -> int | None:
    """Only complete, unambiguous rupee changes. Leave compound requests to the model."""
    match = re.fullmatch(
        r"(?:(?:ಅಯ್ಯೋ|ಅಲ್ಲ|ನಾನಾಗಲೇ|ಆಗಲೇ|ಹೇಳಿದ್ನಲ್ಲ|ಹೇಳಿದ್ದೆ|ಇಲ್ಲ|ನನ್ನ|ಆ|ಈ|ತಿಂಗಳಿಗೆ)[ ,]+)*"
        r"(?:ಬಜೆಟ್|ಬಜೆಟ್ಟು|budget)\s*₹?([0-9]{4,6}|[0-9]{1,2},[0-9]{3})"
        r"(?: ರೂಪಾಯಿ)?(?: ಅಷ್ಟೇ| ಒಳಗೆ| ಮಾತ್ರ)?",
        clean(text),
    )
    return int(match[1].replace(",", "")) if match else None


def rental_answer(text: str, output: str) -> str | None:
    words = clean(text)
    prefix = "ಕ್ಷಮಿಸಿ, " if repair_cue(words) else ""
    details = missing_details(words)
    extra = " " + details if details else ""
    if output.startswith("No active match"):
        return prefix + "ಅಷ್ಟು ಬಜೆಟ್‌ಗೆ ಅಲ್ಲಿ ಸದ್ಯ ಸಿಗ್ತಿಲ್ಲ." + extra
    match = re.fullmatch(
        r"\w+, Tilakwadi, (\d+) BHK, monthly rent INR (\d+)\. No visit slots\.", output
    )
    if match:
        return prefix + f"ಒಂದು ಆಪ್ಷನ್ ಇದೆ, ತಿಂಗಳಿಗೆ ₹{match[2]}." + extra
    return None
