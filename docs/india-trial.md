# Plivo India × LiveKit trial

**Status — unrun.** First readiness question for the owner — is an India-region Plivo organization already KYC-verified with an available Indian test number? A separate test line protects the existing MyMane number.

## Preparation

1. Verify organization region, KYC, test number, permitted employee destinations, spend ceiling and an authorized tester in India. Leave all production routes unchanged.
2. Check [Plivo India requirements](https://www.plivo.com/docs/voice-agents/sip-trunking/deploy/calling-in-india). LiveKit Cloud lists [project region pinning](https://docs.livekit.io/deploy/admin/regions/region-pinning/) on Scale or higher. Verify eligibility, required routing controls and price before subscribing. For [SIP routing](https://docs.livekit.io/telephony/features/region-pinning/), confirm `<sip-subdomain>.india.sip.livekit.cloud` for inbound calls. For employee transfer legs set `destination_country` to `in` and verify actual routing. Check browser media placement separately.
3. Restrict ingress to the intended trunk and number. Dispatch each call to a fresh room. Inspect region evidence and redacted failure codes. Plivo code 4590 indicates a media anchoring violation.
4. Use synthetic profiles and listings, test credentials in a secret store and consenting staff. Disable capture until the approved disclosure and consent flow permits it. Set a test cutoff and a route restoration plan.

## Run in order

| ID | Exercise | Pass evidence |
| --- | --- | --- |
| T1 | Call from India. Join a test room with a human test endpoint before adding AI. | One inbound leg, one room, two-way speech, region evidence and clean hangup. Check for 4590. |
| T2 | Add Python agent, [Sarvam speech](https://docs.livekit.io/agents/models/stt/sarvam/) and one evaluation LLM. Interrupt an answer. | Audible response, old playback stops, no stale reply resumes. Measure end of caller speech to first audible reply. |
| T3 | Run one buying, renting, selling or leasing scenario per language and a mixed Kannada/English scenario. | Verify localities, lakh values, monthly rent and intent with fluent reviewers. Include missing listing and correction cases. |
| T4 | Exercise permitted recording and a refusal. Compare each candidate recorder on separate test runs. | Both speakers audible when permitted. No unauthorized capture on refusal. Verify playback access denial and cleanup. |
| T5 | Test direct mobile transfer and [warm transfer](https://docs.livekit.io/telephony/features/transfers/warm/) to a designated employee, then busy and decline. | Caller cannot hear private briefing. Staff can accept. Unanswered call returns to the assistant where supported. Record gaps, leg IDs and callback task outcome. |
| T6 | Monitor from a browser, take over, then attempt unauthorized access. | Monitor starts muted, accepted employee replaces AI, unauthorized user denied. Check caller continuity and recording boundaries. |
| T7 | Reconcile charges and cleanup. | Separate carrier legs, room, model, STT, TTS, storage and recording costs. Report INR per connected minute and sample count. Verify no dangling sessions, routes or retained test audio. |

## Decision record

For each test retain a redacted row with run ID, date, environment, configuration version, scenario, observed result, sample size, latency, cost, status and next action. Keep sensitive evidence outside Git. Distinguish measured charges from estimates. Do not infer tail latency from a handful of calls.

**Proceed to M2** after reviewing all seven results, choosing a recording path and documenting acceptable quality, latency and cost. A failure or unknown remains open until reproduced and resolved or explicitly accepted with a revised plan. No production cutover follows automatically.
