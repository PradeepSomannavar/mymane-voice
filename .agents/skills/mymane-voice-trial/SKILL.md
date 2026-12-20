---
name: mymane-voice-trial
description: Plan, implement or diagnose MyMane inbound Plivo India SIP, LiveKit room, Sarvam audio, recording and human transfer tests.
---

Use [the trial matrix](../../../docs/india-trial.md). Pick the smallest failing leg and establish whether the preceding leg worked.

1. Trace ingress, room dispatch, received audio, final transcript, model response and first audible reply separately. Correlate legs with an opaque test ID.
2. For a transfer, track caller, employee and assistant subscriptions. Verify private briefing isolation and exactly one active responder after acceptance. Test no-answer too.
3. Reconcile recorded duration and audible speakers against the call timeline. Check playback across transfer boundaries. A recording URL alone proves little.
4. Reproduce locally with synthetic events first. Use an authorized test line for live checks. Stop on unexpected routing, disclosure failure or uncontrolled charges. Never dial customers.
5. Record redacted evidence by trial ID, including failures. A mock cannot pass a carrier check.
