# MyMane Voice

An internal voice receptionist and operations dashboard for [MyMane](https://www.mymane.in/) in Belagavi. Customers call about buying, selling, renting or leasing property. The assistant searches verified inventory and brings in an employee when needed. Humans make all outbound customer calls.

**M1 · Local browser playground.** Run LiveKit on this computer. Choose **Connections → Test local audio** to verify two-way WebRTC with generated tones. This check needs no microphone, card or cloud account. Live AI conversations still require speech and model credentials.

## Start locally

From the repository root on Windows with Python 3.12, uv, Node 24 and pnpm 9 installed, run `python scripts/playground.py`. Open [the local playground](http://127.0.0.1:8000) and click **Play sample call**. Press Ctrl+C in the server terminal to stop it. The first setup downloads locked dependencies. Use `python scripts/playground.py --serve` to restart an existing build.

See [setup, live mode and tests](docs/playground.md). The browser trial runs without Docker. Keep the unauthenticated API on loopback.

| Start here | What it answers |
| --- | --- |
| [Product decisions](docs/decisions.md) | What did we agree to and what stays open? |
| [Delivery plan](docs/plan.md) | What do we build first and how do we know it works? |
| [Architecture](docs/architecture.md) | Where do audio, data and control flow? |
| [India integration test](docs/india-trial.md) | What must be demonstrated before committing to production architecture? |
| [Coding agent instructions](AGENTS.md) | How should a contributor make changes? |

For a coding tool that does not automatically read AGENTS.md, start with this instruction.

> Read AGENTS.md and the linked plan. Identify the active milestone and its acceptance checks before editing. Stay within the requested task.

Keep the current milestone in the delivery plan. Update decisions and diagrams in the same change when the design evolves.
