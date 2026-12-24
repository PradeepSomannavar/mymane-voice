# Pre-traffic readiness

This document records the measured **Before customer traffic** checks required by the [delivery plan](plan.md#m2--first-usable-product) before enabling live customer telephony traffic.

## 1. Privacy and access policy review

| Control | Implementation | Verification |
| --- | --- | --- |
| Invitation-only onboarding | No public registration route; admins invite or create accounts explicitly. | `tests/test_m2_onboarding.py` |
| Credential security | Argon2id password hashing; SHA-256 hashed session, invite, and reset tokens; `Cache-Control: no-store` on auth/playback grants. | `tests/test_m2_onboarding.py`, `tests/test_m2_auth_1b.py` |
| OIDC isolation | Google OIDC verifies `aud`, `iss`, and `email_verified`; never auto-provisions or auto-merges by email. | `tests/test_m2_auth_1b.py` |
| Recording playback RBAC | Restricted to `owner`, `manager`, and `qa`; `sales` receives `403` with audit logging. Private `storage_key` is never returned to clients. | `tests/test_m2_auth_1b.py`, `tests/test_m2_call_history.py` |
| 90-day recording retention | Automated expiry sweep (`POST /api/recordings/expire`) purges expired recordings, clears `storage_key`, sets `deleted_at`, and records `recording.expired_purged`. | Simulated Day 0 / 89 / 90+1s clock test |
| Returning-caller privacy | `/api/customers/recall` reveals zero history on shared phone numbers until `verified=True` and caller name matches. | `tests/test_m2_customers_tasks.py` |
| Customer deletion | Soft-delete clears stored preferences (`{}`) and excludes the profile from recall. | `tests/test_m2_customers_tasks.py` |
| Repository hygiene | Gitleaks pre-commit/review scan across full Git history; zero secrets, audio, transcripts, or model weights committed. | `scripts/check_local.py --review` |

## 2. Backup, deletion and restore exercise

Verified live against dedicated **PostgreSQL 16** (`docker-compose.yml`) using `scripts/db_backup_restore_check.py`:

- Seeded synthetic rows across `employees`, `properties`, `customer_profiles`, `property_leads`, `staff_tasks`, `call_records`, and `recording_assets`.
- Created logical backup via `pg_dump --clean --if-exists` (**57,528 bytes**).
- Exercised customer soft-delete preference erasure (`preferences_json == "{}"`) followed by full schema drop (`DROP SCHEMA public CASCADE; CREATE SCHEMA public;`).
- Restored from the dump via `psql -v ON_ERROR_STOP=1` and verified exact row-for-row recovery across all 7 tables.

## 3. Concurrency, isolation and voice-isolator latency

Measured locally on **2026-12-24** against live **PostgreSQL 16** and the pinned **Scicom `voice-isolator-cpu` INT8 (`voicebot` mode)** using `scripts/concurrency_benchmark.py`:

### PostgreSQL 16 room isolation & DB round-trip latency

| Concurrent calls | Cross-room isolation | Total wall time | Per-call DB p50 | Per-call DB p95 |
| --- | --- | --- | --- | --- |
| 5 | Passed (0 leaks) | 98.11 ms | 80.61 ms | 91.75 ms |
| 10 | Passed (0 leaks) | 124.74 ms | 89.89 ms | 112.37 ms |

### Local voice isolation (`voicebot` ONNX, 50 ms frame budget)

| Concurrent calls | Real-time factor | Frame mean | Frame p50 | Frame p95 | Frame p99 | Within 50 ms p95? |
| --- | --- | --- | --- | --- | --- | --- |
| 5 | 0.462x | 22.23 ms | 21.50 ms | 27.96 ms | 40.69 ms | Yes |
| 10 | 0.784x | 35.72 ms | 33.27 ms | 50.53 ms | 71.80 ms | Marginal (p95 > 50 ms) |

## 4. Estimated usage costs (excluding PSTN)

Computed from `apps/agent/pg_inventory.py` (`DEFAULT_RATES_INR` when `INR_*` overrides are unset):

| Call profile | Estimated AI + room cost (INR) |
| --- | --- |
| Short call (1 min) | ₹1.06 |
| Typical call (3 min) | ₹3.21 |
| Long call (5 min) | ₹5.39 |
| 100 typical calls / month | ₹321.40 |
| 500 typical calls / month | ₹1,607.00 |
| 1,000 typical calls / month | ₹3,214.00 |

*Note: Plivo India SIP/PSTN per-minute charges will be added once Plivo is configured.*

## 5. Operating limits and thresholds

- **Single worker host concurrency limit:** **5 concurrent voice calls** with `voicebot` isolation enabled (p99 frame latency `40.69 ms < 50 ms`). Scale horizontally to 2 worker instances (or 8+ dedicated vCPUs) before accepting 10 simultaneous live calls.
- **Voice isolator automatic fallback:** If ONNX inference stalls or raises an error, `ScicomFrameProcessor` bypasses cleanly to raw audio without dropping the call.
- **Database latency target:** Per-call persistence & search round-trips < 250 ms p95 (measured 91.75 ms at 5 calls, 112.37 ms at 10 calls).
- **Recording retention:** Automated daily sweep via `POST /api/recordings/expire`; recordings older than 90 days are purged and immediately blocked (`410 Gone`) on playback.

## 6. Manual route to staff (fallback runbook)

If LiveKit, Sarvam STT/TTS/LLM, or the worker host is unavailable—or when a caller asks for a human:

1. **In-call handover:** Dhvani logs an idempotent `handover` or `callback` task in `staff_tasks` routed automatically to the customer's active owner → active `sales` → `manager` → `owner`.
2. **Staff callback queue:** Signed-in staff open **Call history** in the dashboard to review the caller's original multilingual turns, English summary, matched listing reference, and assigned task.
3. **Outage fallback (manual telephony route):** When Plivo is configured, set the Plivo SIP trunk failover URI / backup destination to the MyMane office reception mobile/landline so inbound calls ring human staff directly if the LiveKit SIP endpoint returns non-2xx or times out after 5 seconds.
