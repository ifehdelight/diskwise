"""Safety rules for Diskwise.

Every deletion candidate must pass :func:`check_path`. The rules are
deliberately conservative: a path must live inside an allowed root, must
not be (or pass through) a protected location, must not be a symlink, and
must not look like source code, configuration, user data or a live
database file.

:func:`is_recent_temp_file` adds the "in use" rule: temp/log files
modified within the exemption window are never nominated, so the cleaner
does not race a running program for its own log.

The scanner only *nominates* files; this module is the second, independent
gate that can veto anything before deletion is ever considered.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home().resolve()

# Each scan supplies one explicit root; the home remains the default root.

# Directory names that are never deleted, wherever they appear.
PROTECTED_NAMES = frozenset(
    {
        ".git",
        ".gnupg",
        ".ssh",
        ".ssh2",
        ".venv",
        "bin",
        "env",
        "node_modules",
        "storage",
        "venv",
    }
)

# Individual files that are never deleted: shell/profile config, user
# history, project metadata and the cleaner's own log.
PROTECTED_FILES = frozenset(
    {
        ".bash_history",
        ".bash_profile",
        ".bashrc",
        ".dockerignore",
        ".env",
        ".gitattributes",
        ".gitconfig",
        ".gitignore",
        ".lesshst",
        ".npmignore",
        ".phone-cleaner.log",
        ".diskwise.log",
        ".filewise.log",  # legacy name, still protected after the rename
        ".profile",
        ".python_history",
        ".tmux.conf",
        ".zshrc",
        "COPYING",
        "Dockerfile",
        "LICENSE",
        "LICENCE",
        "Makefile",
        "NOTICE",
        "PKG-INFO",
        "Procfile",
    }
)

# Lower-cased copy for matching on case-insensitive filesystems
# (Windows NTFS, default macOS APFS), where "LICENSE", "License" and
# "license" are the same file.
PROTECTED_FILES_LOWER = frozenset(name.lower() for name in PROTECTED_FILES)

# File extensions that indicate source code, configuration, user data,
# documents, web assets or live database files. They are protected outside
# recognised cache directories.
PROTECTED_SUFFIXES = frozenset(
    {
        # source code
        ".c",
        ".cjs",
        ".cpp",
        ".cs",
        ".go",
        ".h",
        ".java",
        ".js",
        ".jsx",
        ".mjs",
        ".php",
        ".prisma",
        ".py",
        ".rb",
        ".rs",
        ".scala",
        ".scm",
        ".sh",
        ".swift",
        ".ts",
        ".tsx",
        ".vue",
        ".wasm",
        # configuration and project metadata
        ".cfg",
        ".conf",
        ".env",
        ".ini",
        ".json",
        ".lock",
        ".properties",
        ".toml",
        ".webmanifest",
        ".yaml",
        ".yml",
        # documents and markup
        ".css",
        ".htm",
        ".html",
        ".less",
        ".md",
        ".pdf",
        ".rst",
        ".sass",
        ".scss",
        ".txt",
        ".xml",
        # data and databases — live -wal/-shm/-journal files must never be
        # unlinked while their database may be open
        ".db",
        ".db-journal",
        ".db-shm",
        ".db-wal",
        ".sql",
        ".sqlite",
        ".sqlite-shm",
        ".sqlite-wal",
        ".sqlite3",
        ".sqlite3-shm",
        ".sqlite3-wal",
        # images, fonts and media
        ".aac",
        ".avif",
        ".avi",
        ".flac",
        ".gif",
        ".heic",
        ".heif",
        ".m4a",
        ".mkv",
        ".mov",
        ".mp3",
        ".mp4",
        ".mpeg",
        ".mpg",
        ".ico",
        ".jpeg",
        ".jpg",
        ".otf",
        ".png",
        ".svg",
        ".ttf",
        ".wav",
        ".webm",
        ".webp",
        ".woff",
        ".woff2",
    }
)

# Directories whose entire contents are understood as disposable cache,
# so the suffix rule above does not apply inside them.
CACHE_DIR_NAMES = frozenset({".cache", "__pycache__"})

# Temp/log files touched within this window are assumed to be in active use.
RECENT_EXEMPTION_DAYS = 7
TEMP_LOG_SUFFIXES = frozenset({".log", ".pid", ".temp", ".tmp"})


@dataclass(frozen=True)
class Verdict:
    """Result of a safety check, with a human-readable explanation."""

    safe: bool
    reason: str


def is_inside_allowed_root(path: Path, root: Path = HOME) -> bool:
    """True when ``path`` (already resolved) lives under the selected root."""
    root = root.resolve()
    return path == root or root in path.parents


def is_inside_cache_dir(relative: Path) -> bool:
    """True when any component of ``relative`` names a cache directory."""
    return not CACHE_DIR_NAMES.isdisjoint(part.lower() for part in relative.parts)


def is_recent_temp_file(path: Path, now: float | None = None) -> bool:
    """True when ``path`` is a temp/log file modified within the window.

    ``now`` is injectable for tests. If the file cannot be stat'ed it is
    treated as in use, because deleting something we cannot inspect is the
    less reversible mistake.
    """
    if path.suffix.lower() not in TEMP_LOG_SUFFIXES:
        return False
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return True
    current = time.time() if now is None else now
    return current - mtime < RECENT_EXEMPTION_DAYS * 86_400


def check_path(
    path: Path, deep: bool = True, root: Path = HOME, explicit: bool = False
) -> Verdict:
    """Decide whether ``path`` is even eligible for deletion.

    Order matters:
    1. symlinks are rejected outright (never followed, never removed) —
       both the path itself and any symlinked ancestor;
    2. the resolved path must stay inside an allowed root;
    3. protected directory names veto everything below them;
    4. protected file names and source/config/data suffixes veto the file
       itself, unless it sits inside a recognised cache directory.

    ``explicit=True`` drops only the suffix veto in rule 4. It exists for
    the ``top`` command, where the user reviews the exact file list before
    confirming; every other protection (symlinks, protected directories,
    protected file names, outside-root) still applies.

    ``deep=False`` skips the symlink-ancestor walk and path resolution.
    Only use it when the caller already knows every ancestor is a real
    directory — e.g. a walk that prunes symlinked directories. Deletion
    must always use the default deep check.
    """
    raw_root = root
    root = root.resolve()
    if path.is_symlink():
        return Verdict(False, "symlink: never followed or deleted")

    if deep:
        # A symlinked ancestor could otherwise redirect a deletion to a
        # path that only *looks* eligible. Refuse to walk through any.
        # Stop at the selected root in either spelling: callers may pass
        # an unresolved root (e.g. macOS /var/..., which resolves to
        # /private/var/...), and path parents may use either form.
        for parent in (path, *path.parents):
            if parent == root or parent == raw_root:
                break
            if parent.is_symlink():
                return Verdict(False, "symlink in path: never followed")
        candidate = path.resolve(strict=False)
    else:
        candidate = path

    if not is_inside_allowed_root(candidate, root):
        return Verdict(False, "outside selected root")

    try:
        relative = candidate.relative_to(root)
    except ValueError:  # exhausted by the root check, kept for clarity
        return Verdict(False, "outside selected root")

    if not relative.parts:
        return Verdict(False, "the selected root itself")

    # Case-insensitive matching: Windows and default macOS filesystems do
    # not preserve case, so "Node_Modules" must protect like "node_modules".
    if not PROTECTED_NAMES.isdisjoint(part.lower() for part in relative.parts):
        return Verdict(False, "inside a protected directory")

    if candidate.name.lower() in PROTECTED_FILES_LOWER:
        return Verdict(False, "protected configuration file")

    inside_cache = is_inside_cache_dir(relative)
    if not explicit and not inside_cache and candidate.suffix.lower() in PROTECTED_SUFFIXES:
        return Verdict(False, "protected file type")

    return Verdict(True, "eligible")
