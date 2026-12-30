# MyMane Voice

AI voice receptionist (**Dhvani**) and operations dashboard for [MyMane](https://www.mymane.in/) in **Belagavi**.

Dhvani answers inbound calls in **Kannada** (default), **Marathi**, **Hindi**, and **English**, collects property seeker requirements and owner listing details, records calls, extracts structured English call details and leads into PostgreSQL, and hands off to the MyMane team for callbacks and site visits.

## Stack

- **Telephony**: Plivo Bidirectional Audio Streams (`apps/api/plivo_stream.py`) → LiveKit WebRTC
- **Voice AI (`apps/agent`)**: LiveKit Agents + Silero VAD + Voice Isolation (`voicebot`) + Sarvam `saaras:v4` (codemix STT) + Sarvam `sarvam-105b-conversations` (LLM) + Sarvam `bulbul:v4-flash` (TTS)
- **Backend API (`apps/api`)**: FastAPI + PostgreSQL (call history, recordings, leads, extracted details)
- **Dashboard (`apps/web`)**: React + TypeScript + Vite

## Local Setup

Prerequisites: Python 3.12 (`uv`), Node 24 (`pnpm`), and Docker (for PostgreSQL).

1. Copy `.env.example` to `.env` and set your credentials (`SARVAM_API_KEY`, `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `DATABASE_URL`).
2. Start PostgreSQL:
   ```bash
   docker compose up -d postgres
   ```
3. Start the local API, LiveKit server, dashboard, and voice agent:
   ```bash
   python scripts/playground.py --serve --agent --port 5173
   ```
4. Open the dashboard at `http://127.0.0.1:5173`.

## Checks & Tests

- Full local verification (Python lint/format/mypy/pytest, web lint/format/tsc/vitest/build, link & secret checks):
  ```bash
  python scripts/check_local.py --review
  ```
- Python tests only:
  ```bash
  pytest -q
  ```
- Frontend build:
  ```bash
  pnpm --filter web build
  ```
