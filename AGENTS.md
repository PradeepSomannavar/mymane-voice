# Working on MyMane Voice

- Use [feature branches and pull requests](CONTRIBUTING.md). Follow Conventional Commits. Review the diff and require passing local checks before merging.
- Read [the plan](docs/plan.md) first. Match the task to the active milestone, [decisions](docs/decisions.md) and relevant [architecture](docs/architecture.md) boundary. Later features stay in the backlog.
- Follow the latest explicit owner decision. Record changes with rationale. If a material choice remains unresolved, ask one question with a recommendation and why.
- Keep the first trial isolated from MyMane production. Use synthetic data. Keep secrets, phone numbers, recordings, transcripts and raw provider traces out of Git and logs.
- Only humans initiate outbound customer calls. Verify identity before recalling history. Use verified inventory for facts and require confirmed availability for bookings.
- Enforce access and business rules server-side. Keep provider code behind adapters. Make event processing safe to retry.
- Follow the [repository layout](docs/architecture.md#repository-layout). Keep apps independently deployable and avoid importing another app's internals.
- For [Python changes](docs/architecture.md#python-backend), use uv, pytest and Ruff. Check affected clients when API or event schemas change.
- For [frontend changes](docs/architecture.md#react-frontend), follow [dashboard design](.agents/skills/mymane-dashboard-design/SKILL.md), use pnpm and test with Vitest or Playwright. Keep M1 focused on the browser trial.
- For telephony changes read [voice trial](.agents/skills/mymane-voice-trial/SKILL.md). For AI and data changes read [property workflows](.agents/skills/mymane-property-workflows/SKILL.md).
- Keep changes focused. Test the success and failure paths affected. Report commands, results, skipped checks and remaining risks. Distinguish simulations from real calls.
- Update affected docs with the change. Run `git diff --check` and review the staged diff for sensitive data before committing.
