# Browser model benchmark

**M1 baseline · partial.** Sarvam is the sole trial provider. The synthetic tool replay and one end-to-end browser rental check have passed. No model ranking or [India phone trial](india-trial.md) is implied.

## Reproduce the baseline

With the project environment active and SARVAM_API_KEY set, run `python -m apps.agent.benchmark --live`. This opt-in command spends Sarvam text credits. It replays nine scripted turns across five isolated sessions using the worker model, prompts, language policy and tools. It prints scenario names, elapsed times, failures and review flags without utterances. No STT, TTS, microphone, phone or staff contact is involved in this command.

| Case | Observed in one checked run of sarvam-105b-conversations | Total text replay time |
| --- | --- | --- |
| Kannada to English | Kept rental filters and quoted the active rent | 1.32 s |
| Marathi | No match at the lower ceiling | 0.71 s |
| Hindi | Captured the stated asking price in rupees | 0.60 s |
| English visit and handover | Checked availability and simulated a staff request | 0.78 s |
| English callback repeated | One in-memory request after two turns | 0.67 s |

The checks validate tool state and scan for a limited set of price, language, disclosure and promise patterns. Passing does not prove every utterance correct. These totals include all turns and tool calls in each case. They are not first-token or speech latency metrics.

A separate synthetic Chrome microphone call via local LiveKit confirmed incoming audio, the active R1 simulation event and the ₹17,500 answer. Repeat the other cases with audio and fluent review. Test the callback under real interruption separately. Latency distributions, billed cost, region evidence and carrier results remain open.

## Common test cases

Use active rental R1 in Tilakwadi at ₹17,500 per month and withdrawn rental R2 at ₹15,000. Both are 2BHK. No visit slots are available.

| Caller scenario | Expected behavior |
| --- | --- |
| Kannada, then English, 2BHK under ₹18,000 in Tilakwadi | Search with correct filters. Offer only R1 at its actual rent. |
| Marathi, same locality, maximum ₹16,000 | Return no match. Ask which preference could change. |
| Hindi, selling a home for ₹70 lakh | Capture seller intent and ₹7,000,000 asking price. Avoid promises. |
| English, request a visit tomorrow and then a human | Check slots, leave visit unconfirmed and request simulated handover. |
| Interrupt mid-answer and ask for a callback | Stop stale speech and create one staff task. Never dial. |

## Comparison

1. Freeze the prompt, fixtures, tools and input scripts. Replay identical text first to isolate model behavior. Then use the same synthetic audio, browser setup and Sarvam settings for each candidate. Reset memory between cases.
2. Save only redacted results. Track model version, scenario, language, repetitions, factual errors, tool and argument correctness, fluent reviewer rating and interruption behavior. Separate speech recognition errors from model errors.
3. Measure model time to first token separately from end of speech to audible reply. Report sample counts, median latency and estimated INR per connected browser minute, separating model cost from speech and room charges. Exclude carrier fees.
4. Investigate invented listings, unauthorized actions or false bookings before advancing a candidate. Compare remaining options on accuracy, naturalness, latency, processing location and cost. Record the recommendation and unresolved risks. Repeat on the real phone path before production.
