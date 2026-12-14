"""Command-line entry point (`uv run downbeat ...`). Commands are added as features land."""

import argparse
import sys
from pathlib import Path

from downbeat import __version__
from downbeat.core.settings import settings


def analyse_command(args: argparse.Namespace) -> None:
    # Imported here so the other commands work without the ML packages installed.
    from downbeat.analysis import AudioError, analyse, save

    out_dir = args.out or settings.data_dir / "analysis"
    for file in args.files:
        try:
            result = analyse(file, genre_group=args.genre, device=args.device)
        except AudioError as e:
            print(f"skipped: {e}", file=sys.stderr)
            continue
        save(result, out_dir / f"{file.stem}.json")
        print(result.summary())


def main() -> None:
    parser = argparse.ArgumentParser(prog="downbeat")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")

    p = commands.add_parser("analyse", help="analyse tracks: beats, grid, key, loudness")
    p.add_argument("files", type=Path, nargs="+")
    p.add_argument("--genre", choices=["edm", "pop", "hiphop", "rnb", "latin"])
    p.add_argument("--device", help="cpu or mps (default: mps when available)")
    p.add_argument("--out", type=Path, help="folder for the JSON files (default: data/analysis)")
    p.set_defaults(run=analyse_command)

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return
    args.run(args)
