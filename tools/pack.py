#!/usr/bin/env python3
"""Packs rendered preview pictures into a picture pack (one zip per game).

`openrage-gui --thumbs <folder>` renders the pictures losslessly as
<folder>/<game>/<category>/<name>.webp. This script writes them into
<game>.zip, stored without compression (WebP is compressed already) and in a
fixed order, so the same pictures always give the same file and hash.

    openrage-gui --thumbs /tmp/thumbs
    python3 tools/pack.py /tmp/thumbs --game gta5

With --quality the pictures are written again as lossy WebP first (about a
fifth of the size, no visible difference at 256 x 192); that needs Pillow
with WebP support. Without it they go in as they are.

The pack is checked with tools/check.py before it is written.
"""

import argparse
import hashlib
import io
import pathlib
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check  # noqa: E402

# A fixed date for every entry, so that the zip depends only on the pictures.
STAMP = (2020, 1, 1, 0, 0, 0)


def lossy(data: bytes, quality: int) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    with Image.open(io.BytesIO(data)) as image:
        image.save(out, "WEBP", quality=quality, method=6, alpha_quality=90)
    return out.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=pathlib.Path, help="folder written by openrage-gui --thumbs")
    parser.add_argument("--game", required=True, help="game key, e.g. gta5")
    parser.add_argument("--quality", type=int, help="write the pictures again as lossy WebP of this quality (e.g. 85)")
    parser.add_argument("-o", "--output", type=pathlib.Path, help="the zip to write (default: <game>.zip)")
    args = parser.parse_args()
    root = args.source / args.game
    pictures = sorted(p for p in root.rglob("*.webp") if p.is_file())
    if not pictures:
        print(f"no .webp pictures below {root}", file=sys.stderr)
        return 1
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as zf:
        for picture in pictures:
            name = picture.relative_to(args.source).as_posix().lower()
            data = picture.read_bytes()
            if args.quality is not None:
                data = lossy(data, args.quality)
            info = zipfile.ZipInfo(name, STAMP)
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    data = buffer.getvalue()
    try:
        count = check.check(data, args.game)
    except check.Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    output = args.output or pathlib.Path(f"{args.game}.zip")
    output.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    print(f"{output}: {count} pictures, {len(data)} bytes")
    print(f"sha256 {digest}")
    print()
    print(f"For packs/{args.game}.json, once the file is uploaded:")
    print("{")
    print('  "url": "https://…/' + output.name + '",')
    print(f'  "sha256": "{digest}",')
    print(f'  "pictures": {count}')
    print("}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
