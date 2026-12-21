"""Check relative links and simple heading anchors in tracked Markdown."""

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit


def anchors(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^#+ ", line):
            title = re.sub(r"[^\w -]", "", line.lstrip("# ").lower())
            yield title.replace(" ", "-")


def main(root=None):
    root = root or Path.cwd()
    files = subprocess.check_output(["git", "ls-files", "-z", "*.md"]).decode()
    errors = []
    count = 0
    for name in filter(None, files.split("\0")):
        source = root / name
        for raw in re.findall(r"\]\(([^)]+)\)", source.read_text(encoding="utf-8")):
            link = urlsplit(raw)
            if link.scheme or link.netloc:
                continue
            count += 1
            path = source.parent / unquote(link.path) if link.path else source
            if not path.resolve().is_relative_to(root) or not path.exists():
                errors.append(f"{source} links to missing or external path {raw}")
            elif link.fragment and unquote(link.fragment) not in anchors(path):
                errors.append(f"{source} links to missing heading {raw}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {count} local links")


if __name__ == "__main__":
    main()
