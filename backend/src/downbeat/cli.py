"""Command-line entry point (`uv run downbeat ...`)."""

import argparse
import glob
import json
import sys
from pathlib import Path

from downbeat import __version__
from downbeat.analysis import ANALYSIS_VERSION, Analysis, AudioError, analyse, load, save
from downbeat.analysis.beats import TEMPO_RANGES
from downbeat.core.settings import settings
from downbeat.mixing import MixError, build_variants
from downbeat.mixing.fit import match_problems
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.render.files import write_variants
from downbeat.scorer.pick import pick_by_sound


def analyse_command(args: argparse.Namespace) -> None:
    out_dir = args.out or settings.data_dir / "analysis"
    written, skipped = set(), 0
    for file in args.files:
        out = out_dir / f"{file.stem}.json"
        try:
            if out in written:
                raise AudioError(f"{file}: another file in this run already wrote {out.name}")
            result = analyse(file, genre_group=args.genre, device=args.device)
        except AudioError as e:
            print(f"skipped: {e}", file=sys.stderr)
            skipped += 1
            continue
        save(result, out)
        written.add(out)
        print(result.summary())
    if skipped:
        sys.exit(1)


def saved_analysis(file: Path) -> Analysis | None:
    """The analysis of this file from an earlier run, if there is one."""
    # escape: in a pattern, the brackets in "Song [Extended Mix]" would mean "one of these letters".
    for path in (settings.data_dir / "analysis").rglob(f"{glob.escape(file.stem)}.json"):
        data = json.loads(path.read_text())
        same_file = Path(data["file"]).resolve() == file.resolve()
        if same_file and data["analysis_version"] == ANALYSIS_VERSION:
            return load(path)
    return None


def mix_command(args: argparse.Namespace) -> None:
    out_dir = args.out or settings.data_dir / "mixes" / f"{args.a.stem}-{args.b.stem}"
    try:
        tracks = []
        for file, genre in ((args.a, args.genre_a), (args.b, args.genre_b)):
            track = saved_analysis(file)
            if track is None:
                print(f"Analysing {file.name} ...")
                track = analyse(file, genre_group=genre, device=args.device)
                save(track, settings.data_dir / "analysis" / f"{file.stem}.json")
            elif genre:
                track.genre_group = genre
            print(track.summary())
            tracks.append(track)
        problems = match_problems(*tracks)
        print(f"Not recommended: {', '.join(problems)}." if problems else "Good match.")
        plans = pick_by_sound(*tracks, build_variants(*tracks), args.device)
        paths = write_variants(*tracks, plans, out_dir)
    except (AudioError, MixError) as e:
        sys.exit(f"Can't mix these tracks: {e}")
    for plan, path in zip(plans, paths, strict=True):
        print(f"{plan.score:.2f}  {TECHNIQUES[plan.technique].name:16} {path}")
    print("The steps for the DDJ-FLX4 are in the .txt files next to them.")


def make_admin_command(args: argparse.Namespace) -> None:
    # Imported here, so the other commands don't need the database packages.
    from sqlalchemy import update

    from downbeat.db.models import User
    from downbeat.db.session import SessionLocal

    email = args.email.lower()
    with SessionLocal() as db:
        found = db.execute(update(User).where(User.email == email).values(role="admin")).rowcount
        db.commit()
    if not found:
        sys.exit(f"No account with the email {email}")
    print(f"{email} is now an admin")


def backup_command(args: argparse.Namespace) -> None:
    from downbeat.db.backup import BackupError, backup

    try:
        path = backup()
    except BackupError as e:
        sys.exit(f"No backup was made. {e}")
    print(f"{path} ({path.stat().st_size / 1000:,.0f} kB)")


def restore_command(args: argparse.Namespace) -> None:
    from downbeat.db.backup import BackupError, count_rows, newest_backup, restore

    try:
        path = args.file or newest_backup()
        restore(path)
    except BackupError as e:
        sys.exit(f"Nothing was restored. {e}")
    print(f"Restored {path.name}: " + ", ".join(f"{n} {t}" for t, n in count_rows().items()))


def main() -> None:
    parser = argparse.ArgumentParser(prog="downbeat")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")

    p = commands.add_parser("analyse", help="analyse tracks: beats, key, loudness, sections")
    p.add_argument("files", type=Path, nargs="+")
    p.add_argument("--genre", choices=list(TEMPO_RANGES))
    p.add_argument("--device", help="cpu or mps (default: mps when available)")
    p.add_argument("--out", type=Path, help="folder for the JSON files (default: data/analysis)")
    p.set_defaults(run=analyse_command)

    p = commands.add_parser("mix", help="five ways to mix from track A into track B")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p.add_argument("--genre-a", choices=list(TEMPO_RANGES))
    p.add_argument("--genre-b", choices=list(TEMPO_RANGES))
    p.add_argument("--device", help="cpu or mps (default: mps when available)")
    p.add_argument("--out", type=Path, help="folder for the mixes (default: data/mixes/A-B)")
    p.set_defaults(run=mix_command)

    p = commands.add_parser("make-admin", help="give an account the admin role")
    p.add_argument("email")
    p.set_defaults(run=make_admin_command)

    p = commands.add_parser("backup", help="save the rows of the database to data/backups")
    p.set_defaults(run=backup_command)

    p = commands.add_parser("restore", help="load a backup into a database with empty tables")
    p.add_argument("file", type=Path, nargs="?", help="default: the newest one in data/backups")
    p.set_defaults(run=restore_command)

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return
    args.run(args)
