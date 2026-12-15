"""Filewise — safe, stdlib-only file analysis and cleanup CLI for Termux.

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

from safety import HOME, check_path, is_recent_temp_file
from scanner import (
    CATEGORY_HOME_CACHE,
    CATEGORY_LOGS,
    CATEGORY_PYTHON_CACHE,
    CATEGORY_TEMP,
    ScanResult,
    scan,
)

DELETE_LOG = HOME / ".filewise.log"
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


def scan_files(root: Path = HOME) -> ScanResult:
    """Collect safe cleanup candidates and separate review-only findings."""
    return scan(root)


def entry_record(entry, root: Path = HOME) -> dict:
    """Convert a scan entry to an explicit, human-readable record."""
    return {
        "path": str(entry.path),
        "relative": str(entry.path.relative_to(root.resolve())),
        "size": entry.size,
        "size_human": format_size(entry.size),
        "category": entry.category,
        "last_accessed": datetime.fromtimestamp(entry.atime, timezone.utc).isoformat(),
        "last_modified": datetime.fromtimestamp(entry.mtime, timezone.utc).isoformat(),
    }


def candidate_records(result: ScanResult, root: Path = HOME) -> list[dict]:
    """Flatten candidates in priority order; review-only files stay separate."""
    order = (CATEGORY_PYTHON_CACHE, CATEGORY_HOME_CACHE, CATEGORY_TEMP, CATEGORY_LOGS)
    records = []
    for category in order:
        entries = sorted(
            result.candidates.get(category, ()),
            key=lambda entry: (entry.atime, -entry.size),
        )
        records.extend(entry_record(entry, root) for entry in entries)
    return records


def print_summary(
    result: ScanResult, files: list[dict], limit: int | None, root: Path
) -> None:
    total = sum(item["size"] for item in files)
    print(f"Folder: {root}")
    print(f"Cleanup opportunities: {len(files)} file(s), {format_size(total)} reclaimable")
    print("Priority groups:")
    labels = {
        CATEGORY_PYTHON_CACHE: "High · Python cache",
        CATEGORY_HOME_CACHE: "High · app cache",
        CATEGORY_TEMP: "Medium · stale temporary files",
        CATEGORY_LOGS: "Medium · stale logs",
    }
    for category, label in labels.items():
        items = result.candidates.get(category, ())
        size = sum(item.size for item in items)
        if items:
            print(f"  {label}: {len(items)} file(s), {format_size(size)}")
    if files:
        preview(files, "Safe candidates", limit)

    if result.reviewed_files:
        print("\nReview separately · large personal files (never auto-deleted):")
        for entry in result.reviewed_files:
            accessed = datetime.fromtimestamp(entry.atime, timezone.utc).astimezone().strftime("%Y-%m-%d")
            print(f"  {format_size(entry.size):>8}  {entry.path.relative_to(root)}  · last accessed {accessed}")
        print("  Last-access dates may be approximate or unchanged when the filesystem disables updates.")
    if result.errors:
        print(f"\nCould not inspect {len(result.errors)} path(s).")


def delete_files(files: list[dict], root: Path = HOME) -> tuple[int, int, int]:
    """Delete pre-screened files; returns (deleted, failed, freed_bytes).

    The safety gate is re-run on each path immediately before ``unlink``,
    because the filesystem may have changed since the scan.
    """
    deleted = failed = freed = 0

    with DELETE_LOG.open("a", encoding="utf-8") as log:
        for f in files:
            path = Path(f["path"])
            try:
                verdict = check_path(path, root=root)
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
        accessed = f["last_accessed"][:10]
        print(f"  {f['size_human']:>8}  {f['relative']}  · last accessed {accessed}")

    if len(shown) < len(files):
        hidden_size = total - sum(f["size"] for f in shown)
        print(f"  ... {len(files) - len(shown)} more file(s), {format_size(hidden_size)}")

    print(f"\nTotal: {format_size(total)} ({len(files)} files)")


def selected_root(args: argparse.Namespace) -> Path | None:
    root = Path(args.path).expanduser()
    if not root.is_dir():
        print(f"Folder does not exist or is not a directory: {root}", file=sys.stderr)
        return None
    return root.resolve()


def cmd_scan(args: argparse.Namespace) -> int:
    root = selected_root(args)
    if root is None:
        return 2
    result = scan_files(root)
    files = candidate_records(result, root)

    if args.json:
        report = {
            "summary": {
                "root": str(root),
                "candidate_count": len(files),
                "reclaimable_bytes": sum(item["size"] for item in files),
                "review_only_count": len(result.reviewed_files),
                "access_time_note": "Last-access data may be approximate or unchanged on filesystems that disable access-time updates.",
            },
            "priority_groups": {
                category: [entry_record(entry, root) for entry in entries]
                for category, entries in result.candidates.items()
            },
            "review_only_large_files": [entry_record(entry, root) for entry in result.reviewed_files],
            "errors": result.errors,
        }
        print(json.dumps(report, indent=2))
        return 0

    print_summary(result, files, args.top, root)
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    root = selected_root(args)
    if root is None:
        return 2
    result = scan_files(root)
    files = candidate_records(result, root)

    if not files:
        print(f"Nothing to clean under {root}.")
        return 0

    print(f"Selected folder: {root}")
    preview(files, "Would delete", args.top)

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to delete.")
        return 0

    print()
    try:
        answer = input(
            f"Type '{CONFIRMATION_WORD}' to permanently delete all "
            f"{len(files)} file(s) under {root}: "
        )
    except (EOFError, KeyboardInterrupt):
        print("\nAborted; nothing deleted.")
        return 1

    if answer.strip() != CONFIRMATION_WORD:
        print("Confirmation failed; nothing deleted.")
        return 1

    deleted, failed, freed = delete_files(files, root)
    print(f"\nDeleted {deleted} file(s), freed {format_size(freed)}.")
    print(f"Log: {DELETE_LOG}")
    if failed:
        print(f"{failed} file(s) skipped or failed; see the log for details.")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="filewise",
        description="Review files and safely clean eligible caches under a selected folder.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser(
        "scan",
        help="report reclaimable files in a selected folder (read-only)",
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
        help="show only the N largest files (default: Termux home)",
    )
    scan.add_argument(
        "--path", default=str(HOME), metavar="FOLDER",
        help="folder to inspect (default: Termux home)",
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
    clean.add_argument(
        "--path", default=str(HOME), metavar="FOLDER",
        help="folder to inspect and clean (default: Termux home)",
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
