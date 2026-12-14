#!/usr/bin/env python3
"""Checks a picture pack before it becomes a release.

A pack is a zip file that holds only the preview pictures of one game:

    <game>/<category>/<name>.webp      (256 x 192 WebP)

    python3 tools/check.py gta5.zip --game gta5
    python3 tools/check.py https://example.org/gta5.zip --game gta5 --sha256 <hash>

With a URL the file is downloaded first. With --sha256 its hash must match.
Prints the number of pictures, the size and the SHA-256. Only the standard
library is used, so this runs anywhere Python 3.9+ does.
"""

import argparse
import hashlib
import io
import re
import struct
import sys
import urllib.request
import zipfile

CATEGORIES = ("vehicles", "weapons", "peds", "props")
SIZE = (256, 192)
MAX_PACK = 1 << 30
MAX_PICTURE = 4 << 20
NAME = re.compile(r"^[a-z0-9_\-]+(\.[a-z0-9_\-]+)*\.webp$")


class Bad(Exception):
    pass


def webp_size(data: bytes):
    """Width and height of a WebP picture, or None if it is not one."""
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            return None
        w, h = struct.unpack_from("<HH", data, 26)
        return w & 0x3FFF, h & 0x3FFF
    if chunk == b"VP8L":
        if data[20] != 0x2F:
            return None
        bits = struct.unpack_from("<I", data, 21)[0]
        return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF)
    if chunk == b"VP8X":
        w = int.from_bytes(data[24:27], "little") + 1
        h = int.from_bytes(data[27:30], "little") + 1
        return w, h
    return None


def check(data: bytes, game: str) -> int:
    """Raises Bad if the pack is not acceptable; returns the number of pictures."""
    if len(data) > MAX_PACK:
        raise Bad(f"the pack is larger than {MAX_PACK} bytes")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise Bad(f"not a zip file: {e}") from e
    count = 0
    seen = set()
    problems = []
    for info in zf.infolist():
        name = info.filename
        if info.is_dir():
            if name.rstrip("/") not in {game} | {f"{game}/{c}" for c in CATEGORIES}:
                problems.append(f"unexpected folder {name!r}")
            continue
        parts = name.split("/")
        if len(parts) != 3 or parts[0] != game or parts[1] not in CATEGORIES or not NAME.match(parts[2]):
            problems.append(f"{name!r} is not <{game}>/<{'|'.join(CATEGORIES)}>/<lower-case name>.webp")
            continue
        if name in seen:
            problems.append(f"{name!r} is in the pack twice")
            continue
        seen.add(name)
        if info.file_size > MAX_PICTURE:
            problems.append(f"{name!r} is too large ({info.file_size} bytes)")
            continue
        size = webp_size(zf.read(info))
        if size is None:
            problems.append(f"{name!r} is not a WebP picture")
        elif size != SIZE:
            problems.append(f"{name!r} is {size[0]} x {size[1]}, not {SIZE[0]} x {SIZE[1]}")
        count += 1
    if problems:
        shown = "\n  ".join(problems[:50])
        more = f"\n  … and {len(problems) - 50} more" if len(problems) > 50 else ""
        raise Bad(f"{len(problems)} problem(s):\n  {shown}{more}")
    if count == 0:
        raise Bad(f"the pack holds no pictures of {game}")
    return count


def load(source: str) -> bytes:
    if source.startswith(("https://", "http://")):
        request = urllib.request.Request(source, headers={"User-Agent": "openrage-thumbnails-check"})
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read(MAX_PACK + 1)
    else:
        with open(source, "rb") as f:
            data = f.read(MAX_PACK + 1)
    if len(data) > MAX_PACK:
        raise Bad(f"the pack is larger than {MAX_PACK} bytes")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", help="zip file or https:// link to it")
    parser.add_argument("--game", required=True, help="game key, e.g. gta5")
    parser.add_argument("--sha256", help="the SHA-256 the file must have")
    args = parser.parse_args()
    try:
        data = load(args.source)
        digest = hashlib.sha256(data).hexdigest()
        if args.sha256 and digest != args.sha256.lower():
            raise Bad(f"SHA-256 is {digest}, expected {args.sha256}")
        count = check(data, args.game)
    except (Bad, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"ok: {count} pictures, {len(data)} bytes, sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
