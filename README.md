# MyMane Voice

> **Real-time multilingual AI voice receptionist (Dhvani / ಧ್ವನಿ) & Insights dashboard for [MyMane](https://www.mymane.in/) in Belagavi.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-149ECA?style=flat-square&logo=react&logoColor=white)
![LiveKit](https://img.shields.io/badge/LiveKit-Agents-111111?style=flat-square)
![Sarvam AI](https://img.shields.io/badge/Sarvam_AI-saaras%3Av4_%7C_105b_%7C_bulbul%3Av4--flash-0F172A?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)

## About

**MyMane Voice** answers inbound Belagavi real-estate calls in **Kannada** (default), **Marathi**, **Hindi**, and **English**, naturally collects missing requirements from property seekers and owners without repeating questions, records audio, extracts structured English leads into **PostgreSQL**, and surfaces demand analytics in a monochrome operations dashboard.

### Key Capabilities
- **Natural Belagavi Voice AI**: Code-mixed urban Kannada, Marathi, Hindi, and Indian English powered by Sarvam `saaras:v4`, `sarvam-105b-conversations` (97% prefix-cached), and `bulbul:v4-flash` (`temperature=0.2` for steady pitch & timbre).
- **Noise-Resilient Real-Time Audio**: High-pass telecom filtering + local ONNX primary-speaker isolation (`agent` mode, zero cold dead-zone) + pre-warmed Silero VAD (`0.35s` endpointing) + full-turn unbroken TTS synthesis.
- **Structured Lead Capture**: Post-call English extraction (`caller_name`, `wants_to`, `property_type`, `area`, `details`, `budget`, `how_soon`, `callback_reason`, `summary`) saved automatically to PostgreSQL.
- **Operations & Insights Dashboard**: Real-time demand split, urgency bars, budget distributions, top Belagavi localities, language mix, private RBAC recording playback, CSV export, and manual audio recording cleanup (by selection or age filter, preserving transcripts & analytics).
- **One-Command VPS Deployment**: Production 5-container Docker Compose stack with automatic Let's Encrypt HTTPS via Caddy.

---

## Real-Time Call Flow

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Caller (PSTN)
    participant Plivo as Plivo India
    participant Caddy as Caddy (HTTPS/WSS)
    participant API as FastAPI Bridge
    participant LK as LiveKit Server
    participant Agent as Dhvani Agent (ONNX + VAD)
    participant Sarvam as Sarvam AI (STT / LLM / TTS)
    participant DB as PostgreSQL + Recordings

    Caller->>Plivo: Calls +91 80655 38663
    Plivo->>Caddy: POST /api/telephony/plivo/answer
    Caddy->>API: Signed Answer Webhook
    API-->>Plivo: Bidirectional <Stream> XML (16 kHz PCM)

    Plivo->>Caddy: WSS /api/telephony/plivo/stream
    Caddy->>API: Stream 16 kHz L16 audio
    API->>LK: Join room & publish high-pass filtered audio
    LK->>Agent: Dispatch job (pre-warmed Silero VAD)

    loop Live Conversation (up to 3 min)
        Caller->>Plivo: Speaks (Kn / Mr / Hi / En)
        Plivo->>API: Inbound PCM frames
        API->>LK: Publish caller track
        LK->>Agent: Primary-speaker ONNX isolator + Silero VAD
        Agent->>Sarvam: saaras:v4 (codemix STT + Belagavi keyterms)
        Sarvam-->>Agent: Final transcript
        Agent->>Sarvam: sarvam-105b-conversations (prefix-cached LLM)
        Sarvam-->>Agent: 1-line calm reply (+ optional end_call)
        Agent->>Sarvam: bulbul:v4-flash (full-turn TTS, temp=0.2)
        Sarvam-->>Agent: Unbroken 16 kHz PCM audio
        Agent->>LK: Publish agent track (120 ms jitter buffer)
        LK->>API: 20 ms playAudio frames
        API->>Plivo: Stream audio to handset
        Plivo->>Caller: Hears Dhvani (~0.8–1.0s on India VPS)
    end

    Agent->>LK: end_call('completed') after playout tail
    Agent->>DB: Save WAV recording + structured English extraction
    DB-->>API: Visible in Insights & Calls Dashboard
```

---

## Architecture & Stack

| Layer | Technology | Path |
|---|---|---|
| **Telephony Bridge** | Plivo Bidirectional `<Stream>` (16 kHz L16) + WebRTC High-Pass Filter | [`apps/api/plivo_stream.py`](apps/api/plivo_stream.py) |
| **Media Router** | Self-hosted LiveKit Server (internal Docker network) | [`docker-compose.prod.yml`](docker-compose.prod.yml) |
| **Voice AI Worker** | LiveKit Agents + Pre-warmed Silero VAD + Local ONNX Isolator (`agent` mode) | [`apps/agent/main.py`](apps/agent/main.py) |
| **Speech & LLM** | Sarvam `saaras:v4` (STT) · `sarvam-105b-conversations` (LLM) · `bulbul:v4-flash` (TTS) | [`apps/agent/ananya.json`](apps/agent/ananya.json) |
| **Backend & Storage** | FastAPI + SQLAlchemy + Alembic + PostgreSQL 16 | [`apps/api/`](apps/api) · [`packages/database/`](packages/database) |
| **Dashboard UI** | React 19 + TypeScript + Vite | [`apps/web/`](apps/web) |
| **Reverse Proxy** | Caddy 2 (automatic Let's Encrypt TLS & WSS) | [`infrastructure/docker/Caddyfile`](infrastructure/docker/Caddyfile) |

---

## Production Deployment (Hostinger India VPS)

Recommended region: **Mumbai (India)** for lowest latency to Plivo India and Sarvam AI (~0.8–1.0 s real-call turn latency).
- **KVM 2 (2 vCPU, 8 GB RAM)**: ~10–12 simultaneous calls
- **KVM 4 (4 vCPU, 16 GB RAM)**: ~20–25+ simultaneous calls

1. Point your domain's DNS **A record** (e.g. `voice.mymane.in`) to your VPS IP and open ports **`22`, `80`, `443`** in UFW.
2. Clone the repository and configure `.env`:
   ```bash
   git clone https://github.com/PradeepSomannavar/mymane-voice.git
   cd mymane-voice
   cp .env.prod.example .env
   nano .env
   ```
3. Build and launch all 5 containers (`caddy`, `api`, `agent`, `livekit`, `postgres`):
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   docker compose -f docker-compose.prod.yml exec api alembic -c packages/database/alembic.ini upgrade head
   ```
4. In **Plivo Console**, set your application's Answer URL to:
   - **Answer URL**: `https://voice.mymane.in/api/telephony/plivo/answer`
   - **Fallback URL**: `https://voice.mymane.in/api/telephony/plivo/answer?failover=1`

---

## Local Development

Prerequisites: **Python 3.12** (`uv`), **Node 22+** (`pnpm`), and **Docker** (for PostgreSQL).

1. Copy `.env.example` to `.env` and fill in `SARVAM_API_KEY`, `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, and `DATABASE_URL`.
2. Start local PostgreSQL:
   ```bash
   docker compose up -d postgres
   ```
3. Start the API, LiveKit server, dashboard, and voice agent:
   ```bash
   python scripts/playground.py --serve --agent --port 5173
   ```
4. Open the dashboard at `http://127.0.0.1:5173`.

---

## Checks & Tests

```bash
# Full local verification (ruff, mypy, pytest, web lint/format/tsc/vitest/build, link & secret checks)
python scripts/check_local.py --review

# Backend tests
pytest -q

# Frontend checks & production bundle
pnpm --filter web check && pnpm --filter web build
```
