# Architecture

**Design target, pending [India validation](india-trial.md).** One internal product uses four independently deployable applications in a single repository. Keep live audio independent of dashboard availability. M1 uses test fixtures where the diagram shows full product services.

## Repository layout

Create each path when it has working code. M1 starts with the voice agent, a minimal browser client and synthetic scenarios.

| Planned path | Responsibility |
| --- | --- |
| `apps/web` | Browser test client, then staff dashboard and employee audio controls |
| `apps/api` | Authentication, authorization, property tools, call control and verified event intake |
| `apps/agent` | Python LiveKit agent, speech pipeline, model adapters and real-time conversation |
| `apps/worker` | Background jobs for recording ingestion, summaries, usage and retention |
| `packages/contracts` | API and event schemas shared across languages |
| `packages/database` | PostgreSQL schema and migrations for API and worker |
| `packages/ui` | Reusable browser components |
| `infrastructure` | Deployment configuration for each application |
| `tests` | Cross-application scenarios and synthetic fixtures. Keep unit tests with their modules. |

Each app owns its entry point, runtime configuration and build. Share reusable code through packages. Communicate across app boundaries through APIs or events. Keep schema changes compatible with the previous deployment until consumers migrate. Test affected consumers when a shared package changes.

## Development environment

| Where | Components | When needed |
| --- | --- | --- |
| Developer machine | Vite via pnpm, FastAPI and the Python LiveKit agent via uv | M1 uses a minimal API for scoped room tokens and synthetic property data. Run background workers locally when jobs are introduced. |
| Docker Compose | PostgreSQL with a local development volume | M2 persistence. Add Redis only if a measured need emerges. |
| Local LiveKit | Native server bound to 127.0.0.1 with temporary credentials | Browser room diagnostics and optional AI conversations |
| External services | Sarvam speech APIs and the configured evaluation model | Live AI mode only. Revisit LiveKit hosting and Plivo India routing for the separate phone trial. |

Keep the browser benchmark runnable without Docker, Plivo or production credentials. Provide one documented set of start, stop and test commands as each component lands. Commit placeholder-only environment templates. Setup checks should identify missing tools and variable names without printing secret values.

## React frontend

Build `apps/web` with React, Vite and TypeScript using pnpm. For M1, use the LiveKit React SDK for a minimal browser client that can join a test room, show connection and microphone status, mute and disconnect. Obtain scoped tokens from the backend. Keep provider secrets out of the browser bundle.

Add these tools as their features enter scope.

| Area | Tools and responsibility |
| --- | --- |
| Dashboard | Tailwind CSS, shadcn/ui, Lucide icons and Motion for transitions |
| Navigation and data | TanStack Router for routes and TanStack Query for server data. Refresh affected queries on WebSocket events and reconnect. |
| Local interaction | Zustand for shared UI state. Keep call media state in LiveKit and avoid duplicating server records. |
| Forms and records | React Hook Form and Zod for input validation, TanStack Table for lists and Recharts for analytics |
| Later workflow editor | React Flow for visual editing once workflow execution is tested |
| Testing | Vitest for logic and components, Playwright for browser journeys including denied microphone access and disconnects |

## Employee sign-in

Only administrators can invite an employee or create a pending employee account. Both paths require activation. There is no public registration. An ordinary Google sign-in or password recovery request cannot provision an employee.

1. The administrator assigns the employee email, role and department. Optional email domain restrictions can narrow eligibility.
2. Send an expiring, single-use activation link to that address. Administrators can revoke or resend it. Resending invalidates the previous link.
3. The employee uses the link to set a password or sign in with a verified Google address matching the invitation. Activate the employee once and preserve the assigned permissions.
4. Record account changes and login activity. Support password recovery, deactivation and forced logout on all devices. Deactivation also invalidates pending invitations and active sessions.

M2 offers direct Google OpenID Connect and email/password. Both methods resolve to an internal employee ID. Roles, account status and audit history belong to that employee. An employee can use one method without configuring the other.

Approved linking rule (decision 52) — require an authenticated employee to confirm a second method before linking it. Never merge accounts solely because their email addresses match. Keep enrollment separate from sign-in.

## Python backend

- Exclude Supabase services and SDKs across the stack. Keep employee roles and permissions in dedicated PostgreSQL and enforce them in FastAPI independently of the sign-in method.
- FastAPI serves HTTP requests. Validate inputs and outputs with Pydantic and publish the OpenAPI schema for client generation. Define dashboard WebSocket event schemas separately in `packages/contracts`.
- Send authorized dashboard updates over WebSockets. Keep browser call audio on LiveKit WebRTC. The LiveKit Agents Python process handles speech and interruptions independently of the API and background worker.
- Use SQLAlchemy for PostgreSQL access in the API and worker. Maintain one Alembic migration history in `packages/database`. The agent uses API tools for business data.
- Manage Python dependencies with uv. Run pytest for behavior and Ruff for linting and formatting. Introduce the database and migration tooling when persistent data enters scope.

## 1 · System boundaries

```mermaid
flowchart TB
  caller["Caller in India"] <-->|Phone audio| carrier["Plivo India"]
  carrier <-->|Future India SIP trunk| room["LiveKit room per call"]
  staff["Employee browser · React and TypeScript"] <-->|WebRTC| room
  carrier <-->|Transfer leg| mobile["Employee mobile"]
  room <-->|Audio tracks| worker["Python LiveKit agent"]
  worker <-->|Speech recognition and synthesis| speech["Sarvam"]
  worker <-->|Minimal context and tool requests| adapter["LLM adapter"]
  adapter <-->|Streaming| model["One configured model per session"]
  staff -->|Authenticated HTTP requests| api["MyMane FastAPI backend"]
  api -->|WebSocket updates| staff
  api -->|Scoped join tokens and call control| room
  worker -->|Validated tool calls| api
  api --> db[("Dedicated PostgreSQL")]
  carrier -->|Call events| events["Verified event intake"]
  room -->|Room events| events
  events --> jobs["Post-call jobs"]
  jobs --> db
  source["Selected recorder"] -->|Private ingestion| jobs
  jobs --> store[("Private audio storage")]
  api -->|Authorized playback| store
```

- **Media.** Use India-specific SIP routing and verify actual media placement. Check speech, model, recording and storage processing separately. SIP configuration alone does not establish end-to-end residency.
- **Model selection.** Resolve the provider and model from server configuration at session start. Keep credentials server-side. Normalize streaming, cancellation, tool requests, errors and usage at the adapter boundary. Test changes on new sessions. No automatic provider switching.
- **Control.** The backend authenticates staff, checks access to the specific call and issues short-lived role-scoped credentials. A monitor cannot publish audio. A takeover changes the active speaker only after employee acceptance.
- **Business data.** The model proposes actions. Server tools validate inputs, caller verification, permissions and business rules. Property prices come from current structured listings. Document retrieval covers policy and FAQs. No direct model access to SQL, credentials or arbitrary destinations.
- **Recording.** Compare Plivo recording against LiveKit room recording during M1. Select one authoritative source after testing. Confirm audio coverage when participants leave the room. A direct transfer may end room visibility.

## 2 · Inbound call and warm handover

```mermaid
sequenceDiagram
    participant C as Caller
    participant R as Plivo and LiveKit
    participant A as AI receptionist
    participant B as Application
    participant H as Employee
    C->>R: Call test number
    R->>A: Dispatch to isolated room
    A->>C: Identify AI and explain recording
    A->>B: Apply recording preference before capture
    C->>A: Request a rental
    A->>B: Search verified active listings
    B-->>A: Matching IDs and facts
    A-->>C: Discuss verified options
    C->>A: Ask for a human
    A->>R: Place caller on hold
    R->>H: Invite authorized employee on private leg
    alt Employee available
        A->>H: Brief privately with relevant details
        H-->>R: Accept handover
        R->>R: Bridge employee and silence assistant
        H-->>C: Continue conversation
    else Busy or declined
        R-->>A: Resume caller audio
        A->>C: Offer employee callback
        opt Caller agrees
            A->>B: Create one staff task
        end
    end
    R-->>B: Reconcile leg outcomes and duration
```

Arrows show logical interactions. Caller audio travels over the media path in diagram 1. A private staff leg is a design requirement to test. Never play a briefing into the shared room. Browser takeover uses authorized room participation. Direct transfer skips the briefing. No path permits autonomous outbound calls to customers.

## 3 · Call record and retention

```mermaid
flowchart TB
  event["Verified event"] --> dedup{"Already handled?"}
  dedup -->|Yes| ack["Acknowledge"]
  dedup -->|No| ledger["Persist event and enqueue work"]
  ledger --> session["Call and linked legs"]
  session -->|When permitted| summary["Transcript and English summary"]
  session --> usage["Usage and estimated cost"]
  session --> check{"Recording expected?"}
  check -->|No| skip["Store capture decision"]
  check -->|Yes| ingest["Fetch and verify private audio"]
  ingest -->|Failed| retry["Bounded retry and alert"]
  ingest -->|Verified| audio["Authorized playback"]
  audio --> expiry["Expire at call end plus 90 days"]
  expiry --> audit["Verify deletion and audit outcome"]
```

Use one internal call ID across provider call legs, room identifiers and events. Deduplicate by source and event ID. Reconcile out-of-order delivery, including recording-ready before call-ended. Keep ingestion failures visible. Do not remove a source copy until the intended retained copy has been verified. Apply deletion policy across providers and backups.

**Proposed records** include staff and grants, customers and verification state, listings, knowledge sources, calls and legs, turns, recording metadata, leads, tasks, usage and audit events. Store private object keys in PostgreSQL and authorize each playback request. Apply separate consent and retention decisions to transcripts, summaries and customer memory.
