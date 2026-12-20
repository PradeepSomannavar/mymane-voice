"""Build or restart the loopback-only browser trial."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--serve", action="store_true", help="Reuse the installed environment and web build"
    )
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    python = Path(".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    if not args.serve:
        uv, pnpm = shutil.which("uv"), shutil.which("pnpm")
        if not uv or not pnpm or not shutil.which("node"):
            raise SystemExit("Install uv, Node 24 and pnpm 9. See README.md.")
        subprocess.run([uv, "sync", "--locked", "--system-certs"], check=True)
        subprocess.run([pnpm, "install", "--frozen-lockfile", "--ignore-scripts"], check=True)
        subprocess.run([pnpm, "build"], check=True)
    if not python.exists() or not Path("apps/web/dist/index.html").exists():
        raise SystemExit("Run python scripts/playground.py first.")
    try:
        raise SystemExit(
            subprocess.call(
                [
                    str(python),
                    "-m",
                    "uvicorn",
                    "apps.api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                    "--no-access-log",
                ]
            )
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
