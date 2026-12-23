"""Download or verify the pinned Scicom voice-isolator-cpu INT8 model outside Git."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVISION = "e5799ee4a33539658cc349a6d1b063694e382e87"
REPO_BASE = f"https://huggingface.co/Scicom-intl/voice-isolator-cpu/resolve/{REVISION}"
DEFAULT_DIR = ROOT / ".local" / "voice-isolator" / REVISION

# Mapping: local relative path -> (remote repo path, pinned SHA-256)
FILES: dict[str, tuple[str, str]] = {
    "config.json": (
        "models/agent/int8/config.json",
        "e3510077fd3898a3974b29daa0abd037e7b10749400360297ccbf8762e5f803f",
    ),
    "step.onnx": (
        "models/agent/int8/step.onnx",
        "c5c820d8ae51474adca5bbee32e0a6a3f567987af5e0d2f7a4a88125e534d02c",
    ),
    "enroll.onnx": (
        "models/agent/int8/enroll.onnx",
        "221dfa6d435d7ec996013a5f3110c6c8e9f59e02bbb7d6831331b36c4ded6029",
    ),
    "LICENSE": (
        "LICENSE",
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    ),
    "resources/voicebot_decoy.npy": (
        "voice_isolator/resources/voicebot_decoy.npy",
        "ad02386dd88d7a92276b5be23237ecd67c746a9dd1b10c7faaa75622383b1b7b",
    ),
    "resources/LICENSE.voicebot_decoy": (
        "voice_isolator/resources/LICENSE.voicebot_decoy",
        "01b1b8b7d9c9a756f08f836cdd0a57df0e6eca5141a6b132ae30f54337278635",
    ),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(target_dir: Path) -> bool:
    for rel, (_, expected) in FILES.items():
        path = target_dir / rel
        if not path.is_file() or sha256_file(path) != expected:
            return False
    return True


def install(target_dir: Path, from_dir: Path | None = None) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    for rel, (remote_rel, expected) in FILES.items():
        dest = target_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and sha256_file(dest) == expected:
            continue
        if from_dir is not None:
            source = from_dir / rel
            if not source.is_file():
                raise SystemExit(f"Missing local source file: {source}")
            if sha256_file(source) != expected:
                raise SystemExit(f"Checksum mismatch for local file: {source}")
            shutil.copy2(source, dest)
        else:
            url = f"{REPO_BASE}/{remote_rel}"
            tmp = dest.with_suffix(dest.suffix + ".tmp")
            with urllib.request.urlopen(url, timeout=180) as response, tmp.open("wb") as out:
                shutil.copyfileobj(response, out)
            if sha256_file(tmp) != expected:
                tmp.unlink(missing_ok=True)
                raise SystemExit(f"Checksum mismatch for downloaded file: {rel}")
            tmp.replace(dest)
        if sha256_file(dest) != expected:
            raise SystemExit(f"Verification failed after installing {rel}")
    return target_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="Target model directory")
    parser.add_argument(
        "--from-dir",
        type=Path,
        default=None,
        help="Optional local directory to copy pinned files from instead of downloading",
    )
    parser.add_argument("--verify-only", action="store_true", help="Only verify cached files")
    args = parser.parse_args()
    if args.verify_only:
        if not verify(args.dir):
            raise SystemExit(f"Model directory incomplete or corrupted: {args.dir}")
        print(f"Verified Scicom voice-isolator-cpu ({REVISION[:8]}) in {args.dir}")
        return
    installed = install(args.dir, args.from_dir)
    print(f"Installed and verified Scicom voice-isolator-cpu ({REVISION[:8]}) in {installed}")


if __name__ == "__main__":
    main()
