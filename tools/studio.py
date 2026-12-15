#!/usr/bin/env python3
"""Makes the picture pack of a game and publishes it as a release.

    python3 tools/studio.py              a window with the steps as buttons
    python3 tools/studio.py status       what is there, what is published
    python3 tools/studio.py render       draw the pictures (new ones only; --again: all)
    python3 tools/studio.py pack         put them into dist/<game>.zip and check it
    python3 tools/studio.py publish      release it (asks first; --dry-run: only say what would happen)
    python3 tools/studio.py all          render, pack, publish

Pictures are collected in dist/pictures (not in git). When that is empty, the
pack in dist/ or the newest release is unpacked there first, so that only new
pictures have to be drawn.

Needs OpenRAGE (its program is looked for next to this repository and in PATH,
or given with --program) set up for the game, Pillow for smaller files, and for
publishing git and the GitHub CLI `gh`, signed in with write access to the
repository. Of several game folders known to OpenRAGE, --folder chooses one.
"""

import argparse
import contextlib
import datetime
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check  # noqa: E402
import pack  # noqa: E402

REPO = "openRAGE-org/openrage-thumbnails"
ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
PICTURES = DIST / "pictures"
SETTINGS = DIST / "studio.json"
SUMS = "SHA256SUMS.txt"
GAMES = {"gta5": ("vehicles", "weapons", "peds")}
# Programs that tell a game folder, the preferred edition first.
EXECUTABLES = {"gta5": ("GTA5.exe", "GTA5_Enhanced.exe")}
QUALITY = 85


class Failed(Exception):
    """A step could not be done; the message is for the user."""


def ignore(*_):
    pass


def run(*command, cwd=ROOT) -> str:
    """Runs a command and returns what it printed. Raises Failed with its error text."""
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        raise Failed(f"cannot run {command[0]}: {e}") from e
    if done.returncode != 0:
        raise Failed(f"{' '.join(command[:3])} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout


# --- OpenRAGE's program ---


def find_program():
    """OpenRAGE's program: the one chosen last, one built next to this repository, or one in PATH."""
    name = "openrage-gui.exe" if os.name == "nt" else "openrage-gui"
    try:
        chosen = json.loads(SETTINGS.read_text(encoding="utf-8")).get("program")
    except (OSError, ValueError, AttributeError):
        chosen = None
    built = [ROOT.parent / folder / "target" / "release" / name for folder in ("openrage", "openRAGE")]
    for candidate in [chosen, *built, shutil.which(name)]:
        if candidate and pathlib.Path(candidate).is_file():
            return pathlib.Path(candidate)
    return None


def remember_program(program: pathlib.Path):
    DIST.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps({"program": str(program)}), encoding="utf-8")


# --- The game ---


def config_home() -> pathlib.Path:
    if os.name == "nt":
        return pathlib.Path(os.environ.get("APPDATA", ""))
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Application Support"
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config")


def settings_lines() -> list:
    try:
        return (config_home() / "openrage" / "settings.conf").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def is_game(folder, game) -> bool:
    return any((pathlib.Path(folder) / exe).is_file() for exe in EXECUTABLES[game])


def game_folders(game) -> list:
    """The folders of `game` that OpenRAGE knows, its default game first, then by edition."""
    values = [line.split("=", 1) for line in settings_lines() if "=" in line]
    default = [v for k, v in values if k == "default_game"]
    known = [v for k, v in values if k in ("game", "game_dir")]

    def edition(folder):
        return next(i for i, exe in enumerate(EXECUTABLES[game]) if (pathlib.Path(folder) / exe).is_file())

    found = [f for f in default if is_game(f, game)]
    found += sorted((f for f in known if is_game(f, game)), key=edition)
    return list({f.rstrip("/\\"): None for f in found})


@contextlib.contextmanager
def default_game(folder, game):
    """The environment in which OpenRAGE's default game is `folder`. Its own settings are not touched: it gets
    a temporary configuration folder with changed settings and links to everything else (its keys)."""
    if not is_game(folder, game):
        raise Failed(f"{folder} is no folder of {game}")
    lines = settings_lines()
    current = [line.split("=", 1)[1].rstrip("/\\") for line in lines if line.startswith("default_game=")]
    if current == [str(folder).rstrip("/\\")]:
        yield dict(os.environ)
        return
    if not sys.platform.startswith("linux"):
        raise Failed(f"choose {folder} as the default game in OpenRAGE (Settings → Game), then try again")
    with tempfile.TemporaryDirectory(prefix="openrage-packs-") as temporary:
        config = pathlib.Path(temporary) / "openrage"
        config.mkdir()
        for file in (config_home() / "openrage").glob("*"):
            if file.name != "settings.conf":
                (config / file.name).symlink_to(file)
        lines = [line for line in lines if not line.startswith("default_game=")]
        text = "\n".join([*lines, f"default_game={folder}", ""])
        (config / "settings.conf").write_text(text, encoding="utf-8")
        yield {**os.environ, "XDG_CONFIG_HOME": temporary}


# --- Pictures ---


def counts(game: str) -> dict:
    """Number of pictures collected, by category."""
    folders = {c: PICTURES / game / c for c in check.CATEGORIES}
    found = {c: sum(1 for _ in folder.glob("*.webp")) for c, folder in folders.items()}
    return {c: n for c, n in found.items() if n}


def zip_path(game: str) -> pathlib.Path:
    return DIST / f"{game}.zip"


def start_pictures(game: str, log):
    """Fills an empty picture folder from the last pack, so that only new pictures have to be drawn."""
    if counts(game):
        return
    data = None
    if zip_path(game).is_file():
        data, origin = zip_path(game).read_bytes(), zip_path(game).name
    else:
        try:
            release = newest_release(game)
        except Failed as e:
            log(f"The published pack is not used: {e}")
            release = None
        if release:
            url = f"https://github.com/{REPO}/releases/download/{release['tag']}/{game}.zip"
            log(f"Downloading the pack of {release['tag']} …")
            try:
                data, origin = check.load(url), release["tag"]
            except OSError as e:
                raise Failed(f"the published pack could not be downloaded: {e}") from e
            if hashlib.sha256(data).hexdigest() != release["sha256"]:
                raise Failed("the published pack does not match its SHA-256")
    if data is None:
        return
    # Checks every name, so nothing is written outside the folder.
    count = check.check(data, game)
    PICTURES.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pack.io.BytesIO(data)) as zf:
        zf.extractall(PICTURES)
    log(f"Starting from the {count} pictures of {origin}")


def render_command(program, categories, again=False, only=()) -> list:
    command = [str(program), "--thumbs", str(PICTURES)]
    for category in categories:
        command += ["--category", category]
    for name in only:
        command += ["--only", name]
    if not again:
        command.append("--missing")
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        if not shutil.which("xvfb-run"):
            raise Failed("there is no screen: install xvfb-run")
        command = ["xvfb-run", "-a", *command]
    return command


def render(
    game, program, folder=None, categories=None, again=False, only=(), log=print, progress=ignore, started=ignore
):
    """Draws the pictures with OpenRAGE. `started` gets the process, so that it can be stopped."""
    if program is None or not pathlib.Path(program).is_file():
        raise Failed("OpenRAGE's program (openrage-gui) was not found; choose it")
    folder = folder or next(iter(game_folders(game)), None)
    if folder is None:
        raise Failed(f"no folder of {game} is known; open the game in OpenRAGE once, or choose its folder")
    start_pictures(game, log)
    before = counts(game)
    command = render_command(program, categories or GAMES[game], again, only)
    PICTURES.mkdir(parents=True, exist_ok=True)
    log(f"Drawing the pictures of {folder}")
    log("OpenRAGE reads the game first, which can take a minute …")
    with default_game(folder, game) as environment:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment)
        started(process)
        last = follow(process, log, progress)
        if process.wait() != 0:
            raise Failed("OpenRAGE stopped early" + (f": {last}" if last else ""))
    after = counts(game)
    if not after:
        raise Failed(f"no pictures of {game} were drawn")
    new = sum(after.values()) - sum(before.values())
    log(f"{sum(after.values())} pictures ({listed(after)}), {new} more than before")


def follow(process, log, progress) -> str:
    """Passes on what OpenRAGE prints until it ends; returns the last message."""
    last = ""
    for line in lines(process.stdout):
        step = re.fullmatch(r"(\d+) / (\d+)", line)
        if step:
            progress(int(step[1]), int(step[2]))
        elif line:
            last = line
            log(line)
    return last


def lines(stream):
    """The lines of a byte stream, ended by \\n or \\r (a progress line is written over again and again)."""
    rest = b""
    while chunk := stream.read1(4096):
        *done, rest = re.split(rb"[\r\n]", rest + chunk)
        yield from (d.decode("utf-8", "replace").strip() for d in done)
    yield rest.decode("utf-8", "replace").strip()


def listed(by_category: dict) -> str:
    return ", ".join(f"{n} {c}" for c, n in by_category.items()) or "none"


# --- The pack ---


def make_pack(game, quality=QUALITY, log=print, progress=ignore):
    """Writes dist/<game>.zip and its checksum file; returns (sha256, number of pictures)."""
    start_pictures(game, log)
    if quality is not None and importlib.util.find_spec("PIL") is None:
        raise Failed("Pillow is missing (pip install pillow); or pack without making the files smaller")
    data, count = pack.build(PICTURES, game, quality, progress)
    digest = hashlib.sha256(data).hexdigest()
    DIST.mkdir(exist_ok=True)
    zip_path(game).write_bytes(data)
    log(f"dist/{game}.zip: {count} pictures, {len(data) / 1e6:.1f} MB, checked")
    log(f"SHA-256 {digest}")
    return digest, count


def local_pack(game):
    """(sha256, number of pictures, data) of dist/<game>.zip, checked; None without one."""
    if not zip_path(game).is_file():
        return None
    data = zip_path(game).read_bytes()
    return hashlib.sha256(data).hexdigest(), check.check(data, game), data


# --- Releases ---


def newest_release(game):
    """The release OpenRAGE uses for `game` ({tag, sha256}), or None."""
    fields = "tagName,isDraft,isPrerelease"
    releases = json.loads(run("gh", "release", "list", "-R", REPO, "-L", "100", "--json", fields))
    for r in releases:
        if r["tagName"].startswith(f"{game}-") and not r["isDraft"] and not r["isPrerelease"]:
            sums = run("gh", "release", "download", r["tagName"], "-R", REPO, "-p", SUMS, "-O", "-")
            entries = (line.split() for line in sums.splitlines())
            sha = next((e[0] for e in entries if len(e) == 2 and e[1].lstrip("*") == f"{game}.zip"), None)
            return {"tag": r["tagName"], "sha256": sha}
    return None


def new_tag(game) -> str:
    """`<game>-<date>`, with a number behind it if that is taken (drafts and plain tags count)."""
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y.%m.%d")
    releases = json.loads(run("gh", "release", "list", "-R", REPO, "-L", "100", "--json", "tagName"))
    taken = {r["tagName"] for r in releases}
    taken |= {line.split("refs/tags/")[-1] for line in run("git", "ls-remote", "--tags", "origin").splitlines()}
    tag, n = f"{game}-{today}", 2
    while tag in taken:
        tag, n = f"{game}-{today}-{n}", n + 1
    return tag


class Plan:
    """What publishing would do; made before anything is changed."""

    def __init__(self, game, notes=""):
        found = local_pack(game)
        if found is None:
            raise Failed(f"there is no dist/{game}.zip yet; pack first")
        self.game, (self.sha256, self.pictures, data) = game, found
        self.size = len(data)
        if run("git", "branch", "--show-current").strip() != "main":
            raise Failed("switch this repository to its main branch first")
        if run("git", "status", "--porcelain", "--", f"packs/{game}.json").strip():
            raise Failed(f"packs/{game}.json has changes that are not committed")
        run("git", "fetch", "-q", "origin", "main")
        if run("git", "rev-list", "HEAD..origin/main").strip():
            raise Failed("this repository is behind GitHub; run git pull first")
        old = newest_release(game)
        # The same pack is out already: only packs/<game>.json may be left to do (after a failed push).
        self.released = old is not None and old["sha256"] == self.sha256
        self.tag = old["tag"] if self.released else new_tag(game)
        self.describes = self.description(notes)
        self.file = ROOT / "packs" / f"{game}.json"
        now = json.loads(self.file.read_text(encoding="utf-8")) if self.file.is_file() else {}
        if not notes:
            self.describes["notes"] = now.get("notes", "")
        self.update = now != self.describes
        # Commits that only exist here would go out with ours.
        self.unpushed = run("git", "log", "--format=%h %s", "origin/main..HEAD").splitlines()

    def description(self, notes) -> dict:
        url = f"https://github.com/{REPO}/releases/download/{self.tag}/{self.game}.zip"
        return {"url": url, "sha256": self.sha256, "pictures": self.pictures, "notes": notes}

    def steps(self) -> list:
        steps = []
        if not self.released:
            size = f"{self.size / 1e6:.1f} MB"
            steps.append(f"Publish release {self.tag} on {REPO}: {self.pictures} pictures, {size}")
        if self.update:
            steps.append(f"Change packs/{self.game}.json to this pack, commit it and push to main")
        if self.unpushed and steps:
            steps.append("Push these earlier commits as well: " + "; ".join(self.unpushed))
        return steps

    def carry_out(self, log=print):
        # The release first: the check on GitHub downloads what packs/<game>.json links to.
        if not self.released:
            self.release()
            log(f"Published https://github.com/{REPO}/releases/tag/{self.tag}")
        if self.update:
            text = json.dumps(self.describes, indent=2, ensure_ascii=False) + "\n"
            self.file.write_text(text, encoding="utf-8")
            name = f"packs/{self.game}.json"
            run("git", "add", "--", name)
            run("git", "commit", "-s", "-m", f"{self.game}: pack of {self.tag}", "--", name)
            run("git", "push", "origin", "main")
            log(f"Pushed packs/{self.game}.json")

    def release(self):
        zipped, sums = zip_path(self.game), DIST / SUMS
        if hashlib.sha256(zipped.read_bytes()).hexdigest() != self.sha256:
            raise Failed(f"dist/{self.game}.zip changed in the meantime; try again")
        sums.write_text(f"{self.sha256}  {self.game}.zip\n", encoding="utf-8")
        intro = f"Preview pictures for the asset explorer of OpenRAGE: {self.game}, {self.pictures} pictures."
        outro = "OpenRAGE downloads this pack by itself once the user agrees; there is no need to install it by hand."
        notes = "\n\n".join(part for part in (intro, self.describes["notes"], outro) if part)
        title = self.tag.replace("-", " ", 1).replace(".", "-")
        target = ["--target", "main", "--title", title, "--notes", notes]
        run("gh", "release", "create", self.tag, str(zipped), str(sums), "-R", REPO, *target)


def status(game) -> list:
    out = [
        f"Program: {find_program() or 'openrage-gui not found'}",
        f"Game: {next(iter(game_folders(game)), 'no folder known')}",
        f"Pictures: {listed(counts(game))}",
    ]
    try:
        found = local_pack(game)
    except check.Bad as e:
        found = None
        out.append(f"Pack: dist/{game}.zip is not usable: {e}")
    else:
        pack_text = f"dist/{game}.zip, {found[1]} pictures, {len(found[2]) / 1e6:.1f} MB" if found else "none yet"
        out.append(f"Pack: {pack_text}")
    try:
        release = newest_release(game)
    except Failed as e:
        return [*out, f"Published: unknown ({e})"]
    if release is None:
        return [*out, "Published: nothing yet"]
    same = " (the same pack)" if found and found[0] == release["sha256"] else ""
    return [*out, f"Published: {release['tag']}{same}"]


# --- Command line ---


def bar(done, total):
    print(f"\r{done} / {total}", end="\n" if done == total else "", file=sys.stderr, flush=True)


def publish(args) -> int:
    plan = Plan(args.game, args.notes)
    steps = plan.steps()
    if not steps:
        print(f"Nothing to do: {plan.tag} is this pack already.")
        return 0
    print("This will:\n" + "\n".join(f"  - {s}" for s in steps))
    if args.dry_run:
        return 0
    if not args.yes and input("Go ahead? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Nothing was published.")
        return 1
    plan.carry_out()
    return 0


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", nargs="?", choices=["status", "render", "pack", "publish", "all"])
    parser.add_argument("--game", default="gta5", choices=sorted(GAMES))
    parser.add_argument("--program", type=pathlib.Path, help="OpenRAGE's program (openrage-gui); remembered")
    parser.add_argument("--folder", type=pathlib.Path, help="the game's folder (default: the one OpenRAGE knows)")
    parser.add_argument("--category", action="append", choices=check.CATEGORIES, help="draw only this category")
    parser.add_argument("--only", action="append", default=[], metavar="NAME", help="draw only this asset")
    parser.add_argument("--again", action="store_true", help="draw pictures that are there already again")
    parser.add_argument("--quality", type=int, default=QUALITY, help="lossy WebP quality; 0 keeps the files as drawn")
    parser.add_argument("--notes", default="", help="what is new, for the release (default: as last time)")
    parser.add_argument("--dry-run", action="store_true", help="publish: only say what would happen")
    parser.add_argument("--yes", action="store_true", help="publish without asking")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse(argv)
    if args.program:
        args.program = args.program.expanduser().resolve()
        if args.program.is_file():
            remember_program(args.program)
    if args.step is None:
        try:
            import studio_gui
        except ImportError as e:
            print(f"The window needs Tkinter ({e}); see --help for the commands.", file=sys.stderr)
            return 1
        return studio_gui.main()
    try:
        if args.step == "status":
            print("\n".join(status(args.game)))
        if args.step in ("render", "all"):
            program = args.program or find_program()
            render(args.game, program, args.folder, args.category, args.again, args.only, progress=bar)
        if args.step in ("pack", "all"):
            make_pack(args.game, args.quality or None, progress=bar)
        if args.step in ("publish", "all"):
            return publish(args)
    except (Failed, check.Bad, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
