# OpenRAGE picture packs

Preview pictures for the asset explorer of [OpenRAGE](https://github.com/Two-Play/openRAGE),
one pack per game.

OpenRAGE does not ship these pictures inside the program any more. The first time
you open the asset explorer for a game, it asks whether it may download that
game's pack from the releases of this repository. If you agree, it keeps the
pack up to date by itself. If you decline, nothing is downloaded, and
OpenRAGE can still render the pictures on your computer ("Make missing pictures").

The pictures themselves are not in git. Each release holds:

| File | What it is |
|---|---|
| `<game>.zip` | the pictures, `<game>/<category>/<name>.webp`, 256 × 192, stored without compression |
| `SHA256SUMS.txt` | the SHA-256 of the zip; OpenRAGE refuses a pack that does not match |

Releases are tagged `<game>-<date>`, e.g. `gta5-2026.12.14`. OpenRAGE uses the
newest release of a game that is neither a draft nor a pre-release.

## What is in this repository

| Path | Purpose |
|---|---|
| `packs/<game>.json` | only for packs sent as a pull request: where the zip can be downloaded, its SHA-256 and picture count |
| `tools/studio.py` | draws, packs and publishes: a window, or commands for the terminal |
| `tools/pack.py` | builds a pack from the pictures `openrage-gui --thumbs` rendered |
| `tools/check.py` | checks a pack: only 256 × 192 WebP pictures at the right paths |
| `tools/describe.py` | reads a `packs/<game>.json` for the workflows |
| `.github/workflows/check.yml` | checks every pack a pull request changes |
| `.github/workflows/release.yml` | publishes a pack as a release (started by hand) |

## Games

| Key | Game | Categories |
|---|---|---|
| `gta5` | Grand Theft Auto V (Legacy and Enhanced) | vehicles, weapons, peds |

Props are left out: there are too many of them. OpenRAGE renders their
pictures on the user's computer.

## Making and publishing a pack (maintainers)

```bash
python3 tools/studio.py
```

opens a window with the three steps as buttons: draw the pictures with OpenRAGE,
make the pack, publish the release. The same from a terminal:

```bash
python3 tools/studio.py status            # what is there, what is published
python3 tools/studio.py render            # draw what is missing (--again: everything)
python3 tools/studio.py pack              # dist/gta5.zip, checked
python3 tools/studio.py publish --dry-run # say what publishing would do
python3 tools/studio.py publish           # asks, then publishes
```

- The pictures are collected in `dist/pictures` (not in git). The first time they
  are taken from the last pack, so only new ones have to be drawn.
- Publishing creates the release `<game>-<date>` with the zip and its checksum straight
  from your computer: nothing is committed and no workflow runs. OpenRAGE takes the
  newest release of a game. The tool shows what it will do first and does nothing
  without a yes; a pack that is out already is not published again.
- Needed: Python 3.9+ (with Tkinter for the window), Pillow, OpenRAGE set up for the
  game, and the [GitHub CLI](https://cli.github.com) signed in with write access.

## Contributing a new or updated pack

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: render, pack, upload the zip
somewhere, and open a pull request that adds or changes `packs/<game>.json` to point
to it. After the merge a maintainer starts the release.

## Legal

The pictures are renders of models from the games. They are not covered by
OpenRAGE's licence, and the games and their content belong to their publishers.
Packs hold only these small preview pictures, never game files, models or textures.
