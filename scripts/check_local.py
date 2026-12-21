"""Run local checks against the Git index, including partially staged files."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import check_docs


def run(*args):
    result = subprocess.run(args, check=False)
    if result.returncode:
        raise SystemExit(result.returncode)


def tool(name):
    local = Path(".git/tools") / (name + ".exe" if os.name == "nt" else name)
    if local.is_file():
        return str(local.resolve())
    if executable := shutil.which(name):
        return executable
    raise SystemExit(f"Missing {name}. See CONTRIBUTING.md for setup.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--review", action="store_true")
    review = parser.parse_args().review
    if review:
        if subprocess.check_output(["git", "status", "--porcelain"]):
            raise SystemExit("Review requires a clean checkout.")
        run("git", "diff", "--check", "origin/main...HEAD")
        run("git", "log", "-1", "--format=Reviewing %H")
    run("git", "diff", "--cached", "--check")
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        run("git", "checkout-index", "--all", f"--prefix={root.as_posix()}/")
        check_docs.main(root)
        workflows = root / ".github/workflows"
        files = sorted(workflows.glob("*.yml")) + sorted(workflows.glob("*.yaml"))
        if files:
            run(tool("actionlint"), *files)
    mode = [] if review else ["--pre-commit", "--staged"]
    run(tool("gitleaks"), "git", "--redact", "--no-banner", *mode, ".")
    if review:
        changed = subprocess.check_output(
            ["git", "diff", "--name-only", "origin/main...HEAD"], text=True
        ).splitlines()
        if any(p.startswith(("apps/web/", "packages/", "pnpm-", "package.json")) for p in changed):
            run(tool("pnpm"), "--filter", "web", "check")
            run(tool("pnpm"), "build")
        if any(
            p.startswith(
                (
                    "apps/api/",
                    "apps/agent/",
                    "packages/",
                    "tests/",
                    "apps/config.py",
                    "scripts/local_livekit.py",
                    "scripts/playground.py",
                    "pyproject.toml",
                    "uv.lock",
                )
            )
            for p in changed
        ):
            uv = tool("uv")
            targets = ["apps", "tests", "scripts/local_livekit.py", "scripts/playground.py"]
            run(uv, "run", "--locked", "ruff", "check", *targets)
            run(uv, "run", "--locked", "ruff", "format", "--check", *targets)
            run(uv, "run", "--locked", "mypy", "apps", "--ignore-missing-imports")
            run(uv, "run", "--locked", "pytest", "-q")
    print("Local checks passed.")


if __name__ == "__main__":
    main()
