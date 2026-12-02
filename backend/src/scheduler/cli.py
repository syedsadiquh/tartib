"""``scheduler-cli`` entry point.

Commands are registered by the packages that own them; keep additions small and
import the heavy modules inside the command so ``--help`` stays instant.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scheduler-cli",
        description="Tartib maintenance CLI",
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    commands.add_parser(
        "seed",
        help="insert default settings, vocabularies and the owner row (idempotent, DB-02)",
    )
    return parser


def _seed() -> int:
    from scheduler.db import session_scope
    from scheduler.seed.seeder import seed

    with session_scope() as session:
        summary = seed(session)
    for line in summary.lines():
        print(line)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    if args.command == "seed":
        return _seed()
    parser.error(f"unknown command: {args.command}")
    return 2  # unreachable: parser.error exits


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
