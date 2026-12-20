# Browser model benchmark

**Proposed protocol · unrun.** Select the first LLM for the [India trial](india-trial.md). Start with one provider and repeat with another before ranking. Use synthetic listings and mock actions only.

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
