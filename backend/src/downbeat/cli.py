"""Command-line entry point (`uv run downbeat ...`). Commands are added as features land."""

import argparse
import sys
from pathlib import Path

from downbeat import __version__
from downbeat.analysis import AudioError, analyse, save
from downbeat.analysis.beats import TEMPO_RANGES
from downbeat.core.settings import settings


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

    p = commands.add_parser("make-admin", help="give an account the admin role")
    p.add_argument("email")
    p.set_defaults(run=make_admin_command)

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return
    args.run(args)
