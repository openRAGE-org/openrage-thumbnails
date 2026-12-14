#!/usr/bin/env python3
"""Reads packs/<game>.json and prints it as shell variables for the workflows:
PACK_URL, PACK_SHA256, PACK_PICTURES and PACK_NOTES, safely quoted.

    python3 tools/describe.py packs/gta5.json --game gta5
"""

import argparse
import json
import re
import shlex
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file")
    parser.add_argument("--game", required=True)
    args = parser.parse_args()
    with open(args.file, encoding="utf-8") as f:
        pack = json.load(f)
    problems = []
    url = pack.get("url", "")
    sha = str(pack.get("sha256", "")).lower()
    pictures = pack.get("pictures")
    if not isinstance(url, str) or not url.startswith("https://"):
        problems.append("url must be an https:// link to the zip")
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        problems.append("sha256 must be the 64 hex digits of the zip's SHA-256")
    if not isinstance(pictures, int) or pictures <= 0:
        problems.append("pictures must be the number of pictures in the zip")
    unknown = set(pack) - {"url", "sha256", "pictures", "notes"}
    if unknown:
        problems.append(f"unknown keys: {', '.join(sorted(unknown))}")
    if problems:
        print(f"{args.file}: " + "; ".join(problems), file=sys.stderr)
        return 1
    for key, value in (("URL", url), ("SHA256", sha), ("PICTURES", str(pictures)), ("NOTES", str(pack.get("notes", "")))):
        print(f"PACK_{key}={shlex.quote(value)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
