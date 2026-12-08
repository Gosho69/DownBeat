"""Command-line entry point (`uv run downbeat ...`). Commands are added as features land."""

import argparse

from downbeat import __version__


def main() -> None:
    parser = argparse.ArgumentParser(prog="downbeat")
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args()
    parser.print_help()
