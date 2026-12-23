# Product decisions

These agreements describe the product direction. [Milestones](plan.md) determine when each capability ships. IDs follow the discovery conversation.

| ID | Agreement | Reason or limit |
| --- | --- | --- |
| 01 | Internal MyMane product with configurable branding, credentials and rules | Keep a future SaaS path open. Defer tenancy, subscriptions and billing. |
| 02 | Standalone dashboard, authentication and dedicated PostgreSQL | Existing website, CRM and Hostinger VPS stay untouched. Future integration uses authenticated APIs. |
| 03 | Property editor, CSV/Excel import and document knowledge base | Structured inventory governs prices and availability. Brochures, FAQs and policies provide background. |
| 04 | Help buyers, sellers, tenants and owners. Qualify leads, recommend listings and arrange visits | Humans negotiate, offer discounts, give legal assurances, take payments and close deals. Confirm a visit only against available slots. |
| 05 | Direct mobile transfer, private warm handoff and browser takeover with monitoring | Test each path independently. Keep context and handle unanswered transfers. |
| 06 | Kannada, Marathi, Hindi and English with automatic switching | Test mixed speech, Belagavi localities and Indian numbers. Preserve original transcripts and summarize in English. |
| 07 | Friendly local executive with helpful sales guidance | Disclose AI, ask one question at a time, allow interruption. Name, greeting, voice and tone are configurable. |
| 08 | Persistent, editable customer memory | Verify identity before revealing history. Track preferences, rejected listings, visits, ownership and follow-ups. Support correction and deletion. |
| 09 | Conversation intelligence | Start with playback, transcripts and summaries. Add synchronized search, notes, bookmarks, quality, sentiment, lead and accuracy review. Flag uncertain judgments for people. |
| 10 | Full operations dashboard | Live calls, history, customers, leads, properties, staff, analytics, settings and audit. Responsive UI with search, filters and light/dark themes. |
| 11 | One receptionist with specialized workflows | Preserve context when switching among sales, rentals, leasing, visits and support. |
| 12 | Hybrid agent studio | Prompts, tools, validation and conditions first. Visual editing, drafts, versions and rollback later. |
| 13 | Target 5–10 simultaneous calls initially | Measure before claiming capacity. Scale workers toward 50+ if demand and quotas warrant it. |
| 14 | Individual accounts and customizable role permissions | Owner, manager, sales and QA defaults. Separate playback, download, monitor and takeover rights. Audit sensitive actions. |
| 15 | Two-way WhatsApp after voice | Consent-based sharing first, then shared memory, inbox and human takeover. |
| 16 | All outbound customer calls are human-initiated and human-led | AI can create callback tasks. No automated customer dialer or voice campaigns. |
| 17 | Staff click-to-call from browser or mobile via Plivo | Subject to India support. AI may assist after the call with summaries and notes. |
| 18 | Configurable routing and fallback | Try assigned staff, relevant available team, then eligible backup. Consider language, locality, workload and hours. Offer a callback if unavailable. |
| 19 | Private recordings with verified ingestion and automated expiry | Default audio retention is 90 days from call end. Include provider copies and failed deletions in lifecycle tracking. |
| 20 | Testing and evaluation studio | Start with a browser playground. Add multilingual scenarios, trace inspection, scoring, version comparison and rollback. |
| 21 | Defer advanced failover | Provide errors, staff escalation and callback handling where possible. No backup-provider orchestration yet. |
| 22 | Deliver one usable end-to-end release | Prove the complete customer journey before expanding features. |
| 23 | Python LiveKit Agents, Plivo India and Sarvam STT/TTS | Run the India trial first. Revisit architecture if measured results expose a blocker. |
| 24 | LiveKit Cloud for the initial India trial | Minimize infrastructure work while testing call quality and routing. Verify plan eligibility and cost before provisioning. Reassess hosting after measurements. |
| 25 | Plivo account created, KYC pending at discovery | Readiness update only. Track current status in the [India trial](india-trial.md). |
| 26 | Configurable LLM providers with one active model per session | Compare candidates using the [same scenarios](model-benchmark.md). Keep Sarvam for speech. Automatic failover remains deferred under 21. |
| 27 | Modular monorepo with independently deployable applications | Keep contracts, code and documentation together. Create each [module](architecture.md#repository-layout) when its first implementation lands. |
| 28 | [Python backend](architecture.md#python-backend) with FastAPI, Pydantic, OpenAPI and WebSockets. PostgreSQL with SQLAlchemy and Alembic. Use uv, pytest and Ruff. | Keep the API, LiveKit agent and background worker in separate processes while sharing one language and toolchain. |
| 29 | [React frontend](architecture.md#react-frontend) with Vite, TypeScript and pnpm | The authenticated dashboard uses FastAPI for business operations and LiveKit for browser audio. Add supporting libraries as features ship. |
| 30 | Exclude Supabase from the entire application | Keep dedicated PostgreSQL and FastAPI authorization. |
| 31 | Offer direct Google OpenID Connect and email/password at the first dashboard release (M2) | Employees can use either supported method. FastAPI applies the same employee permissions to both. |
| 32 | [Invitation-only onboarding](architecture.md#employee-sign-in) with administrator-created accounts and no public registration | Administrators assign roles and departments. Employees activate their own access using either login method. |
| 33 | [Hybrid development environment](architecture.md#development-environment) | Run application processes locally, use Docker Compose for data services and connect to LiveKit Cloud and Sarvam. Production hosting remains open. |
| 34 | [Feature branches, reviewed pull requests and GitHub Actions](../CONTRIBUTING.md) | Check changes before merging. Enable required checks on main when supported by the private repository plan. |
| 35 | Run automated checks locally while hosted runners are unavailable | Keep PR review and use local results for merge decisions. Retain the hosted workflow for manual use when available. |
| 36 | [Dashboard design](../.agents/skills/mymane-dashboard-design/SKILL.md) combines a structured SaaS layout with live voice monitoring | Use thin borders in both themes. Keep call state, elapsed time and employee actions easy to find. |
| 37 | Use subtly rounded corners alongside 1px borders | Buttons and inputs use 4px, panels 6px and dialogs 8px in both themes. |
| 38 | Default to Light and offer Dark and System | Save each employee's selection. Follow device theme changes only when System is selected. |
| 39 | Build the foundation and browser voice playground together | Start with a minimal React client, FastAPI, LiveKit agent, Sarvam speech, configurable model, transcript and metrics. Leave the full dashboard and persistent employee accounts for M2. |
| 40 | Use local LiveKit for browser development | Supersedes the cloud default in 24 and 33 for this stage. Defer cloud signup and revisit India routing before phone tests. |
| 41 | Default to Sarvam Conversations for the browser trial | Reuse the speech key for the LLM and test tool calling with one provider. Keep production selection open. |
| 42 | Greet with “Namaskara! Welcome to MyMane.” and lock the first supported language per call | Only explicit requests change the reply and voice language. Mixed enquiries retain the current language and rental context. |
| 43 | Use a validated, Git-versioned [agent profile](playground.md#agent-profile) for M1 | Preview changes with synthetic calls and roll back by revision. Defer a PostgreSQL editor and tenant publishing to the dashboard milestone. |
| 44 | Give Ananya a warm local consultant style and adapt to caller cues | Tune delivery, turn timing, interruptions, acknowledgements, silence, pronunciation, empathy and progress prompts without adding a second inference service. |
| 45 | Open in Kannada and pronounce MyMane as ಮೈ ಮನೆ | Updates the greeting in 42. Kannada is the fallback before language detection. Keep first-turn detection and explicit switching. |
| 46 | Match Samvaad Chaitra Conversational with Bulbul v4 Flash at 1.05× | Keep the same speed for every turn and retain adaptive wording. Preserve explicit language switching and the MyMane silence rules. |
| 47 | Keep the Kannada opening short and invite the caller to speak | Remove the assistant title from the greeting. Keep Ananya’s identity and answer questions about AI honestly. |
| 48 | Introduce Dhvani from the MyMane team in Kannada | Supersedes the wording in 47. Spell the spoken brand ಮೈ ಮನೆ and use Dhvani throughout the playground. |
| 49 | Match the Kannada trial opening to the Samvaad reference | Use ಟೀಮ್ ಇಂದ with connected pronunciation, polite everyday Kannada and earlier streaming. Add LiveKit office ambience at 18% with a separate volume control. Retain the explicit language lock and Chaitra at 1.05×. |
| 50 | Use everyday Kannada throughout the [trial](playground.md) | Mirror familiar property terms like BHK in Kannada sentences without changing the language lock. Ask only for missing facts, handle corrections and explain trial limits plainly. Never infer bedrooms from total rooms. |
| 51 | Tune Kannada conversation before the carrier trial | Preserve Chaitra at 1.05× and the explicit language lock. Allow thinking pauses, avoid repeated budget prompts and stop intake when the caller declines. Evaluate [browser replays](playground.md) with local listeners before beginning Plivo work. |
| 52 | Require explicit authenticated confirmation before linking a second employee login method | Never auto-merge Google and email/password accounts solely because their email addresses match. Keep enrollment separate from sign-in in [M2 onboarding](architecture.md#employee-sign-in). |

## Pending choices

- Confirm Plivo region, KYC completion, number availability, LiveKit region options and test budget.
- Select the production LLM based on multilingual accuracy, tool reliability, latency, processing location and cost. Sarvam speech is agreed separately.
- S3 Mumbai remains a storage candidate. Application and worker hosting, job queue, recording source and WhatsApp provider remain open. Add Redis only for a measured need.
- Confirm disclosure, consent and refusal handling, verification method, recording permissions, transcript and summary retention, backup expiry and provider deletion before real customer use. Only audio has an agreed 90-day default.
- Confirm production voice, office hours, staff destinations and inventory freshness rules. Ananya is a suggested persona.

When revising a decision, retain its ID, explain the change and link the updated plan or review.
