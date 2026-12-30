"""Post-call structured English detail extraction for saved CallRecords."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_EXTRACTION_PROMPT = """You extract structured call details from a Belagavi real-estate phone call transcript (which may be in Kannada, Marathi, Hindi, English, or mixed Kanglish).
Return ONLY a valid JSON object (no markdown, no explanation) with these exact keys:
{
  "caller_name": "Caller's full name if mentioned, else empty string",
  "call_type": "One of: 'Buy or rent', 'Listing', 'Enquiry', 'Other'",
  "wants_to": "Short action: 'Buy', 'Rent', 'Lease', 'PG', 'Sell', 'Rent out', 'Lease out', 'Information', or ''",
  "intent": "One of: 'buy', 'rent', 'lease_seek', 'pg', 'sell', 'lease_offer', 'info', ''",
  "property_type": "e.g. 'Agricultural land', '2 BHK flat', 'Plot', 'Independent house', 'Commercial shop', 'Office', 'Godown', 'PG', or ''",
  "details": "Size/specs e.g. '0.5 acre, 15-20 gunta', '2 BHK', '30x40 ft, third floor', '250 sq ft, main road', or ''",
  "area": "Belagavi locality name(s) in English (e.g. 'Bhagya Nagar, Tilakwadi'), or 'Any area in Belagavi' / 'Any quiet area in Belagavi' if caller is flexible, or ''",
  "budget": "Human-readable budget or expected rent/price e.g. '15-20 lakh', '₹20,000/month', '1 crore', 'Flexible', or ''",
  "budget_inr": null or integer rupees (e.g. 15000, 1500000, 10000000),
  "bedrooms": null or integer (e.g. 2, 3),
  "how_soon": "Urgency/availability in English e.g. 'Immediately', '15 days', '1-2 months', 'Later', or ''",
  "callback_needed": true or false,
  "callback_reason": "Accurate brief English reason matching the caller's ACTUAL intent (for seekers: 'Share matching options and arrange site visit'; for owner listings: 'Verify property details and publish listing'; for general info/loan/other: state their actual query), else ''",
  "request": "One crisp English sentence summarizing what the caller actually wants (include both requirements if multi-intent, e.g. buying AND selling)",
  "summary": "1-2 concise, accurate English sentences summarizing the call and caller context"
}
Rules:
- Match `callback_reason`, `request`, and `summary` STRICTLY to the caller's actual intent: NEVER mention 'matching options' or 'site visit' when the caller is an owner listing their own property to sell/rent/lease out!
- Instagram video / website callers: If the caller saw a property on an Instagram video/reel or the MyMane website, mention 'Source: Instagram video' (or 'Source: Website') in `details` and `summary`, and set `callback_reason` to e.g. 'Share details and arrange site visit for property seen on Instagram video'.
- Out-of-city callers (outside Belagavi) or wrong number / spam: Set `call_type` to 'Other', `callback_needed` to false, and `callback_reason` to ''.
- Brokers / agents / builders: Clearly note 'Broker/Agent' (and agency name if mentioned) in `details` and `summary` so the team knows before calling back.
- Never guess `wants_to: 'Rent'` when the caller never mentioned renting; if the caller only stated a property and a lakh/crore purchase-scale budget without saying rent/lease, classify as `Buy` (or `Information` if truly ambiguous).
- If the caller says any area/place in Belagavi is okay (or prefers a quiet/main-road area), record `area` as 'Any area in Belagavi' (or 'Any quiet area in Belagavi') rather than leaving it blank or inventing a locality. If budget is flexible/exploring, record `budget` as 'Flexible'.
- If the caller has multiple intents (e.g. wants to buy one property AND sell/rent out another), set primary fields to the main intent and clearly describe BOTH in `request`, `details`, and `summary`.
- Known Belagavi localities: Bhagya Nagar, Tilakwadi, Sadashiv Nagar, Hanuman Nagar, Hindwadi, Shahapur, Khade Bazar, Angol, Vadgaon, Udyambag, Kanabargi, Mahantesh Nagar, Nehru Nagar, Rani Chennamma Nagar, Parvati Nagar, Malmaruti, Jadhav Nagar, Shahu Nagar, Camp, Goaves, RPD Cross, Khasbag, Ganeshpur, Peeranwadi, Macche, Airport Road, Nanawadi, Subhash Nagar, Auto Nagar, Bauxite Road, Sambra.
- This transcript comes from noisy Indian mobile phone ASR across Kannada, Marathi, Hindi, and English. Use phonetic reasoning and Belagavi real-estate domain knowledge to recover the caller's intended meaning for ANY misheard locality (normalize to the real Belagavi spelling above), property type, unit (BHK, gunta, acre, sq ft, 30x40), or budget amount.
- NEVER copy nonsensical or garbled ASR artifacts verbatim into details, request, or summary — either normalize them to the clear intended real-estate term or omit unintelligible noise.
- Never invent facts not supported by the conversation; leave truly unknown fields as empty string or null."""

_VALID_INTENTS = {"buy", "rent", "lease_seek", "pg", "sell", "lease_offer", "info", ""}
_VALID_CALL_TYPES = {"Buy or rent", "Listing", "Enquiry", "Other"}


def _clean_json_text(raw: str) -> str:
    txt = raw.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start != -1 and end != -1 and end > start:
        return txt[start : end + 1]
    return txt


def _normalize_extracted(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in (
        "caller_name",
        "wants_to",
        "property_type",
        "details",
        "area",
        "budget",
        "how_soon",
        "callback_reason",
        "request",
        "summary",
    ):
        val = data.get(key)
        out[key] = str(val).strip()[:500] if val is not None else ""

    if len(out["caller_name"]) <= 1:
        out["caller_name"] = ""

    ct = str(data.get("call_type") or "").strip()
    out["call_type"] = ct if ct in _VALID_CALL_TYPES else "Enquiry"

    intent = str(data.get("intent") or "").strip().lower()
    wants_lower = out["wants_to"].lower()
    if wants_lower == "sell" and intent in ("lease_offer", ""):
        intent = "sell"
    elif wants_lower in ("rent out", "lease out") and intent in ("sell", ""):
        intent = "lease_offer"
    elif wants_lower == "buy" and intent == "":
        intent = "buy"
    elif wants_lower == "rent" and intent == "":
        intent = "rent"
    out["intent"] = intent if intent in _VALID_INTENTS else ""

    for int_key in ("budget_inr", "bedrooms"):
        raw_num = data.get(int_key)
        try:
            num = int(raw_num) if raw_num is not None and str(raw_num).strip() != "" else None
            out[int_key] = num if (num is not None and num > 0) else None
        except (TypeError, ValueError):
            out[int_key] = None

    cb = data.get("callback_needed")
    out["callback_needed"] = bool(cb) if isinstance(cb, bool) else str(cb).lower() == "true"
    return out


def extract_call_details(
    turns: list[dict[str, Any]],
    *,
    primary_language: str = "kn",
) -> dict[str, Any]:
    """Run a fast post-call LLM extraction to produce structured English call details."""
    if not turns or not any(t.get("speaker") == "caller" for t in turns):
        return {}

    transcript_lines = [
        f"{str(t.get('speaker', 'unknown')).upper()}: {str(t.get('text', '')).strip()}"
        for t in turns
        if str(t.get("text", "")).strip()
    ]
    if not transcript_lines:
        return {}

    sarvam_key = os.getenv("SARVAM_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if sarvam_key:
        url = "https://api.sarvam.ai/v2/chat/completions"
        headers = {
            "Authorization": f"Bearer {sarvam_key}",
            "api-subscription-key": sarvam_key,
            "Content-Type": "application/json",
        }
        body: dict[str, Any] = {
            "model": "sarvam-105b-conversations",
            "max_tokens": 350,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": _EXTRACTION_PROMPT},
                {
                    "role": "user",
                    "content": f"Primary language: {primary_language}\n\nTranscript:\n"
                    + "\n".join(transcript_lines),
                },
            ],
        }
    elif openai_key:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {openai_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": "gpt-4o-mini",
            "max_completion_tokens": 350,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": _EXTRACTION_PROMPT},
                {
                    "role": "user",
                    "content": f"Primary language: {primary_language}\n\nTranscript:\n"
                    + "\n".join(transcript_lines),
                },
            ],
        }
    else:
        return {}

    try:
        resp = httpx.post(url, headers=headers, json=body, timeout=12.0)
        resp.raise_for_status()
        payload = resp.json()
        content = payload["choices"][0]["message"]["content"] or ""
        parsed = json.loads(_clean_json_text(content))
        if isinstance(parsed, dict):
            return _normalize_extracted(parsed)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Post-call structured extraction failed: %s", exc)
    return {}
