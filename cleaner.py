"""phone-cleaner — safe, stdlib-only cleanup CLI for Termux.

v1 scope: Termux home directories and caches only.
Safety: read-only reporting by default. ``clean --apply`` re-runs the
safety gate on every path immediately before deleting it, requires the
typed confirmation word, and appends every attempt to a log file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from safety import HOME, PROTECTED_NAMES, check_path, is_recent_temp_file

DELETE_LOG = HOME / ".phone-cleaner.log"
CONFIRMATION_WORD = "delete"


def format_size(bytes_: int) -> str:
    """Human-readable file size."""
    for unit in ("B", "KB", "MB", "GB"):
        if bytes_ < 1024:
            return f"{bytes_:.1f}{unit}"
        bytes_ /= 1024
    return f"{bytes_:.1f}TB"


def log_line(verb: str, relative: str, detail: str = "") -> str:
    """One timestamped line for the deletion log."""
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    suffix = f": {detail}" if detail else ""
    return f"{stamp} {verb} {relative}{suffix}\n"


def scan_files() -> list[dict]:
    """Walk HOME and return eligible files with metadata."""
    results: list[dict] = []
    for root, dirs, files in os.walk(HOME):
        root_path = Path(root)

        # Prune symlinked and protected directories: nothing below them can
        # ever be eligible, and some (node_modules) are slow to walk.
        dirs[:] = [
            name
            for name in dirs
            if name not in PROTECTED_NAMES and not (root_path / name).is_symlink()
        ]

        for name in files:
            path = root_path / name
            try:
                # The walk prunes symlinked directories, so every ancestor
                # is a real directory and the shallow check is sufficient.
                # Deletion re-verifies with the full deep check.
                verdict = check_path(path, deep=False)
            except OSError:
                # Skip files we cannot inspect.
                continue

            if not verdict.safe or is_recent_temp_file(path):
                continue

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


def delete_files(files: list[dict]) -> tuple[int, int, int]:
    """Delete pre-screened files; returns (deleted, failed, freed_bytes).

    The safety gate is re-run on each path immediately before ``unlink``,
    because the filesystem may have changed since the scan.
    """
    deleted = failed = freed = 0

    with DELETE_LOG.open("a", encoding="utf-8") as log:
        for f in files:
            path = Path(f["path"])
            try:
                verdict = check_path(path)
            except OSError as exc:
                failed += 1
                log.write(log_line("SKIP", f["relative"], str(exc)))
                continue

            if not verdict.safe:
                failed += 1
                log.write(log_line("SKIP", f["relative"], verdict.reason))
                continue

            try:
                path.unlink()
            except OSError as exc:
                failed += 1
                log.write(log_line("FAIL", f["relative"], str(exc)))
                continue

            deleted += 1
            freed += f["size"]
            log.write(log_line("DELETE", f["relative"]))

    return deleted, failed, freed


def preview(files: list[dict], header: str, limit: int | None) -> None:
    """Print a reclaimable-files report; ``limit`` caps only the display."""
    total = sum(f["size"] for f in files)
    print(f"{header} {len(files)} file(s), {format_size(total)} total:\n")

    shown = files
    if limit is not None and limit < len(files):
        shown = sorted(files, key=lambda f: f["size"], reverse=True)[:limit]

    for f in shown:
        print(f"  {f['size_human']:>8}  {f['relative']}")

    if len(shown) < len(files):
        hidden_size = total - sum(f["size"] for f in shown)
        print(f"  ... {len(files) - len(shown)} more file(s), {format_size(hidden_size)}")

    print(f"\nTotal: {format_size(total)} ({len(files)} files)")


def cmd_scan(args: argparse.Namespace) -> int:
    files = scan_files()

    if args.json:
        print(json.dumps(files, indent=2))
        return 0

    if not files:
        print("No reclaimable files found.")
        return 0

    preview(files, "Found", args.top)
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    files = scan_files()

    if not files:
        print("Nothing to clean.")
        return 0

    preview(files, "Would delete", args.top)

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to delete.")
        return 0

    print()
    try:
        answer = input(
            f"Type '{CONFIRMATION_WORD}' to permanently delete all "
            f"{len(files)} file(s): "
        )
    except (EOFError, KeyboardInterrupt):
        print("\nAborted; nothing deleted.")
        return 1

    if answer.strip() != CONFIRMATION_WORD:
        print("Confirmation failed; nothing deleted.")
        return 1

    deleted, failed, freed = delete_files(files)
    print(f"\nDeleted {deleted} file(s), freed {format_size(freed)}.")
    print(f"Log: {DELETE_LOG}")
    if failed:
        print(f"{failed} file(s) skipped or failed; see the log for details.")
        return 1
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
    scan.add_argument(
        "--top",
        type=int,
        metavar="N",
        default=None,
        help="show only the N largest files",
    )
    scan.set_defaults(func=cmd_scan)

    clean = subparsers.add_parser(
        "clean",
        help="preview cleanup; deletes only with --apply",
    )
    clean.add_argument(
        "--apply",
        action="store_true",
        help="actually delete files after typed confirmation (default is a dry run)",
    )
    clean.add_argument(
        "--top",
        type=int,
        metavar="N",
        default=None,
        help="show only the N largest files (deletion still covers all)",
    )
    clean.set_defaults(func=cmd_clean)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:
        # Downstream reader (e.g. `| head`) closed early; exit quietly.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


if __name__ == "__main__":
    sys.exit(main())
