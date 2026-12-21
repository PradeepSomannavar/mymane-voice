# M1 browser playground

## Try the samples

Run `python scripts/playground.py` from the repository root. Use [the playground](http://127.0.0.1:8000). Choose one of four sample scenarios for English, Hindi, Marathi or Kannada mixed with English. These are timed scripts with device speech synthesis. Available voices and pronunciation depend on the browser. Follow the transcript if a language has no installed voice. No microphone or provider account is required.

Sample latency is blank because no model ran. Sample sessions cost zero in provider charges. The last ten transcripts are kept in tab memory only. Refresh to clear them. Appearance is a browser preference until M2 adds employee accounts.

## Live mic

Only use a dedicated test project, synthetic enquiries and a consenting tester. This local prototype has no staff authentication. Keep it on loopback and never expose it through a public tunnel. Configure spending limits on provider accounts. The browser ends trials after five minutes. This timer is not a provider billing cap.

1. Copy `.env.example` to `.env` at the repository root. Set LIVEKIT_URL to the test project's WebSocket URL and add its API key and secret. Configure SARVAM_API_KEY for speech. Never paste secrets into chat, frontend configuration or Git.
2. Choose one tool-capable LLM. The evaluation default uses OPENAI_API_KEY and gpt-4o-mini. For a compatible provider set LLM_PROVIDER to compatible and supply LLM_MODEL, LLM_BASE_URL and LLM_API_KEY. Use a trusted HTTPS endpoint. No provider has won the benchmark yet.
3. Stop and restart the API after changing settings. In a separate terminal at the repository root run `uv run --locked python -m apps.agent.main start`. Use a single worker for the dedicated trial. Stop it with Ctrl+C after testing.
4. Reload, open **Connections**, select **Live mic**, start a call and allow microphone access. Check the worker if the agent fails to join. Presence of settings does not prove provider connectivity. Stop the call after checking two-way audio.
5. Try a 2BHK in Tilakwadi with a monthly ceiling of ₹18,000 and repeat at ₹16,000. The synthetic lookup should return R1 at ₹17,500 and then no match. The agent cannot contact a human, place calls or book visits. Live audio and text reach configured services. Agent session capture is disabled. Review provider-side policies before using any real data.

## Measurement boundaries

The SDK reports response latency and model time to first token on completed assistant turns when available. Browser playback delay is not independently measured. Elapsed time starts at button press. INR estimates require all five optional rates and reported usage. The estimate adds elapsed room minutes, transcribed minutes, synthesized characters per thousand and model input and output tokens per million. Missing or delayed usage can understate cost. Excludes Plivo, taxes and provider rounding. Reconcile against invoices before comparing costs.

## Development and verification

- Rebuild and launch with `python scripts/playground.py` or use `--serve` for a previously built web app.
- For UI development, leave FastAPI on port 8000 and run `pnpm dev` in another terminal. Vite on 127.0.0.1 port 5173 proxies API requests.
- Backend checks use `uv run ruff check apps tests scripts/playground.py`, `uv run ruff format --check apps tests scripts/playground.py`, `uv run mypy apps --ignore-missing-imports` and `uv run pytest -q`.
- Run `pnpm --filter web check` and `pnpm build`. With the local API serving that build, run `pnpm --filter web e2e` using installed Chrome. Browser tests stub live configuration and microphone denial. They do not connect to paid providers.
- Follow the [benchmark](model-benchmark.md) and [phone matrix](india-trial.md) separately. No provider or carrier test is marked passed by simulated results.
