"""Build or restart the loopback-only browser trial."""

import argparse
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import local_livekit


def wait_for_livekit(process, url="http://127.0.0.1:7880/", timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit("LiveKit failed to start. Check ports 7880 and 7882.")
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.2)
    raise SystemExit("LiveKit did not become ready on 127.0.0.1:7880.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--serve", action="store_true", help="Reuse the installed environment and web build"
    )
    parser.add_argument(
        "--agent", action="store_true", help="Also run the external AI provider worker"
    )
    parser.add_argument(
        "--cloud", action="store_true", help="Use an explicitly configured LiveKit Cloud project"
    )
    parser.add_argument("--port", type=int, choices=(8000, 5173), default=8000)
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
    env = dict(os.environ, MYMANE_LOCAL="0")
    children = []
    try:
        if not args.cloud:
            livekit_proc = local_livekit.start(env)
            children.append(livekit_proc)
            wait_for_livekit(livekit_proc)
        if args.agent:
            children.append(
                subprocess.Popen([str(python), "-m", "apps.agent.main", "start"], env=env)
            )
        children.append(
            subprocess.Popen(
                [
                    str(python),
                    "-m",
                    "uvicorn",
                    "apps.api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.port),
                    "--no-access-log",
                ],
                env=env,
            )
        )
        while all(proc.poll() is None for proc in children):
            time.sleep(0.5)
        raise SystemExit(next(proc.returncode for proc in children if proc.returncode is not None))
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(children):
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    main()
