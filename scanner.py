"""Read-only scanning for Diskwise.

Walks the Termux home once, classifying files into deletion *candidates*
and report-only findings. Nothing is deleted or modified here; the safety
gate (:mod:`safety`) decides later whether a candidate may actually go.
"""

from __future__ import annotations

import hashlib
import heapq
import itertools
import os
import re
import stat as stat_module
import time
from dataclasses import dataclass, field
from pathlib import Path

from safety import HOME, PROTECTED_NAMES

CATEGORY_PYTHON_CACHE = "python-cache"
CATEGORY_HOME_CACHE = "home-cache"
CATEGORY_TEMP = "stale-temp"
CATEGORY_LOGS = "stale-logs"

PYTHON_CACHE_NAME = "__pycache__"
PYC_SUFFIX = ".pyc"
HOME_CACHE_NAME = ".cache"
TEMP_SUFFIXES = frozenset({".tmp"})
LOG_SUFFIXES = frozenset({".log"})

STALE_AGE_SECONDS = 7 * 24 * 60 * 60
LARGE_FILE_BYTES = 10 * 1024 * 1024
LARGE_FILE_LIMIT = 20

# Directories we never descend into: delete-guarded locations plus the
# shared-storage symlink. Scanning them would be pointless or misleading.
_SKIP_DIRS = PROTECTED_NAMES


@dataclass(frozen=True)
class FileEntry:
    """A single scanned file."""

    path: Path
    size: int
    mtime: float
    atime: float
    category: str


@dataclass
class ScanResult:
    """Everything a scan found, without changing anything on disk."""

    candidates: dict[str, list[FileEntry]] = field(default_factory=dict)
    empty_dirs: list[Path] = field(default_factory=list)
    large_files: list[FileEntry] = field(default_factory=list)
    reviewed_files: list[FileEntry] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    # Totals for the regular files this walk actually visited. Protected
    # directories are pruned, so this is not a full folder size — use
    # measure() for an honest total.
    scanned_bytes: int = 0
    scanned_files: int = 0

    def category_size(self, category: str) -> int:
        return sum(entry.size for entry in self.candidates.get(category, ()))

    def reclaimable_bytes(self) -> int:
        return sum(self.category_size(name) for name in self.candidates)


def _classify(
    relative: Path, path: Path, stale_before: float, mtime: float
) -> str | None:
    """Return the candidate category for ``path``, or ``None`` to ignore it."""
    # Case-insensitive: Windows/macOS tools may produce "FILE.PYC" etc.
    suffix = path.suffix.lower()
    lowered_parts = {part.lower() for part in relative.parts}
    if PYTHON_CACHE_NAME in lowered_parts or suffix == PYC_SUFFIX:
        return CATEGORY_PYTHON_CACHE

    if HOME_CACHE_NAME in lowered_parts:
        return CATEGORY_HOME_CACHE

    if suffix in TEMP_SUFFIXES or suffix in LOG_SUFFIXES:
        if mtime >= stale_before:
            return None  # recent files are exempt
        return CATEGORY_TEMP if suffix in TEMP_SUFFIXES else CATEGORY_LOGS

    return None


def scan(
    root: Path = HOME,
    *,
    now: float | None = None,
    stale_age: int = STALE_AGE_SECONDS,
    large_min_bytes: int = LARGE_FILE_BYTES,
    large_limit: int = LARGE_FILE_LIMIT,
    review_sort: str = "age",
    progress=None,
    progress_interval: int = 1000,
) -> ScanResult:
    """Scan ``root`` recursively and classify what could be cleaned.

    Read-only: only statistics are collected. Errors are recorded and
    skipped rather than aborting the whole scan.

    ``review_sort`` orders the review-only large files: ``"age"`` (oldest
    last-accessed first, the default) or ``"size"`` (largest first).
    """
    if review_sort not in ("age", "size"):
        raise ValueError(f"review_sort must be 'age' or 'size', got {review_sort!r}")
    root = Path(root).expanduser().resolve()
    current_time = time.time() if now is None else now
    stale_before = current_time - stale_age
    result = ScanResult(candidates={})
    large: list[FileEntry] = []
    reviewed: list[FileEntry] = []

    def on_error(error: OSError) -> None:
        result.errors.append(
            f"{error.filename}: {error.strerror or error}"
        )

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        directory = Path(dirpath)

        # Empty-directory detection must use the *unfiltered* listing: a
        # directory holding only protected entries (e.g. a lone .git) is
        # not empty and deleting it would destroy that content.
        really_empty = not dirnames and not filenames

        # Never follow symlinked directories and never descend into
        # protected locations.
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name.lower() not in _SKIP_DIRS
            and not (directory / name).is_symlink()
        )

        if really_empty and directory != root:
            try:
                old_enough = directory.stat().st_mtime < stale_before
            except OSError as exc:
                result.errors.append(f"{directory}: {exc}")
            else:
                if old_enough:
                    result.empty_dirs.append(directory)

        for filename in sorted(filenames):
            path = directory / filename
            try:
                stat = path.stat(follow_symlinks=False)
            except OSError as exc:
                result.errors.append(f"{path}: {exc}")
                continue
            if stat_module.S_ISLNK(stat.st_mode):
                continue

            result.scanned_bytes += stat.st_size
            result.scanned_files += 1
            if (
                progress is not None
                and progress_interval > 0
                and result.scanned_files % progress_interval == 0
            ):
                progress(result.scanned_files)

            relative = path.relative_to(root)
            category = _classify(relative, path, stale_before, stat.st_mtime)
            entry = FileEntry(
                path, stat.st_size, stat.st_mtime, stat.st_atime, category or ""
            )
            if category:
                result.candidates.setdefault(category, []).append(entry)
            else:
                reviewed.append(entry)
            if stat.st_size >= large_min_bytes:
                large.append(entry)

    large.sort(key=lambda item: item.size, reverse=True)
    result.large_files = large[:large_limit]
    # Access times are best-effort: Android filesystems may disable updates.
    # Large personal files are surfaced for review, never as cleanup targets.
    if review_sort == "size":
        reviewed.sort(key=lambda item: (-item.size, item.atime))
    else:
        reviewed.sort(key=lambda item: (item.atime, -item.size))
    result.reviewed_files = [
        item for item in reviewed if item.size >= large_min_bytes
    ][:large_limit]
    return result


@dataclass
class SubfolderTotal:
    """Aggregated size of everything under one immediate subfolder."""

    name: str
    size: int = 0
    file_count: int = 0


@dataclass
class ExtensionTotal:
    """Aggregated size of files sharing one extension."""

    extension: str
    size: int = 0
    file_count: int = 0


@dataclass
class SizeReport:
    """A size-only measurement of a file or folder. Read-only."""

    root: Path
    total_bytes: int = 0
    file_count: int = 0
    dir_count: int = 0
    largest: list[FileEntry] = field(default_factory=list)
    subfolders: list[SubfolderTotal] = field(default_factory=list)
    by_extension: list[ExtensionTotal] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def measure(
    root: Path,
    *,
    top: int = 10,
    depth: int = 1,
    min_size: int = 0,
    progress=None,
    progress_interval: int = 1000,
) -> SizeReport:
    """Measure the apparent size of ``root`` (a file or folder).

    Unlike :func:`scan`, this is a pure size report: it counts everything
    reachable under the root — including protected directories such as
    ``.git`` or ``node_modules`` — because the deletion safety rules govern
    *removing* files, not *measuring* them. Symlinked directories are never
    descended into (their targets are not double-counted); a symlink itself
    contributes only its own ``lstat`` size. Unreadable paths are recorded
    in ``errors`` and skipped rather than aborting the measurement.

    ``depth`` controls how many levels of subfolders to aggregate separately:
    1 = immediate children only (default), 0 = no breakdown, 2+ = deeper.
    ``min_size`` omits subfolders whose total size is smaller.
    """
    root = Path(root).expanduser().resolve()
    report = SizeReport(root=root)

    try:
        root_stat = root.stat()
    except OSError as exc:
        report.errors.append(f"{root}: {exc}")
        return report

    if not stat_module.S_ISDIR(root_stat.st_mode):
        entry = FileEntry(
            root, root_stat.st_size, root_stat.st_mtime, root_stat.st_atime, ""
        )
        report.total_bytes = entry.size
        report.file_count = 1
        if top > 0:
            report.largest = [entry]
        if entry.size >= min_size:
            ext = entry.path.suffix.lower() or "(no extension)"
            report.by_extension = [
                ExtensionTotal(extension=ext, size=entry.size, file_count=1)
            ]
        return report

    # Min-heap of the largest files seen so far, bounded by ``top`` so a
    # huge folder does not need a list of every file in memory.
    heap: list[tuple[int, int, FileEntry]] = []
    counter = itertools.count()

    def consider(entry: FileEntry) -> None:
        if top <= 0:
            return
        item = (entry.size, next(counter), entry)
        if len(heap) < top:
            heapq.heappush(heap, item)
        elif entry.size > heap[0][0]:
            heapq.heapreplace(heap, item)

    # Subfolder aggregation keyed by the relative path from root,
    # truncated to ``depth`` components.
    subfolder_map: dict[str, SubfolderTotal] = {}
    extension_map: dict[str, ExtensionTotal] = {}

    def on_error(error: OSError) -> None:
        report.errors.append(f"{error.filename}: {error.strerror or error}")

    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        directory = Path(dirpath)
        if directory != root:
            report.dir_count += 1

        # Never descend into symlinked directories; everything else counts.
        dirnames[:] = [
            name for name in dirnames if not (directory / name).is_symlink()
        ]

        # Determine aggregation key for files in this directory.
        rel = directory.relative_to(root)
        if depth <= 0:
            key = "."
        else:
            components = rel.parts[:depth]
            key = "." if not components else "/".join(components)

        sub: SubfolderTotal | None = None

        for filename in filenames:
            path = directory / filename
            try:
                stat = path.stat(follow_symlinks=False)
            except OSError as exc:
                report.errors.append(f"{path}: {exc}")
                continue

            report.total_bytes += stat.st_size
            report.file_count += 1
            if (
                progress is not None
                and progress_interval > 0
                and report.file_count % progress_interval == 0
            ):
                progress(report.file_count)

            # Created lazily so completely empty directories never appear
            # as 0-byte rows in the breakdown.
            if sub is None:
                sub = subfolder_map.setdefault(key, SubfolderTotal(name=key))
            sub.size += stat.st_size
            sub.file_count += 1

            ext = path.suffix.lower() or "(no extension)"
            ext_total = extension_map.setdefault(
                ext, ExtensionTotal(extension=ext)
            )
            ext_total.size += stat.st_size
            ext_total.file_count += 1

            consider(
                FileEntry(
                    path, stat.st_size, stat.st_mtime, stat.st_atime, ""
                )
            )

    report.largest = sorted(
        (entry for _, _, entry in heap), key=lambda item: item.size, reverse=True
    )

    # Filter and sort subfolders by size.
    filtered = [s for s in subfolder_map.values() if s.size >= min_size]
    filtered.sort(key=lambda sub: sub.size, reverse=True)
    report.subfolders = filtered

    filtered_ext = [e for e in extension_map.values() if e.size >= min_size]
    filtered_ext.sort(key=lambda e: e.size, reverse=True)
    report.by_extension = filtered_ext
    return report


@dataclass
class DuplicateGroup:
    """Files with identical size and identical content hash."""

    size: int
    digest: str
    files: list[Path]

    @property
    def wasted(self) -> int:
        """Bytes reclaimable by keeping one copy."""
        return self.size * (len(self.files) - 1)


@dataclass
class DuplicateReport:
    root: Path
    groups: list[DuplicateGroup] = field(default_factory=list)
    scanned_files: int = 0
    hashed_files: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def wasted_bytes(self) -> int:
        return sum(group.wasted for group in self.groups)


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_duplicates(
    root: Path,
    *,
    min_size: int = 1024 * 1024,
    progress=None,
    progress_interval: int = 1000,
) -> DuplicateReport:
    """Find duplicate files under ``root`` (read-only).

    Two phases keep this cheap on large folders: files are first bucketed
    by size (only buckets with collisions proceed), then just those files
    are hashed. Symlinked directories are never descended into and symlink
    files are skipped, so a file is never reported twice via a link.
    """
    root = Path(root).expanduser().resolve()
    report = DuplicateReport(root=root)

    try:
        root_stat = root.stat()
    except OSError as exc:
        report.errors.append(f"{root}: {exc}")
        return report

    if not stat_module.S_ISDIR(root_stat.st_mode):
        report.scanned_files = 1
        return report

    by_size: dict[int, list[Path]] = {}

    def on_error(error: OSError) -> None:
        report.errors.append(f"{error.filename}: {error.strerror or error}")

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        directory = Path(dirpath)
        dirnames[:] = sorted(
            name for name in dirnames if not (directory / name).is_symlink()
        )
        for filename in sorted(filenames):
            path = directory / filename
            try:
                stat = path.stat(follow_symlinks=False)
            except OSError as exc:
                report.errors.append(f"{path}: {exc}")
                continue
            if stat_module.S_ISLNK(stat.st_mode):
                continue
            report.scanned_files += 1
            if (
                progress is not None
                and progress_interval > 0
                and report.scanned_files % progress_interval == 0
            ):
                progress(report.scanned_files)
            if stat.st_size >= min_size and stat.st_size > 0:
                by_size.setdefault(stat.st_size, []).append(path)

    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_digest: dict[str, list[Path]] = {}
        for path in paths:
            try:
                digest = _hash_file(path)
            except OSError as exc:
                report.errors.append(f"{path}: {exc}")
                continue
            report.hashed_files += 1
            by_digest.setdefault(digest, []).append(path)
        for digest, dupes in by_digest.items():
            if len(dupes) > 1:
                report.groups.append(
                    DuplicateGroup(size=size, digest=digest, files=sorted(dupes))
                )

    report.groups.sort(key=lambda g: (g.wasted, g.size), reverse=True)
    return report


@dataclass
class TopReport:
    """The largest/oldest files under a root, for the ``top`` command."""

    root: Path
    by: str
    entries: list[FileEntry] = field(default_factory=list)
    scanned_files: int = 0
    errors: list[str] = field(default_factory=list)


def top_files(
    root: Path,
    *,
    by: str = "size",
    limit: int = 10,
    min_size: int = 0,
    progress=None,
    progress_interval: int = 1000,
) -> TopReport:
    """Select the top ``limit`` files under ``root`` by size or recency.

    ``by="size"`` picks the largest; ``by="age"`` the least recently
    accessed (oldest atime); ``by="modified"`` the oldest modification.
    Files must pass the safety gate in explicit mode: protected
    directories/files and symlinks are always excluded, but the suffix
    veto is lifted because the caller reviews and confirms the exact
    list before anything is deleted.
    """
    if by not in ("size", "age", "modified"):
        raise ValueError(f"by must be 'size', 'age' or 'modified', got {by!r}")
    if limit < 0:
        raise ValueError("limit must be zero or greater")

    from safety import check_path

    root = Path(root).expanduser().resolve()
    report = TopReport(root=root, by=by)

    try:
        root_stat = root.stat()
    except OSError as exc:
        report.errors.append(f"{root}: {exc}")
        return report

    if not stat_module.S_ISDIR(root_stat.st_mode):
        report.scanned_files = 1
        if root_stat.st_size >= min_size and check_path(
            root, root=root.parent, explicit=True
        ).safe:
            report.entries = [
                FileEntry(
                    root,
                    root_stat.st_size,
                    root_stat.st_mtime,
                    root_stat.st_atime,
                    "",
                )
            ]
        return report

    candidates: list[FileEntry] = []

    def on_error(error: OSError) -> None:
        report.errors.append(f"{error.filename}: {error.strerror or error}")

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        directory = Path(dirpath)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name.lower() not in _SKIP_DIRS
            and not (directory / name).is_symlink()
        )
        for filename in sorted(filenames):
            path = directory / filename
            try:
                stat = path.stat(follow_symlinks=False)
            except OSError as exc:
                report.errors.append(f"{path}: {exc}")
                continue
            if stat_module.S_ISLNK(stat.st_mode):
                continue
            report.scanned_files += 1
            if (
                progress is not None
                and progress_interval > 0
                and report.scanned_files % progress_interval == 0
            ):
                progress(report.scanned_files)
            if stat.st_size < min_size:
                continue
            # Shallow check: the walk pruned symlinked/protected dirs and
            # root is resolved, so ancestors are known-real. Deletion
            # re-verifies with the deep check.
            if not check_path(path, deep=False, root=root, explicit=True).safe:
                continue
            candidates.append(
                FileEntry(path, stat.st_size, stat.st_mtime, stat.st_atime, "")
            )

    if by == "size":
        candidates.sort(key=lambda e: (-e.size, e.atime))
    elif by == "age":
        candidates.sort(key=lambda e: (e.atime, -e.size))
    else:  # modified
        candidates.sort(key=lambda e: (e.mtime, -e.size))
    report.entries = candidates[:limit]
    return report


@dataclass
class SearchReport:
    """Files matching a name search under a root."""

    root: Path
    query: str
    entries: list[FileEntry] = field(default_factory=list)
    scanned_files: int = 0
    errors: list[str] = field(default_factory=list)


def _normalize_name(text: str) -> str:
    """Lowercase and fold separators/dots/dashes to single spaces.

    ``Mr.Robot.S01E01.mkv`` becomes ``mr robot s01e01 mkv`` so a query
    typed the way a human would say it ("mr robot") matches file naming
    used by releases.
    """
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def search_files(
    root: Path,
    query: str,
    *,
    min_size: int = 0,
    progress=None,
    progress_interval: int = 1000,
) -> SearchReport:
    """Find files under ``root`` whose relative path matches ``query``.

    Matching is case-insensitive and separator-insensitive: every word
    of the normalized query must appear in the normalized relative
    path, in any order. Files inside a matching folder therefore match
    too (e.g. episodes under ``Mr Robot/``). The same explicit-mode
    safety gate as :func:`top_files` applies: protected directories
    and files, symlinks, and outside-root paths are always excluded.
    """
    normalized_query = _normalize_name(query)
    if len(normalized_query) < 2:
        raise ValueError("query must be at least 2 characters")

    from safety import check_path

    root = Path(root).expanduser().resolve()
    report = SearchReport(root=root, query=query)
    tokens = normalized_query.split()

    try:
        root_stat = root.stat()
    except OSError as exc:
        report.errors.append(f"{root}: {exc}")
        return report

    if not stat_module.S_ISDIR(root_stat.st_mode):
        report.scanned_files = 1
        if root_stat.st_size >= min_size and all(
            token in _normalize_name(root.name) for token in tokens
        ):
            if check_path(root, root=root.parent, explicit=True).safe:
                report.entries = [
                    FileEntry(
                        root,
                        root_stat.st_size,
                        root_stat.st_mtime,
                        root_stat.st_atime,
                        "",
                    )
                ]
        return report

    matches: list[FileEntry] = []

    def on_error(error: OSError) -> None:
        report.errors.append(f"{error.filename}: {error.strerror or error}")

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_error, followlinks=False
    ):
        directory = Path(dirpath)
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name.lower() not in _SKIP_DIRS
            and not (directory / name).is_symlink()
        )
        for filename in sorted(filenames):
            path = directory / filename
            try:
                stat = path.stat(follow_symlinks=False)
            except OSError as exc:
                report.errors.append(f"{path}: {exc}")
                continue
            if stat_module.S_ISLNK(stat.st_mode):
                continue
            report.scanned_files += 1
            if (
                progress is not None
                and progress_interval > 0
                and report.scanned_files % progress_interval == 0
            ):
                progress(report.scanned_files)
            if stat.st_size < min_size:
                continue
            normalized_path = _normalize_name(str(path.relative_to(root)))
            if not all(token in normalized_path for token in tokens):
                continue
            if not check_path(path, deep=False, root=root, explicit=True).safe:
                continue
            matches.append(
                FileEntry(path, stat.st_size, stat.st_mtime, stat.st_atime, "")
            )

    matches.sort(key=lambda e: str(e.path.relative_to(root)).lower())
    report.entries = matches
    return report
