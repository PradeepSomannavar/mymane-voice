"""Launch the native LiveKit SFU for local development with per-run credentials."""

import hashlib
import ipaddress
import json
import os
import secrets
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

VERSION = "1.14.1"
ASSET = f"livekit_{VERSION}_windows_amd64.zip"
SHA256 = "e97e314cde8907ed0a99aebca43f569f9e1ddb0a04e995c37bd04c4acf202734"


def binary():
    if os.name != "nt":
        installed = shutil.which("livekit-server")
        if installed:
            return installed
        raise SystemExit("Install livekit-server on PATH for this platform.")
    folder = Path(".local") / VERSION
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / ASSET
    if not archive.exists():
        url = f"https://github.com/livekit/livekit/releases/download/v{VERSION}/{ASSET}"
        data = urllib.request.urlopen(url, timeout=90).read()
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise SystemExit("Unexpected LiveKit archive checksum.")
        archive.write_bytes(data)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("Cached LiveKit archive checksum mismatch.")
    with zipfile.ZipFile(archive) as z:
        for name in ("livekit-server.exe", "LICENSE"):
            path = folder / name
            contents = z.read(name)
            if not path.exists() or path.read_bytes() != contents:
                path.write_bytes(contents)
    return str((folder / "livekit-server.exe").resolve())


def media_ips(address):
    if not address:
        return {"node_ip": "127.0.0.1", "ips": {"includes": ["127.0.0.1/32"]}}
    ip = ipaddress.IPv4Address(address)
    if not any(
        ip in ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Use the private IPv4 address of a local virtual adapter")
    return {"ips": {"includes": ["127.0.0.1/32", f"{ip}/32"]}}


def start(env):
    exe = binary()
    key = "trial" + secrets.token_hex(6)
    secret = secrets.token_hex(32)
    settings = {
        "port": 7880,
        "bind_addresses": ["127.0.0.1"],
        "rtc": {
            **media_ips(env.get("MYMANE_MEDIA_IP")),
            "use_external_ip": False,
            "enable_loopback_candidate": True,
            "tcp_port": 0,
            "udp_port": 7882,
        },
        "keys": {key: secret},
        "logging": {"level": "warn"},
    }
    env.update(
        LIVEKIT_URL="ws://127.0.0.1:7880",
        LIVEKIT_API_KEY=key,
        LIVEKIT_API_SECRET=secret,
        MYMANE_LOCAL="1",
        INR_ROOM_MIN="0",
    )
    return subprocess.Popen([exe], env={**os.environ, "LIVEKIT_CONFIG": json.dumps(settings)})
