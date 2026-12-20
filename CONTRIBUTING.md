# Contributing to MyMane Voice

1. Branch from current `main` for a single change. Use a descriptive branch such as `feat/browser-room`. Use Conventional Commits for commits and PR titles, e.g. `feat(web): show microphone status`.
2. Follow [AGENTS.md](AGENTS.md). Update affected docs. Review the staged diff for secrets and customer data. Run the local checks below.
3. Open a pull request with scope, evidence, limitations and risks. Review the diff and resolve comments. Merge only after checks pass. Keep the repo private. Until branch protection is available, contributors must follow this rule themselves.

## Checks

Local checks are the current merge requirement. GitHub Actions is manual-only until hosted runners are available. Dependabot checks action versions weekly.

For a new clone, install Python 3.10+, Gitleaks 8.30.1 and actionlint 1.7.12. Put the scanners on PATH or in `.git/tools`. Review the hook before enabling it with `git config --local core.hooksPath .githooks`. Preserve any existing custom hooks.

- Before committing, the hook runs `python scripts/check_local.py` on the staged snapshot. It checks whitespace, Markdown links, workflow syntax and staged secrets.
- Before merging, run `python scripts/check_local.py --review` from a clean checkout of the PR head after fetching `origin/main`. This also checks the branch diff and scans Git history. Record results and the reviewed commit in the PR. Repeat after changes.

Add application checks with the first runnable code for each path. Run Python lint, formatting, type checks and pytest for affected Python modules. Run frontend lint, formatting, TypeScript checks, Vitest and a Vite build for web changes. Exercise affected browser journeys with Playwright. Include downstream consumers of shared packages and lockfiles. Keep the overall check running even if all app jobs are skipped.

Use synthetic fixtures in CI. Real provider calls belong in the separate [India trial](docs/india-trial.md).
