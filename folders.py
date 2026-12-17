"""Known-folder shortcuts for Filewise path arguments.

On Termux/Android the folders people actually mean live under shared
storage (``~/storage/shared/Download`` etc.), while on Linux, macOS, and
Windows they are ``~/Downloads`` and friends. This module maps friendly
names (``downloads``, ``pictures``, ``videos``...) to the right place on
the current platform, so users do not need to remember long paths.
"""

from __future__ import annotations

from pathlib import Path


def known_folders(home: Path | None = None) -> dict[str, Path]:
    """Return the well-known folders for this machine, keyed by alias.

    ``home`` is injectable for tests. Shared storage (Termux/Android) is
    preferred for the media/document folders when it exists.
    """
    home_path = Path(home).expanduser() if home is not None else Path.home()
    shared = home_path / "storage" / "shared"
    on_shared_storage = shared.is_dir()
    base = shared if on_shared_storage else home_path

    downloads = base / "Download" if on_shared_storage else home_path / "Downloads"
    videos = base / "Movies" if on_shared_storage else home_path / "Videos"
    dcim = base / "DCIM"

    return {
        "home": home_path,
        "downloads": downloads,
        "download": downloads,
        "documents": base / "Documents",
        "pictures": base / "Pictures",
        "music": base / "Music",
        "videos": videos,
        "movies": videos,
        "desktop": home_path / "Desktop",
        "dcim": dcim,
        "camera": dcim,
        "shared": shared,
        "screenshots": base / "Pictures" / "Screenshots",
    }


def resolve_path_arg(value: str, home: Path | None = None) -> Path:
    """Resolve a CLI path argument, honouring known-folder aliases.

    A bare name with no path separators that matches a known folder
    (case-insensitive) resolves to that folder — e.g. ``download``,
    ``Downloads`` and ``DOWNLOADS`` all work. Anything else is treated
    as a literal path (with ``~`` expansion).
    """
    text = str(value).strip()
    if "/" not in text and "\\" not in text:
        folders = known_folders(home)
        key = text.lower()
        if key in folders:
            return folders[key]
    return Path(text).expanduser()
