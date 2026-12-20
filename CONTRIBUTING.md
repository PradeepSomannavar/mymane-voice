# Contributing to MyMane Voice

1. Branch from current `main` for a single change. Use a descriptive branch such as `feat/browser-room`. Use Conventional Commits for commits and PR titles, e.g. `feat(web): show microphone status`.
2. Follow [AGENTS.md](AGENTS.md). Update affected docs. Run `python scripts/check_docs.py` and `git diff --cached --check` after staging. Review the staged diff for secrets and customer data.
3. Open a pull request with scope, evidence, limitations and risks. Review the diff and resolve comments. Merge only after checks pass. Keep the repo private. Until branch protection is available, contributors must follow this rule themselves.

## Checks

GitHub Actions checks local Markdown links, whitespace and Git history for potential secrets on pull requests and pushes to main. Dependabot checks GitHub Actions weekly. Review pinned tool versions and checksums on updates.

Add application checks with the first runnable code for each path. Run Python lint, formatting, type checks and pytest for affected Python modules. Run frontend lint, formatting, TypeScript checks, Vitest and a Vite build for web changes. Exercise affected browser journeys with Playwright. Include downstream consumers of shared packages and lockfiles. Keep the overall check running even if all app jobs are skipped.

Use synthetic fixtures in CI. Real provider calls belong in the separate [India trial](docs/india-trial.md).
