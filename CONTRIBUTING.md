# Contributing a picture pack

A pack is a zip of preview pictures for one game. Pictures are not committed to
this repository: a pull request only adds or changes `packs/<game>.json`, which links to
the zip.

`python3 tools/studio.py` opens a window that does steps 1 and 2 with two buttons.
The steps below do the same by hand.

## 1. Render the pictures

You need OpenRAGE built from source (or a release that has `--thumbs`) and the game.

```bash
openrage-gui --thumbs /tmp/thumbs
```

This renders every vehicle, weapon and ped of the default game set in OpenRAGE
into `/tmp/thumbs/<game>/<category>/<name>.webp` without opening a window.
`--category <vehicles|weapons|peds|props>` limits it to some categories,
`--only <name>` to some assets, and `--missing` skips pictures already there. On a
computer without a screen, run it under a virtual display
(`xvfb-run -a openrage-gui --thumbs /tmp/thumbs`).

Look through a few pictures before going on: wrong textures or an empty frame
usually mean a game file could not be read.

## 2. Pack them

```bash
python3 tools/pack.py /tmp/thumbs --game gta5 --quality 85
```

`--quality 85` writes the lossless renders again as lossy WebP, about a fifth
of the size with no visible difference (needs `pip install pillow`); pictures from
an earlier pack stay as they are. The script
checks the pack, writes `gta5.zip` and prints its SHA-256 and the lines for
`packs/gta5.json`. The same pictures always give the same zip, so the hash
shows whether anything changed.

## 3. Upload the zip

Put the zip anywhere it can be downloaded over `https://` without signing in, for example:

- as an attachment to a comment on your pull request (GitHub allows files up to 25 MB there),
- in a release of your fork,
- on any file host that serves the file itself, not a download page.

## 4. Open a pull request

Add or change `packs/<game>.json`:

```json
{
  "url": "https://…/gta5.zip",
  "sha256": "<the SHA-256 pack.py printed>",
  "pictures": 2122,
  "notes": "What changed: e.g. the vehicles of the latest DLC."
}
```

The "Check packs" workflow downloads the zip and checks it: the hash, that it
holds only 256 × 192 WebP pictures at `<game>/<category>/<name>.webp`, nothing
else. Fix whatever it reports.

## 5. Release (maintainers)

For a pack you made yourself, `tools/studio.py` publishes directly (see the
[README](README.md#making-and-publishing-a-pack-maintainers)). For a merged pull request:

Start **Actions → Release a pack → Run workflow** with the game
key. The workflow downloads the zip again, checks it, and publishes it as release
`<game>-<date>` with `<game>.zip` and `SHA256SUMS.txt`. OpenRAGE picks it up the
next time a user who agreed to the download opens the asset explorer.

## A new game

A new game also needs support in OpenRAGE (its asset explorer and the key it
uses for the pack). Open an issue in OpenRAGE first.
