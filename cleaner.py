"""phone-cleaner — safe, stdlib-only cleanup CLI for Termux.

v1 scope: Termux home directories and caches only.
Safety: read-only reporting by default; deletion is future work (Step 6)
and will require --apply plus typed confirmation.
"""

from __future__ import annotations

import argparse
import sys


def cmd_scan(args: argparse.Namespace) -> int:
    print("scan: not implemented yet (arrives in Step 3)")
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    mode = "apply" if args.apply else "dry-run"
    print(f"clean ({mode}): not implemented yet (arrives in Step 5)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cleaner.py",
        description="Inspect and clean caches/temp files under the Termux home.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser(
        "scan",
        help="report reclaimable files (read-only)",
    )
    scan.set_defaults(func=cmd_scan)

    clean = subparsers.add_parser(
        "clean",
        help="preview cleanup; deletes only with --apply",
    )
    clean.add_argument(
        "--apply",
        action="store_true",
        help="actually delete files (default is a dry run)",
    )
    clean.set_defaults(func=cmd_clean)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
