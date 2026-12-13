"""Safety rules for phone-cleaner.

Every deletion candidate must pass :func:`check_path`. The rules are
deliberately conservative: a path must live inside an allowed root, must
not be (or pass through) a protected location, must not be a symlink, and
must not look like source code, configuration or project metadata.

The scanner only *nominates* files; this module is the second, independent
gate that can veto anything before deletion is ever considered.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

HOME = Path.home().resolve()

# v1 scope: the Termux home only. Shared storage is reachable through a
# symlink inside home, but it is explicitly blocked below.
ALLOWED_ROOTS: tuple[Path, ...] = (HOME,)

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

# Individual files that are never deleted (shell/profile config).
PROTECTED_FILES = frozenset(
    {
        ".bash_profile",
        ".bashrc",
        ".gitconfig",
        ".profile",
        ".tmux.conf",
        ".zshrc",
    }
)

# File extensions that indicate source code, configuration or user data.
# They are protected outside recognised cache directories.
PROTECTED_SUFFIXES = frozenset(
    {
        ".c",
        ".cfg",
        ".conf",
        ".cpp",
        ".db",
        ".go",
        ".h",
        ".ini",
        ".java",
        ".js",
        ".json",
        ".jsx",
        ".lock",
        ".md",
        ".py",
        ".rb",
        ".rs",
        ".sh",
        ".sqlite",
        ".sqlite3",
        ".toml",
        ".ts",
        ".tsx",
        ".txt",
        ".yaml",
        ".yml",
    }
)

# Directories whose entire contents are understood as disposable cache,
# so the suffix rule above does not apply inside them.
CACHE_DIR_NAMES = frozenset({".cache", "__pycache__"})


@dataclass(frozen=True)
class Verdict:
    """Result of a safety check, with a human-readable explanation."""

    safe: bool
    reason: str


def is_inside_allowed_root(path: Path) -> bool:
    """True when ``path`` (already resolved) lives under an allowed root."""
    return any(path == root or root in path.parents for root in ALLOWED_ROOTS)


def is_inside_cache_dir(relative: Path) -> bool:
    """True when any component of ``relative`` names a cache directory."""
    return not CACHE_DIR_NAMES.isdisjoint(relative.parts)


def check_path(path: Path) -> Verdict:
    """Decide whether ``path`` is even eligible for deletion.

    Order matters:
    1. symlinks are rejected outright (never followed, never removed) —
       both the path itself and any symlinked ancestor;
    2. the resolved path must stay inside an allowed root;
    3. protected directory names veto everything below them;
    4. protected file names and source/config suffixes veto the file itself,
       unless it sits inside a recognised cache directory.
    """
    if path.is_symlink():
        return Verdict(False, "symlink: never followed or deleted")

    # A symlinked ancestor could otherwise redirect a deletion to a path
    # that only *looks* eligible. Refuse to walk through any of them.
    for parent in path.parents:
        if parent == HOME:
            break
        if parent.is_symlink():
            return Verdict(False, "symlink in path: never followed")

    resolved = path.resolve(strict=False)

    if not is_inside_allowed_root(resolved):
        return Verdict(False, "outside allowed roots")

    try:
        relative = resolved.relative_to(HOME)
    except ValueError:  # exhausted by the root check, kept for clarity
        return Verdict(False, "outside allowed roots")

    if not relative.parts:
        return Verdict(False, "the home directory itself")

    if not PROTECTED_NAMES.isdisjoint(relative.parts):
        return Verdict(False, "inside a protected directory")

    if resolved.name in PROTECTED_FILES:
        return Verdict(False, "protected configuration file")

    inside_cache = is_inside_cache_dir(relative)
    if not inside_cache and resolved.suffix in PROTECTED_SUFFIXES:
        return Verdict(False, "looks like source code or configuration")

    return Verdict(True, "eligible")
