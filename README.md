# MyMane Voice

An internal voice receptionist (**Dhvani**) and operations dashboard for [MyMane](https://www.mymane.in/) in **Belagavi**. Customers call about buying, selling, renting, or leasing property in Belagavi across Kannada, Marathi, Hindi, and English. Dhvani collects requirements and listing details, saves structured call records and leads to PostgreSQL, and hands off to the MyMane team for callbacks and site visits. Humans make all outbound customer calls.

## Start locally

From the repository root on Windows with Python 3.12, uv, Node 24, and pnpm 9 installed:

1. Copy `.env.example` to `.env` and fill in your credentials (`SARVAM_API_KEY`, `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN`, `DATABASE_URL`).
2. Start the local server and voice agent: `python scripts/playground.py --serve --agent --port 5173`
3. Open [the local dashboard](http://127.0.0.1:5173).

See [AGENTS.md](AGENTS.md) for coding conventions and local verification checks.
