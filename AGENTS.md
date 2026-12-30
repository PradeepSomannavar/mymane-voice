# Working on MyMane Voice

- Use feature branches and pull requests. Follow Conventional Commits. Review the diff and require passing local checks before merging.
- Follow the latest explicit owner decision. Keep secrets, phone numbers, recordings, transcripts, and raw provider traces out of Git and logs.
- Only humans initiate outbound customer calls. Verify identity before recalling history.
- Enforce access and business rules server-side. Keep provider code behind adapters. Make event processing safe to retry.
- Keep apps (`apps/agent`, `apps/api`, `apps/web`) cleanly separated and independently deployable.
- For Python changes, use uv, pytest, and Ruff. Check affected clients when API or event schemas change.
- For frontend changes, follow [dashboard design](.agents/skills/mymane-dashboard-design/SKILL.md), use pnpm, and test with Vitest or Playwright.
- For telephony changes read [voice trial](.agents/skills/mymane-voice-trial/SKILL.md). For AI and data changes read [property workflows](.agents/skills/mymane-property-workflows/SKILL.md).
- Keep changes focused. Test the success and failure paths affected. Distinguish simulations from real calls.
- Run `git diff --check` and review the staged diff for sensitive data before committing.
