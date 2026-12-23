# M1 browser playground

## Try the samples

Run `python scripts/playground.py` from the repository root. Use [the playground](http://127.0.0.1:8000). Choose one of four sample scenarios for English, Hindi, Marathi or Kannada mixed with English. These are timed scripts with device speech synthesis. Available voices and pronunciation depend on the browser. Follow the transcript if a language has no installed voice. No microphone or provider account is required.

Sample latency is blank because no model ran. Sample sessions cost zero in provider charges. The last ten transcripts are kept in tab memory only. Refresh to clear them. Appearance is a browser preference until M2 adds employee accounts.

## Local audio check

On Windows x64 the launcher downloads the official LiveKit Server 1.14.1 release, verifies the pinned archive checksum and caches it under ignored `.local/`. Other platforms need the native livekit-server binary on PATH. The server listens on 127.0.0.1 only, using TCP 7880 and UDP 7882. A new key pair is shared with the API and optional voice worker through child process environments each run.

Select **Connections → Test local audio**. Two temporary browser participants publish generated tones, attach hidden muted `<audio>` sinks so Chromium decodes the stream, and verify both decoded inbound RTP samples and non-silent Web Audio waveforms on both sides. No device microphone, speaker output, cloud login, phone call or AI service is involved. If a check fails, the status reports the failing stage without exposing tokens or full WebSocket URLs. Keep Windows development use separate from production load tests because built-in CPU capacity monitoring is unavailable here.

## Live mic

Only use a dedicated test project, synthetic enquiries and a consenting tester. This local prototype has no staff authentication. Keep it on loopback and never expose it through a public tunnel. Configure spending limits on provider accounts. The browser ends trials after five minutes. This timer is not a provider billing cap.

1. Copy `.env.example` to `.env` at the repository root. Leave the three LiveKit entries empty for local mode. Configure SARVAM_API_KEY for speech. Never paste secrets into chat, frontend configuration or Git.
2. The default sarvam-105b-conversations model uses the same SARVAM_API_KEY as speech. For OpenAI set LLM_PROVIDER=openai and OPENAI_API_KEY, then unset LLM_MODEL to use gpt-4o-mini. For a compatible provider set LLM_PROVIDER to compatible and supply LLM_MODEL, LLM_BASE_URL and LLM_API_KEY. Use a trusted HTTPS endpoint. No provider has won the benchmark yet.
3. Stop the launcher and run `python scripts/playground.py --serve --agent` to start all three processes with matching local credentials. Stop them with Ctrl+C. Only use `--cloud` for a separately configured test project.
   If the Windows worker registers but times out joining the room, set the shell variable `MYMANE_MEDIA_IP` to the private IPv4 address of a host-only virtual adapter before starting. This opts into an additional UDP media candidate while signaling stays on loopback. Avoid LAN adapters. If port 8000 is occupied, add `--port 5173` and open http://127.0.0.1:5173.

4. Reload, open **Connections**, select **Live mic**, start a call and allow microphone access. Check the worker if the agent fails to join. Presence of settings only confirms values exist in `.env`; it does not prove the worker is running or providers are reachable. Stop the call after checking two-way audio.
5. Try a 2BHK in Tilakwadi with a monthly ceiling of ₹18,000 and repeat at ₹16,000. The synthetic lookup should return R1 at ₹17,500 and then no match. The agent cannot contact a human, place calls or book visits. Live audio and text reach configured services. Agent session capture is disabled. Review provider-side policies before using any real data.

## Language trial

Start in Kannada and give a budget in English. Expect Kannada until a direct request such as “Can you speak in English?”, “हिंदी में बात कीजिए”, “मराठीत बोला” or “ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡಿ”. Interrupt a reply with one of these requests and check the next reply retains the property details. Use a separate short command because combined requests and unfamiliar phrasing may go unrecognized. Each call starts fresh.

## Agent profile

[Ananya's JSON](../apps/agent/ananya.json) is trusted operator configuration. Keep credentials and caller data out. The [schema](../apps/agent/profile.py) checks the version, keys, ranges, ordered timers and all four prompt translations at worker startup. Provider availability and pronunciation still require a test call.

1. Copy the profile into an ignored local folder for a draft. Set the worker shell variable `MYMANE_AGENT_PROFILE` to its absolute path. Run `.venv/Scripts/python -m apps.agent.profile` on Windows or `.venv/bin/python -m apps.agent.profile` on Unix. Invalid settings block startup.
2. Restart the local playground with the same environment, use a synthetic enquiry, and check all four languages. Unset the override to go back to the checked-in profile. Running workers retain their loaded revision until restarted.
3. Review the JSON diff and test results on a feature branch. Publish through a reviewed merge and worker restart. For rollback, restore a known-good profile from Git in a new review and restart after validation. Keep tool permissions and inventory checks in code.

### Kannada delivery

The live greeting uses ಮೈ ಮನೆ ಟೀಮ್ ಇಂದ and speaks ಟೀಮ್ ಇಂದ as ಟೀಮಿಂದ. The profile's `kannada_style` guides Kannada turns. Text can reach the speech tokenizer before the next sentence finishes. Currency, decimal values and multiword pronunciations stay together.

The agent publishes a separate LiveKit office track. The worker boosts the quiet bundled clip by 18 dB before applying the profile's `office_volume` multiplier of 0.18. Set this to 0 to disable ambience. The clip differs from Samvaad's Quiet office. Check both tracks on headphones, particularly during pauses and interruptions. Sample calls use browser speech synthesis and omit the live mix.

### What to listen for

- Chaitra Conversational uses Bulbul v4 Flash at 1.05× with pitch 0, loudness 1 and speech temperature 0.65. All four pace settings match. Caller cues still adapt wording. Use the API persona name from the installed Sarvam catalog, not a dashboard UUID.
- Try short answers, a long enquiry and an unfinished sentence. Endpoint delays range from 0.30 to 1.30 seconds. They do not include transcription or synthesis time.
- Interrupt mid-answer and try a quick acknowledgement during speech. Local voice detection and transcript filtering are heuristic. Background voices can still interrupt. Repeated cuts request shorter replies.
- Check the spoken form of ₹17,500, ₹1.25 Cr, a 2 BHK and a 30×40 plot. The speech filter leaves the original transcript and tool data intact. Review the nine locality spellings with native speakers.
- After a recognized Kannada goodbye or standalone Kannada staff handoff, wait silently for 25 seconds before ending. New speech cancels that close. Otherwise, after 6 and 12 seconds of cumulative silence expect check-ins. At 25 seconds expect a goodbye and a normal disconnect. Prompt playback adds time. A request to wait defers the first check to 60 seconds. Speaking cancels the pending schedule. The browser's five-minute cap still applies.
- The model stream can give brief localized progress prompts at 2 and 5 seconds before useful output, once each per turn. The current rental lookup is synchronous and local. A future remote search needs its own timeout and progress handling.

## Simulated actions

During a live microphone trial the transcript labels tool outcomes **Simulation**. The rental fixture excludes withdrawn R2. Seller asking prices are normalized to full rupees. Visit checks cannot reserve a slot. Explicit handover and callback requests create at most one in-memory marker per kind per call. The worker never dials, transfers, publishes a listing or writes to the CRM. Markers expire with the worker session. The browser keeps the display labels alongside the transcript in tab memory. See the [benchmark](model-benchmark.md) for the synthetic scripts and limitations.

## Measurement boundaries

The SDK reports response latency and model time to first token on completed assistant turns when available. Browser playback delay is not independently measured. Elapsed time starts at button press. INR estimates require all five optional rates and reported usage. The estimate adds elapsed room minutes, transcribed minutes, synthesized characters per thousand and model input and output tokens per million. Missing or delayed usage can understate cost. Excludes Plivo, taxes and provider rounding. Reconcile against invoices before comparing costs.

## Development and verification

- Rebuild and launch with `python scripts/playground.py` or use `--serve` for a previously built web app.
- For UI development, leave FastAPI on port 8000 and run `pnpm dev` in another terminal. Vite on 127.0.0.1 port 5173 proxies API requests.
- Backend checks use `uv run ruff check apps tests scripts/local_livekit.py scripts/playground.py`, `uv run ruff format --check apps tests scripts/local_livekit.py scripts/playground.py`, `uv run mypy apps --ignore-missing-imports` and `uv run pytest -q`.
- Run `pnpm --filter web check` and `pnpm build`. With the local API serving that build, run `pnpm --filter web e2e` using installed Chrome. Browser tests stub live configuration and microphone denial. They do not connect to paid providers.
- Follow the [benchmark](model-benchmark.md) and [phone matrix](india-trial.md) separately. No provider or carrier test is marked passed by simulated results.

## Listening for everyday Kannada

Use [MyMane listings](https://mymane.in/search-results/) and [local rental discussions](https://www.reddit.com/r/Belagavi/comments/1hjz2wt) for vocabulary only. Keep respectful spoken Kannada and follow the caller’s terminology. Check with local speakers before treating the wording as representative.

- Start with a rental, add Tilakwadi and 2 BHK, then lower the ceiling from ₹18,000 to ₹16,000 and ask about parking. Expect a new search, no active match and no invented parking details.
- Change a ₹70 lakh house to a plot. Verify the captured amount stays unchanged and listen for any incorrect readback. Ask for staff and check that the test limitation is clear.
- Ask about a lease without saying which side. Expect a clarification before any assumption about property type. Offer a shop, then ask for a callback. No call should be promised.
- Listen for repeated greetings, unnecessary questions after thanks and digits read incorrectly. Check that an explicit English switch still gives a fully English reply.

In Kannada, pause for unfinished phrases such as ನನ್ನ ಬಜೆಟ್… and give a short answer after a search. Check that a successful match does not trigger an unsolicited area or visit question. Let slow requests run for three seconds before the first processing cue.

### Kannada conversation check

Keep Chaitra at 1.05× and listen for the difference between a pause and a confirmation. Ask for a Tilakwadi 2 BHK rental without giving a price. After the budget question, say “ಹ್ಮ್, ಸರಿ” and then “ಇನ್ನೂ ಬಜೆಟ್ ಫಿಕ್ಸ್ ಮಾಡಿಲ್ಲ”. Expect one shorter question, then a pause with no search. Supply ₹18,000 and check that the first search returns the ₹17,500 trial match. Finish with thanks. Test an explicit language switch separately. The short-turn wording is guidance and does not truncate speech.

### Interruption and tone checks

Keep the same voice, pace and pitch across runs. Use synthetic browser audio only. Listen to both sides and compare the caller speech start with the agent's stop event.

- Interrupt the rental result with a lower budget. Listen for a single response to the new ceiling. The agent should drop the old quote and avoid announcing the search. If the caller is frustrated, listen for one brief apology.
- Interrupt the seller acknowledgement to request staff. Expect the trial transfer limitation, without restarting seller intake.
- Repeat without overlap. Check that a complete result still includes its price, and that a short acknowledgement does not change the language.

Direct opening questions cover simple trial rental and seller phrases. Compound requests still use the language model. On recovery, the worker holds up to 128 model chunks to distinguish narration from a tool call. This can delay a free-form answer. Audio and transcripts stay out of Git.

### Spoken Kannada vocabulary

Keep Kannada sentence structure and follow the caller’s terms for everyday property concepts. A borrowed noun is not a language change. The paired examples in the Kannada profile model short spoken replies. They are illustrative, not inventory or evidence of a single regional dialect.

- Ask for a flat without mentioning an area. Listen for one brief area question. Add a locality and check that the agent asks for BHK without rating the area.
- Contrast a buyer saying “ಸೈಟ್ ತಗೋಬೇಕು” with an owner saying “ಶಾಪ್ ಲೀಸ್‌ಗೆ ಕೊಡ್ಬೇಕು”. Check that the question fits the caller’s role.
- Try “ಲಿಫ್ಟ್ ಮತ್ತೆ ಕಾರ್ ಪಾರ್ಕಿಂಗ್ ಇದೆಯಾ?” and “deposit ಎಷ್ಟು?” The trial has no facility or fee data. Do not invent a price. Explicitly switch to English and repeat.
- Check “2BHKಗೆ” and “30×40 ಸೈಟ್” aloud. Keep literal room counts distinct from BHK. Review with local Kannada speakers before phone testing.

[MyMane property terms](https://mymane.in/search-results/) and a [Belagavi rental discussion](https://www.reddit.com/r/Belagavi/comments/1l8yfc4/moving_to_belagavi_with_a_family_running_a_tech/) informed the vocabulary. Neither source verifies spoken phrasing or trial availability.

### Noisy microphone checks

The live browser requests mono capture, echo cancellation and noise suppression with automatic gain off, including after unmute. Support depends on the browser and device. Reload the trial page after rebuilding. A quiet mic may need to be closer to the speaker.

Use synthetic steady fan noise and brief clicks during the greeting. Confirm no interruption, then interrupt a rental reply with a real correction. Inspect worker state changes and listen to the remote track. The speech detector requires 160 ms of sustained speech and retains 350 ms of preceding audio. The interruption threshold is 400 ms and the false-interruption timeout is 850 ms.

After about ten seconds of continuous speech detection, the trial shows a microphone warning. It clears on a pause. The worker never forces a caller to stop. Nearby speech can still trigger detection. Browser capture settings and synthetic tests cannot verify acoustic echo cancellation in a particular room.

### Local primary-speaker isolation

The worker can run Scicom `voice-isolator-cpu` (`agent` INT8, Apache-2.0, 10 ms look-ahead) upstream of both Silero VAD and Sarvam STT via LiveKit `AudioInputOptions`, leaving Dhvani's Chaitra output untouched.

1. Download and SHA-256-verify the pinned model files into ignored `.local/voice-isolator/` with `python scripts/voice_isolator_setup.py`.
2. Choose a mode with `MYMANE_VOICE_ISOLATOR_MODE`:
   - `voicebot` (default): holds a CC BY 4.0 decoy vector during the opening until the caller speaks, reducing greeting-time background leakage (see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)).
   - `agent`: standard agent mode without the opening decoy, useful if very soft early caller words get clipped.
   - `off`: bypasses local neural isolation and uses the original microphone path.
3. Each call owns isolated streaming and speaker-enrollment state in memory and clears it at disconnect. If model files are missing or fail verification, the worker logs a warning, bypasses isolation cleanly, and reports the bypass in the playground UI.
