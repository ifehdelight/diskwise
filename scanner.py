"""Read-only scanning for Filewise.

Walks the Termux home once, classifying files into deletion *candidates*
and report-only findings. Nothing is deleted or modified here; the safety
gate (:mod:`safety`) decides later whether a candidate may actually go.
"""

from __future__ import annotations

import os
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

    def category_size(self, category: str) -> int:
        return sum(entry.size for entry in self.candidates.get(category, ()))

    def reclaimable_bytes(self) -> int:
        return sum(self.category_size(name) for name in self.candidates)


def _classify(
    relative: Path, path: Path, stale_before: float, mtime: float
) -> str | None:
    """Return the candidate category for ``path``, or ``None`` to ignore it."""
    if PYTHON_CACHE_NAME in relative.parts or path.suffix == PYC_SUFFIX:
        return CATEGORY_PYTHON_CACHE

    if HOME_CACHE_NAME in relative.parts:
        return CATEGORY_HOME_CACHE

    if path.suffix in TEMP_SUFFIXES or path.suffix in LOG_SUFFIXES:
        if mtime >= stale_before:
            return None  # recent files are exempt
        return (
            CATEGORY_TEMP if path.suffix in TEMP_SUFFIXES else CATEGORY_LOGS
        )

    return None


def scan(
    root: Path = HOME,
    *,
    now: float | None = None,
    stale_age: int = STALE_AGE_SECONDS,
    large_min_bytes: int = LARGE_FILE_BYTES,
    large_limit: int = LARGE_FILE_LIMIT,
) -> ScanResult:
    """Scan ``root`` recursively and classify what could be cleaned.

    Read-only: only statistics are collected. Errors are recorded and
    skipped rather than aborting the whole scan.
    """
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
            if name not in _SKIP_DIRS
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
    reviewed.sort(key=lambda item: (item.atime, -item.size))
    result.reviewed_files = [
        item for item in reviewed if item.size >= large_min_bytes
    ][:large_limit]
    return result
