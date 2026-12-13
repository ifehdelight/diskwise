"""phone-cleaner — safe, stdlib-only cleanup CLI for Termux.

v1 scope: Termux home directories and caches only.
Safety: read-only reporting by default; deletion is future work (Step 6)
and will require --apply plus typed confirmation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from safety import HOME, check_path


def format_size(bytes_: int) -> str:
    """Human-readable file size."""
    for unit in ("B", "KB", "MB", "GB"):
        if bytes_ < 1024:
            return f"{bytes_:.1f}{unit}"
        bytes_ /= 1024
    return f"{bytes_:.1f}TB"


def scan_files() -> list[dict]:
    """Walk HOME and return eligible files with metadata."""
    results = []
    for root, dirs, files in os.walk(HOME):
        root_path = Path(root)

        # Skip protected directories entirely (safety check will also catch them,
        # but pruning here avoids unnecessary stat calls)
        dirs[:] = [d for d in dirs if not (root_path / d).is_symlink()]

        for name in files:
            path = root_path / name
            try:
                verdict = check_path(path)
            except (OSError, PermissionError):
                # Skip files we can't stat or resolve
                continue

            if verdict.safe:
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                results.append(
                    {
                        "path": str(path),
                        "relative": str(path.relative_to(HOME)),
                        "size": size,
                        "size_human": format_size(size),
                    }
                )
    return results


def cmd_scan(args: argparse.Namespace) -> int:
    files = scan_files()

    if args.json:
        print(json.dumps(files, indent=2))
        return 0

    if not files:
        print("No reclaimable files found.")
        return 0

    total = sum(f["size"] for f in files)
    print(f"Found {len(files)} reclaimable file(s), {format_size(total)} total:\n")
    for f in files:
        print(f"  {f['size_human']:>8}  {f['relative']}")
    print(f"\nTotal: {format_size(total)} ({len(files)} files)")
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    files = scan_files()

    if not files:
        print("Nothing to clean.")
        return 0

    total = sum(f["size"] for f in files)
    print(f"Would delete {len(files)} file(s), {format_size(total)} total:\n")
    for f in files:
        print(f"  {f['size_human']:>8}  {f['relative']}")
    print(f"\nTotal: {format_size(total)} ({len(files)} files)")

    if args.apply:
        print("\n--apply not implemented yet (Step 6). Run without --apply for dry-run.")
    else:
        print("\nDry-run only. Use --apply to delete (Step 6).")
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
    scan.add_argument(
        "--json",
        action="store_true",
        help="output machine-readable JSON",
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
