"""Diskwise — safe, stdlib-only file analysis and cleanup CLI for Termux.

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

from folders import known_folders, resolve_path_arg
from safety import HOME, check_path, is_recent_temp_file
from scanner import (
    CATEGORY_HOME_CACHE,
    CATEGORY_LOGS,
    CATEGORY_PYTHON_CACHE,
    CATEGORY_TEMP,
    STALE_AGE_SECONDS,
    ScanResult,
    find_duplicates,
    measure,
    scan,
    search_files,
    top_files,
)

DELETE_LOG = HOME / ".diskwise.log"
CONFIRMATION_WORD = "delete"
__version__ = "0.4.0"


def format_size(bytes_: int) -> str:
    """Human-readable file size."""
    for unit in ("B", "KB", "MB", "GB"):
        if bytes_ < 1024:
            return f"{bytes_:.1f}{unit}"
        bytes_ /= 1024
    return f"{bytes_:.1f}TB"


def parse_size_arg(value: str) -> int:
    """Parse a byte size such as ``512``, ``10KB`` or ``1.5MB`` (1024-based)."""
    text = value.strip().upper()
    multipliers = {"TB": 1024**4, "GB": 1024**3, "MB": 1024**2, "KB": 1024, "B": 1}
    for suffix, multiplier in multipliers.items():
        if text.endswith(suffix):
            number = text[: -len(suffix)]
            break
    else:
        number, multiplier = text, 1
    try:
        return int(float(number) * multiplier)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid size {value!r} (expected like 512, 10KB, 1.5MB)"
        ) from None


def log_line(verb: str, relative: str, detail: str = "") -> str:
    """One timestamped line for the deletion log."""
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    suffix = f": {detail}" if detail else ""
    return f"{stamp} {verb} {relative}{suffix}\n"


def scan_files(root: Path = HOME, review_sort: str = "age", progress=None) -> ScanResult:
    """Collect safe cleanup candidates and separate review-only findings."""
    return scan(root, review_sort=review_sort, progress=progress)


def progress_reporter():
    """stderr progress callback for long walks, or None when not a TTY.

    Writing to stderr keeps stdout (including --json) clean, and disabling
    itself for pipes/files avoids polluting redirected logs.
    """
    if not sys.stderr.isatty():
        return None

    def report(count: int) -> None:
        sys.stderr.write(f"\rScanned {count:,} files...")
        sys.stderr.flush()

    return report


def finish_progress(reporter) -> None:
    """End the progress line, if one was started."""
    if reporter is not None:
        sys.stderr.write("\n")
        sys.stderr.flush()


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
    if result.scanned_files:
        print(
            f"Scanned files: {result.scanned_files}, "
            f"{format_size(result.scanned_bytes)} "
            f"(protected folders excluded; use 'size' for the full total)"
        )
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
    if result.empty_dirs:
        print(f"\nEmpty folders (stale ≥{STALE_AGE_SECONDS // 86400} days, reported only):")
        for d in result.empty_dirs:
            rel = d.relative_to(root)
            print(f"  {rel}")
    if result.errors:
        print(f"\nCould not inspect {len(result.errors)} path(s).")


def delete_files(
    files: list[dict],
    root: Path = HOME,
    empty_dirs: list[Path] | None = None,
    explicit: bool = False,
) -> tuple[int, int, int, int, int]:
    """Delete pre-screened files and stale empty folders.

    Returns (deleted, failed, freed_bytes, dirs_removed, dirs_failed).
    The safety gate is re-run on each path immediately before removal,
    because the filesystem may have changed since the scan. Empty folders
    are attempted deepest-first with ``rmdir``, which refuses to remove a
    directory that is no longer empty.
    """
    deleted = failed = freed = 0
    dirs_removed = dirs_failed = 0

    with DELETE_LOG.open("a", encoding="utf-8") as log:
        for f in files:
            path = Path(f["path"])
            try:
                verdict = check_path(path, root=root, explicit=explicit)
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

        for directory in sorted(
            empty_dirs or (), key=lambda p: len(p.parts), reverse=True
        ):
            try:
                relative = str(directory.relative_to(root))
            except ValueError:
                relative = str(directory)
            try:
                verdict = check_path(directory, root=root)
            except OSError as exc:
                dirs_failed += 1
                log.write(log_line("SKIP", relative, str(exc)))
                continue

            if not verdict.safe:
                dirs_failed += 1
                log.write(log_line("SKIP", relative, verdict.reason))
                continue

            try:
                directory.rmdir()
            except OSError as exc:
                dirs_failed += 1
                log.write(log_line("FAIL", relative, str(exc)))
                continue

            dirs_removed += 1
            log.write(log_line("RMDIR", relative))

    return deleted, failed, freed, dirs_removed, dirs_failed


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
    root = resolve_path_arg(args.path)
    if not root.is_dir():
        print(f"Folder does not exist or is not a directory: {root}", file=sys.stderr)
        return None
    return root.resolve()


def cmd_scan(args: argparse.Namespace) -> int:
    root = selected_root(args)
    if root is None:
        return 2
    reporter = progress_reporter()
    result = scan_files(root, review_sort=args.sort, progress=reporter)
    finish_progress(reporter)
    files = candidate_records(result, root)

    if args.json:
        report = {
            "summary": {
                "root": str(root),
                "candidate_count": len(files),
                "reclaimable_bytes": sum(item["size"] for item in files),
                "scanned_bytes": result.scanned_bytes,
                "scanned_file_count": result.scanned_files,
                "review_only_count": len(result.reviewed_files),
                "access_time_note": "Last-access data may be approximate or unchanged on filesystems that disable access-time updates.",
            },
            "priority_groups": {
                category: [entry_record(entry, root) for entry in entries]
                for category, entries in result.candidates.items()
            },
            "review_only_large_files": [entry_record(entry, root) for entry in result.reviewed_files],
            "largest_files": [entry_record(entry, root) for entry in result.large_files],
            "errors": result.errors,
            "empty_folders": [str(d.relative_to(root)) for d in result.empty_dirs],
        }
        print(json.dumps(report, indent=2))
        return 0

    print_summary(result, files, args.top, root)
    return 0


def cmd_size(args: argparse.Namespace) -> int:
    if args.top < 0:
        print("--top must be zero or greater", file=sys.stderr)
        return 2
    if args.depth < 0:
        print("--depth must be zero or greater", file=sys.stderr)
        return 2
    if args.min_size < 0:
        print("--min-size must be zero or greater", file=sys.stderr)
        return 2

    root = resolve_path_arg(args.path)
    if not root.exists():
        print(f"Path does not exist: {root}", file=sys.stderr)
        return 2
    root = root.resolve()

    reporter = progress_reporter()
    report = measure(
        root, top=args.top, depth=args.depth, min_size=args.min_size, progress=reporter
    )
    finish_progress(reporter)

    if args.json:
        payload = {
            "root": str(root),
            "total_bytes": report.total_bytes,
            "total_human": format_size(report.total_bytes),
            "file_count": report.file_count,
            "dir_count": report.dir_count,
            "skipped_count": len(report.errors),
            "errors": report.errors,
            "largest_files": [entry_record(entry, root) for entry in report.largest],
            "subfolders": [
                {
                    "name": sub.name,
                    "size": sub.size,
                    "size_human": format_size(sub.size),
                    "file_count": sub.file_count,
                }
                for sub in report.subfolders
            ],
            "by_extension": [
                {
                    "extension": ext.extension,
                    "size": ext.size,
                    "size_human": format_size(ext.size),
                    "file_count": ext.file_count,
                }
                for ext in report.by_extension
            ],
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Folder: {root}")
    print(
        f"Total size: {format_size(report.total_bytes)} "
        f"({report.total_bytes:,} bytes)"
    )
    print(
        f"Files: {report.file_count:,} · Folders: {report.dir_count:,}"
        + (f" · Skipped: {len(report.errors)}" if report.errors else "")
    )

    if report.largest:
        print(f"\nLargest files (top {len(report.largest)}):")
        for entry in report.largest:
            relative = entry.path.relative_to(root)
            print(f"  {format_size(entry.size):>8}  {relative}")

    if report.subfolders:
        print("\nBy subfolder:")
        for sub in report.subfolders:
            label = "(this folder)" if sub.name == "." else f"{sub.name}/"
            print(
                f"  {format_size(sub.size):>8}  {label}"
                f"  ({sub.file_count:,} file(s))"
            )

    if report.by_extension:
        print("\nBy extension (top 15):")
        for ext in report.by_extension[:15]:
            print(
                f"  {format_size(ext.size):>8}  {ext.extension}"
                f"  ({ext.file_count:,} file(s))"
            )
        if len(report.by_extension) > 15:
            rest = sum(e.size for e in report.by_extension[15:])
            print(f"  {format_size(rest):>8}  ... {len(report.by_extension) - 15} more")

    if len(report.errors) > 1:
        print(f"\n{len(report.errors)} path(s) could not be read; see --json for details.")
    return 0


def cmd_dupes(args: argparse.Namespace) -> int:
    if args.top < 0:
        print("--top must be zero or greater", file=sys.stderr)
        return 2
    if args.min_size < 0:
        print("--min-size must be zero or greater", file=sys.stderr)
        return 2

    root = resolve_path_arg(args.path)
    if not root.exists():
        print(f"Path does not exist: {root}", file=sys.stderr)
        return 2
    root = root.resolve()

    reporter = progress_reporter()
    report = find_duplicates(root, min_size=args.min_size, progress=reporter)
    finish_progress(reporter)

    if args.json:
        payload = {
            "root": str(root),
            "min_size": args.min_size,
            "scanned_files": report.scanned_files,
            "hashed_files": report.hashed_files,
            "group_count": len(report.groups),
            "wasted_bytes": report.wasted_bytes,
            "wasted_human": format_size(report.wasted_bytes),
            "errors": report.errors,
            "groups": [
                {
                    "size": g.size,
                    "size_human": format_size(g.size),
                    "count": len(g.files),
                    "digest": g.digest,
                    "wasted_bytes": g.wasted,
                    "wasted_human": format_size(g.wasted),
                    "files": [str(p.relative_to(root)) for p in g.files],
                }
                for g in report.groups
            ],
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Folder: {root}")
    print(
        f"Duplicate groups: {len(report.groups)} "
        f"(wasted {format_size(report.wasted_bytes)} if you keep one copy)"
    )
    print(
        f"Scanned {report.scanned_files:,} files, hashed {report.hashed_files:,} candidates"
    )

    for group in report.groups[: args.top]:
        print(
            f"\n  {format_size(group.size)} each x{len(group.files)}"
            f" — wasted {format_size(group.wasted)}"
        )
        for path in group.files:
            print(f"    {path.relative_to(root)}")

    if len(report.groups) > args.top:
        rest = sum(g.wasted for g in report.groups[args.top :])
        print(
            f"\n  ... {len(report.groups) - args.top} more group(s),"
            f" {format_size(rest)} wasted"
        )

    if report.errors:
        print(f"\nCould not read {len(report.errors)} path(s).")
    return 0


def cmd_folders(args: argparse.Namespace) -> int:
    folders = known_folders()
    if args.json:
        payload = {
            name: {"path": str(path), "exists": path.exists()}
            for name, path in sorted(folders.items())
        }
        print(json.dumps(payload, indent=2))
        return 0

    width = max(len(name) for name in folders)
    for name, path in sorted(folders.items()):
        status = "exists" if path.exists() else "missing"
        print(f"  {name:<{width}}  {path}  ({status})")
    return 0


def cmd_top(args: argparse.Namespace) -> int:
    if args.limit < 0:
        print("--limit must be zero or greater", file=sys.stderr)
        return 2
    if args.min_size < 0:
        print("--min-size must be zero or greater", file=sys.stderr)
        return 2
    if args.apply and args.json:
        print("--json cannot be combined with --apply", file=sys.stderr)
        return 2

    root = resolve_path_arg(args.path)
    if not root.exists():
        print(f"Path does not exist: {root}", file=sys.stderr)
        return 2
    root = root.resolve()

    reporter = progress_reporter()
    report = top_files(
        root,
        by=args.by,
        limit=args.limit,
        min_size=args.min_size,
        progress=reporter,
    )
    finish_progress(reporter)

    records = [entry_record(entry, root) for entry in report.entries]

    if args.json:
        payload = {
            "root": str(root),
            "by": args.by,
            "limit": args.limit,
            "min_size": args.min_size,
            "scanned_files": report.scanned_files,
            "errors": report.errors,
            "files": records,
            "total_bytes": sum(r["size"] for r in records),
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Folder: {root}")
    if not records:
        print(f"No files matched (by={args.by}, min-size={format_size(args.min_size)}).")
        return 0

    criterion = {"size": "size", "age": "last access (oldest first)", "modified": "last modified (oldest first)"}[args.by]
    preview(records, f"Top files by {criterion}", None)
    if args.by == "age":
        print("Note: last-access times may be approximate on some filesystems.")

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to delete these exact files.")
        return 0

    total = sum(r["size"] for r in records)
    print()
    try:
        answer = input(
            f"Type '{CONFIRMATION_WORD}' to permanently delete these "
            f"{len(records)} file(s), {format_size(total)} total: "
        )
    except (EOFError, KeyboardInterrupt):
        print("\nAborted; nothing deleted.")
        return 1

    if answer.strip() != CONFIRMATION_WORD:
        print("Confirmation failed; nothing deleted.")
        return 1

    deleted, failed, freed, _, _ = delete_files(records, root, explicit=True)
    print(f"\nDeleted {deleted} file(s), freed {format_size(freed)}.")
    print(f"Log: {DELETE_LOG}")
    if failed:
        print(f"{failed} file(s) skipped or failed; see the log for details.")
        return 1
    return 0


def cmd_find(args: argparse.Namespace) -> int:
    if args.min_size < 0:
        print("--min-size must be zero or greater", file=sys.stderr)
        return 2
    if args.apply and args.json:
        print("--json cannot be combined with --apply", file=sys.stderr)
        return 2
    if len(args.query.strip()) < 2:
        print("Search query must be at least 2 characters", file=sys.stderr)
        return 2

    root = resolve_path_arg(args.path)
    if not root.exists():
        print(f"Path does not exist: {root}", file=sys.stderr)
        return 2
    root = root.resolve()

    reporter = progress_reporter()
    try:
        report = search_files(
            root, args.query, min_size=args.min_size, progress=reporter
        )
    except ValueError as exc:
        finish_progress(reporter)
        print(str(exc), file=sys.stderr)
        return 2
    finish_progress(reporter)

    records = [entry_record(entry, root) for entry in report.entries]

    if args.json:
        payload = {
            "root": str(root),
            "query": args.query,
            "min_size": args.min_size,
            "scanned_files": report.scanned_files,
            "errors": report.errors,
            "files": records,
            "total_bytes": sum(r["size"] for r in records),
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Folder: {root}")
    if not records:
        print(f"No files matching {args.query!r} under {root}.")
        return 0

    total = sum(r["size"] for r in records)
    print(f"Matches for {args.query!r}: {len(records)} file(s), {format_size(total)} total:\n")
    for r in records:
        print(f"  {r['size_human']:>8}  {r['relative']}  · last accessed {r['last_accessed'][:10]}")
    print(f"\nTotal: {format_size(total)} ({len(records)} files)")

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to delete these exact files.")
        return 0

    print()
    try:
        answer = input(
            f"Type '{CONFIRMATION_WORD}' to permanently delete these "
            f"{len(records)} file(s), {format_size(total)} total: "
        )
    except (EOFError, KeyboardInterrupt):
        print("\nAborted; nothing deleted.")
        return 1

    if answer.strip() != CONFIRMATION_WORD:
        print("Confirmation failed; nothing deleted.")
        return 1

    deleted, failed, freed, _, _ = delete_files(records, root, explicit=True)
    print(f"\nDeleted {deleted} file(s), freed {format_size(freed)}.")
    print(f"Log: {DELETE_LOG}")
    if failed:
        print(f"{failed} file(s) skipped or failed; see the log for details.")
        return 1
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    root = selected_root(args)
    if root is None:
        return 2
    reporter = progress_reporter()
    result = scan_files(root, progress=reporter)
    finish_progress(reporter)
    files = candidate_records(result, root)
    empty_dirs = result.empty_dirs

    if not files and not empty_dirs:
        print(f"Nothing to clean under {root}.")
        return 0

    print(f"Selected folder: {root}")
    preview(files, "Would delete", args.top)

    if empty_dirs:
        print(f"\nEmpty folders that will be removed ({len(empty_dirs)}):")
        for d in sorted(empty_dirs, key=lambda p: len(p.parts), reverse=True):
            print(f"  {d.relative_to(root)}")

    if not args.apply:
        print("\nDry-run only. Re-run with --apply to delete.")
        return 0

    print()
    try:
        answer = input(
            f"Type '{CONFIRMATION_WORD}' to permanently delete all "
            f"{len(files)} file(s) and {len(empty_dirs)} empty folder(s) "
            f"under {root}: "
        )
    except (EOFError, KeyboardInterrupt):
        print("\nAborted; nothing deleted.")
        return 1

    if answer.strip() != CONFIRMATION_WORD:
        print("Confirmation failed; nothing deleted.")
        return 1

    deleted, failed, freed, dirs_removed, dirs_failed = delete_files(
        files, root, empty_dirs
    )
    print(f"\nDeleted {deleted} file(s), freed {format_size(freed)}.")
    if dirs_removed or dirs_failed:
        print(f"Removed {dirs_removed} empty folder(s).")
    print(f"Log: {DELETE_LOG}")
    if failed or dirs_failed:
        print(
            f"{failed + dirs_failed} item(s) skipped or failed; "
            "see the log for details."
        )
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="diskwise",
        description="Measure folder sizes and safely clean eligible caches under a selected folder.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"diskwise {__version__}",
        help="show the Diskwise version and exit",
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
    scan.add_argument(
        "--sort",
        choices=["age", "size"],
        default="age",
        help="order of the large-files review list: age=oldest accessed first (default), size=largest first",
    )
    scan.set_defaults(func=cmd_scan)

    size = subparsers.add_parser(
        "size",
        help="report the total size of a file or folder (read-only)",
    )
    size.add_argument(
        "path",
        nargs="?",
        default=str(HOME),
        metavar="PATH",
        help="file or folder to measure (default: Termux home)",
    )
    size.add_argument(
        "--top",
        type=int,
        metavar="N",
        default=10,
        help="how many of the largest files to list (default: 10)",
    )
    size.add_argument(
        "--depth",
        type=int,
        metavar="N",
        default=1,
        help="subfolder breakdown depth: 0=none, 1=immediate children, 2+=deeper (default: 1)",
    )
    size.add_argument(
        "--min-size",
        type=parse_size_arg,
        metavar="SIZE",
        default=0,
        help="only show subfolders with total size >= SIZE, e.g. 10MB (default: 0)",
    )
    size.add_argument(
        "--json",
        action="store_true",
        help="output machine-readable JSON",
    )
    size.set_defaults(func=cmd_size)

    dupes = subparsers.add_parser(
        "dupes",
        help="find duplicate files by content (read-only)",
    )
    dupes.add_argument(
        "path",
        nargs="?",
        default=str(HOME),
        metavar="PATH",
        help="folder to search (default: Termux home)",
    )
    dupes.add_argument(
        "--min-size",
        type=parse_size_arg,
        metavar="SIZE",
        default=1024 * 1024,
        help="ignore files smaller than SIZE, e.g. 10MB (default: 1MB)",
    )
    dupes.add_argument(
        "--top",
        type=int,
        metavar="N",
        default=20,
        help="how many duplicate groups to list (default: 20)",
    )
    dupes.add_argument(
        "--json",
        action="store_true",
        help="output machine-readable JSON",
    )
    dupes.set_defaults(func=cmd_dupes)

    folders_cmd = subparsers.add_parser(
        "folders",
        help="list well-known folder shortcuts and where they point",
    )
    folders_cmd.add_argument(
        "--json",
        action="store_true",
        help="output machine-readable JSON",
    )
    folders_cmd.set_defaults(func=cmd_folders)

    top = subparsers.add_parser(
        "top",
        help="preview or delete the largest/oldest files in a folder",
    )
    top.add_argument(
        "path",
        nargs="?",
        default=str(HOME),
        metavar="PATH",
        help="folder to search (default: Termux home)",
    )
    top.add_argument(
        "--by",
        choices=["size", "age", "modified"],
        default="size",
        help="size=largest first, age=least recently accessed first, modified=oldest modified first (default: size)",
    )
    top.add_argument(
        "--limit",
        type=int,
        metavar="N",
        default=10,
        help="how many files to select (default: 10)",
    )
    top.add_argument(
        "--min-size",
        type=parse_size_arg,
        metavar="SIZE",
        default=0,
        help="ignore files smaller than SIZE, e.g. 10MB (default: 0)",
    )
    top.add_argument(
        "--apply",
        action="store_true",
        help="actually delete the listed files after typed confirmation (default is a dry run)",
    )
    top.add_argument(
        "--json",
        action="store_true",
        help="output the selection as JSON (cannot be combined with --apply)",
    )
    top.set_defaults(func=cmd_top)

    find = subparsers.add_parser(
        "find",
        help="search files by name and optionally delete the matches",
    )
    find.add_argument(
        "query",
        metavar="QUERY",
        help="name to search for, e.g. \"Mr Robot\" (case/dots-insensitive)",
    )
    find.add_argument(
        "path",
        nargs="?",
        default=str(HOME),
        metavar="PATH",
        help="folder to search (default: Termux home; aliases like downloads work)",
    )
    find.add_argument(
        "--min-size",
        type=parse_size_arg,
        metavar="SIZE",
        default=0,
        help="ignore files smaller than SIZE, e.g. 10MB (default: 0)",
    )
    find.add_argument(
        "--apply",
        action="store_true",
        help="actually delete the matching files after typed confirmation (default is a dry run)",
    )
    find.add_argument(
        "--json",
        action="store_true",
        help="output the matches as JSON (cannot be combined with --apply)",
    )
    find.set_defaults(func=cmd_find)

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


def configure_output_streams() -> None:
    """Best-effort UTF-8 output streams.

    Windows consoles default to a legacy code page (e.g. cp1252), which
    cannot encode characters such as "·" used in reports. Redirected or
    replaced streams (pipes, test doubles) may not support reconfiguring;
    those are left untouched.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    configure_output_streams()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:
        # Downstream reader (e.g. `| head`) closed early; exit quietly.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError:
            pass  # not fatal; the process is exiting anyway
        return 0


if __name__ == "__main__":
    sys.exit(main())
