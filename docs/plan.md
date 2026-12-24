# Delivery plan

**Current milestone · M1 browser trial.** The [playground](playground.md) is ready for local samples. The [browser model benchmark](model-benchmark.md) has initial Sarvam text and rental audio results. Complete the remaining multilingual audio checks. Verify Plivo India readiness and LiveKit Cloud eligibility before T1 of the [India trial](india-trial.md). A synthetic Chrome microphone enquiry passed with local LiveKit and live Sarvam services. A tester previously used the local microphone. The Plivo phone path remains unverified. Voice tuning is deferred.

## M0 · Repository baseline

Maintain a private repository with the [decision register](decisions.md), [architecture](architecture.md), test matrix and [agent instructions](../AGENTS.md). Validate Markdown links, Mermaid syntax and skill metadata. Keep provider credentials outside the repository.

## M1 · Prove the phone path

**Browser preparation.** Verify the [development environment](architecture.md#development-environment) from a fresh checkout using documented commands and setup checks. Confirm the browser can join and leave a test room with Docker stopped. Record these results separately from the phone trial.

1. Confirm test account readiness. Configure a dedicated India test number, restricted SIP ingress and one isolated LiveKit room per call.
2. Demonstrate two-way audio before adding Sarvam, an evaluation LLM and synthetic property tools.
3. Run the [trial matrix](india-trial.md), including recording boundaries and both browser and mobile handoffs. Use a minimal test client.
4. Review measured results and document the chosen deployment, costs and unresolved constraints. If a required path fails, fix and repeat or agree a scope change before M2.

## M2 · First usable product

| Order | Deliverable | Acceptance check |
| --- | --- | --- |
| 1a | [Administrator onboarding](architecture.md#employee-sign-in), PostgreSQL and basic roles | Test invitations and direct account creation. Reject public registration, mismatched Google identities and expired, revoked, replaced or reused links. |
| 1b | Google OpenID Connect, email/password and dashboard shell | Test both activation methods and password recovery. Verify equal permissions for linked methods, all-device logout, deactivation and restricted recording access. |
| 2 | Property editor, import and knowledge | Import sample listings, report invalid rows, avoid duplicates and exclude withdrawn properties. Cite the listing or policy behind each answer internally. |
| 3 | AI configuration, browser playground and inbound receptionist | Change a greeting, run a simulated conversation and repeat by phone. Search inventory, capture seller leads and preserve context through language changes. |
| 4 | Customer profiles, lead ownership and human handover | Verify returning callers before recall. Transfer to an available employee or offer a callback task. Repeated events create no duplicate task. |
| 5 | History, private playback and analysis | Show original speaker turns, English summary, lead details, duration, transfer outcome and estimated usage cost. Verify recording expiry with a simulated clock. |

**Release demonstration.** Sign in, import a synthetic Tilakwadi rental, then call in Kannada asking for a 2BHK below ₹18,000. Switch to English, interrupt the agent and request a human. Check that the correct listing, employee handoff, recording and follow-up appear in one call record. Repeat with an unavailable listing and a busy employee.

**Before customer traffic.** Review privacy and access policies, exercise deletion and restore, check costs and test 5 then 10 concurrent calls for isolation, audio quality and latency. Define acceptable thresholds with the owner from M1 measurements. Document operating limits and a manual route to staff. See [pre-traffic readiness](pre-traffic-readiness.md).

## Later releases

- Staff operations — advanced routing, live supervision, human outbound mobile and browser calling, visit scheduling, custom roles, MFA and team availability.
- Messaging — consent-based WhatsApp sharing, reminders and a two-way inbox with shared customer context.
- Agent studio — versioned workflows, visual editing, automated simulations and conversation quality review.
- Scale — advanced failover and higher concurrency after load testing. Evaluate existing CRM integration when access becomes available.

These groups describe scope. Prioritize them after M2 feedback. SaaS billing and multi-company administration have no committed release.
