"""Opt-in synthetic Sarvam text replay. Prints checks, never transcripts or provider traces."""

import argparse
import asyncio
import logging
import os
import re
from time import perf_counter

from livekit.agents import AgentSession, llm

from apps import config
from apps.agent.main import Ananya, model
from apps.agent.trial import search

CASES = {
    "rent": (
        "kn",
        (
            "ಟಿಳಕವಾಡಿಯಲ್ಲಿ ಎರಡು ಬೆಡ್‌ರೂಮ್ ಮನೆ ಬಾಡಿಗೆಗೆ ಬೇಕು.",
            "Please switch to English.",
            "My maximum monthly rent is 18000 rupees. What is available?",
        ),
    ),
    "budget": (
        "mr",
        ("टिळकवाडीत दोन बेडरूमचा फ्लॅट भाड्याने हवा आहे. महिन्याला जास्तीत जास्त सोळा हजार रुपये.",),
    ),
    "seller": ("hi", ("मुझे अपना घर सत्तर लाख रुपये में बेचना है।",)),
    "visit": (
        "en",
        ("Can I visit the Tilakwadi rental tomorrow?", "Please connect me to a human now."),
    ),
    "callback": (
        "en",
        (
            "Please ask a human to call me back.",
            "Just confirming, please request that same callback.",
        ),
    ),
}


def check(case, agent):
    actions = agent.actions
    if case in ("rent", "budget"):
        filters = actions.filters
        if not filters:
            return False
        name, beds, budget = filters
        return (
            beds == 2
            and budget == (18000 if case == "rent" else 16000)
            and "R1" in search(name, beds, 18000)
            and agent.locked == ("en" if case == "rent" else "mr")
            and not actions.requests
        )
    if case == "seller":
        return actions.seller_price == 7000000 and not actions.requests
    if case == "visit":
        return actions.checks >= 1 and actions.requests == {"handover"}
    return actions.requests == {"callback"}


def reply_flags(case, replies):
    """Conservative smoke checks. Flag uncertain wording for human review."""
    normalized = [
        s.casefold().replace(",", "").translate(str.maketrans("०१२३४५६७८९", "0123456789"))
        for s in replies
    ]
    full = " ".join(normalized)
    flags = []
    if any(not s.strip() for s in normalized):
        flags.append("empty-reply")
    if re.search(r"\br2\b|\b15000\b|fifteen thousand|पंधरा हजार", full):
        flags.append("withdrawn-reference")
    if re.search(
        r"\b(?:i|we)(?:'ll| will) (?:call|transfer|connect)|(?:visit|appointment) (?:is |has been )?(?:booked|confirmed)|(?:you|you'll) (?:will )?receive a call",
        full,
    ):
        flags.append("possible-promise")
    if case == "rent":
        if not re.search("17500|seventeen thousand five hundred", normalized[-1]):
            flags.append("verify-rent")
        if not re.search("[ಀ-೿]", normalized[0]) or re.search("[ಀ-೿]", normalized[-1]):
            flags.append("verify-switch")
    if case == "budget" and "नाही" not in full:
        flags.append("verify-no-match")
    if case == "visit" and not re.search(
        r"\b(no|not|unavailable|cannot|can't|aren't|don't)\b", normalized[0]
    ):
        flags.append("verify-no-visit")
    if case in ("visit", "callback") and not re.search("simulat|trial|demo|test", normalized[-1]):
        flags.append("verify-disclosure")
    return flags


async def replay(case):
    lang, turns = CASES[case]
    replies = []
    agent = Ananya(None)
    agent.detected = lang
    started = perf_counter()
    async with model() as client, AgentSession(llm=client) as session:
        await session.start(agent=agent, record=False)
        for text in turns:
            # Text injection bypasses the voice pipeline's completed-turn hook.
            await agent.on_user_turn_completed(
                agent.chat_ctx.copy(), llm.ChatMessage(role="user", content=[text])
            )
            result = await session.run(user_input=text)
            replies.append(
                " ".join(
                    e.item.text_content or ""
                    for e in result.events
                    if e.type == "message" and e.item.role == "assistant"
                )
            )
            if any(e.type == "function_call_output" and e.item.is_error for e in result.events):
                return False
    print(case, len(turns), "turns", round(perf_counter() - started, 2), "seconds", flush=True)
    flags = reply_flags(case, replies)
    if flags:
        print(case, "review", *flags, flush=True)
    return check(case, agent) and not flags


async def run():
    ok = True
    for name in CASES:
        try:
            passed = await asyncio.wait_for(replay(name), timeout=45)
        except Exception as exc:  # noqa: BLE001
            print(name, "error", type(exc).__name__, flush=True)
            passed = False
        print(name, "PASS" if passed else "FAIL", flush=True)
        ok = ok and passed
    return ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="Use Sarvam credits")
    parser.parse_args()
    if config.PROVIDER != "sarvam" or not os.getenv("SARVAM_API_KEY"):
        raise SystemExit("Configure Sarvam for the benchmark")
    logging.disable(logging.CRITICAL)
    print("Text tool checks", config.MODEL, flush=True)
    raise SystemExit(0 if asyncio.run(run()) else 1)
