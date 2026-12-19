# Filewise

[![CI](https://github.com/ifehdelight/filewise/actions/workflows/tests.yml/badge.svg)](https://github.com/ifehdelight/filewise/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Latest release](https://img.shields.io/github/v/release/ifehdelight/filewise)](https://github.com/ifehdelight/filewise/releases)
[![Dependencies: standard library only](https://img.shields.io/badge/dependencies-0-green.svg)]()

Filewise helps you see what may be safe to clean in a folder. It groups known
cache files and old temporary files, summarizes how much space they use, and
shows large personal files separately so you can decide what is useful. It can
also measure the total size of any file or folder.

Filewise uses Python's standard library; it needs no extra Python packages.

## Why Filewise?

Tools like `du` and `ncdu` show you disk usage — but showing is not cleaning.
Filewise is built around *safe deletion*:

- **Dry-run by default.** Nothing is deleted until you pass `--apply` and
  type `delete`.
- **Safety re-checks.** Every path is re-validated immediately before
  removal; protected files (source, config, `.env`, databases, `.git`,
  symlinks) are always off-limits.
- **Review vs. delete separation.** Large personal files are shown for your
  decision, never silently included in cleanup lists.
- **Audit log.** Every deletion attempt is recorded in `~/.filewise.log`.
- **Friendly paths.** `filewise size downloads` instead of remembering
  `~/storage/shared/Download` (Termux) or `%USERPROFILE%\Downloads` (Windows).
- **Zero dependencies.** Python standard library only — works the same on
  Termux, Linux, macOS, and Windows.

## Demo

```
$ filewise folders
  downloads    /storage/emulated/0/Download  (exists)
  ...

$ filewise size downloads --top 2
Folder: /storage/emulated/0/Download
Total size: 16.9GB (18,196,180,923 bytes)
Files: 246 · Folders: 12

Largest files (top 2):
   561.3MB  The.Flash.(NKIRI.COM).2023.WEBRip....mkv
   516.4MB  Spider.Man.Brand.New.Day....mkv

$ filewise top downloads --by age --limit 3 --min-size 10MB
Folder: /storage/emulated/0/Download
Top files by last access (oldest first) 3 file(s), 755.3MB total:
   481.8MB  Spider-Man.Far.From.Home....mkv  · last accessed 2026-07-16
   ...
Dry-run only. Re-run with --apply to delete these exact files.
```

---

## Quick start by platform

### Linux / macOS

```bash
# Install Python 3.10+ if not present
# Ubuntu/Debian: sudo apt install python3 python3-venv
# Fedora:        sudo dnf install python3
# macOS:         brew install python   # or use the python.org installer

git clone https://github.com/ifehdelight/filewise.git
cd filewise

# Run straight from the clone — no install needed:
./filewise --help

# Or install globally/user-wide (adds `filewise` to PATH):
pip install --user .
filewise --help
```

### Windows

```powershell
# Install Python 3.10+ from https://python.org/downloads (check "Add to PATH")
# or: winget install Python.Python.3.12

git clone https://github.com/ifehdelight/filewise.git
cd filewise

# Run straight from the clone — no install needed:
.\filewise.cmd --help

# Or install globally/user-wide (adds `filewise` to PATH):
py -m pip install --user .
filewise --help
```

> **Windows path length limit:** paths longer than 260 characters may fail
> unless *Enable Win32 long paths* is set in Group Policy or the registry
> (`HKLM\SYSTEM\CurrentControlSet\Control\FileSystem\LongPathsEnabled = 1`).
> Filewise cannot bypass this OS limitation.

### Termux (Android)

```bash
pkg install python git
termux-setup-storage        # optional; grants access to shared storage
git clone https://github.com/ifehdelight/filewise.git
cd filewise

# Run straight from the clone — no pip install needed:
./filewise --help

# Optional: make `filewise` work from anywhere in Termux:
ln -s "$PWD/filewise" "$PREFIX/bin/filewise"
filewise --help
```

---

## 1. Measure a folder's total size

> The examples below use `filewise`. From a clone without installing, replace
> `filewise` with `./filewise` (Linux/macOS/Termux), `.\filewise.cmd`
> (Windows), or `python3 cleaner.py` / `py cleaner.py`.

### Folder shortcuts

Instead of remembering long paths like `~/storage/shared/Download` (or
`/storage/emulated/0/Download`), use a friendly name — it works for `size`,
`scan`, `clean`, and `dupes`:

```bash
filewise size downloads        # also: download, Downloads, DOWNLOAD
filewise size pictures
filewise scan --path videos
filewise folders               # list every shortcut and where it points
filewise folders --json
```

Available shortcuts: `home`, `downloads`/`download`, `documents`,
`pictures`, `music`, `videos`/`movies`, `desktop`, `dcim`/`camera`,
`shared`, `screenshots`. On Termux/Android they resolve to shared storage
(`~/storage/shared/...`); on Linux/macOS/Windows to the usual home folders
(`~/Downloads`, etc.).

`size` reports the sum of every file's apparent size (`st_size`), file/folder
counts, the largest files, and per-subfolder totals. It is **read-only** and
never modifies anything.

```bash
# Linux/macOS/Termux
filewise size ~/Downloads
filewise size ~/Downloads --top 20 --json

# Windows (PowerShell)
filewise size "$HOME\Downloads"
filewise size "$HOME\Downloads" --top 20 --json
```

Run without a path to measure the default folder (Termux home on Android,
`$HOME` elsewhere):

```bash
filewise size
```

Example output:

```
Folder: /storage/emulated/0/Download
Total size: 2.34GB (2,513,904,123 bytes)
Files: 1,248 · Folders: 86

Largest files (top 10):
   842.0MB  video.mp4
   ...

By subfolder:
   1.20GB  Photos/  (412 file(s))
   ...
```

`size` does **not** follow symlinked directories (to avoid double-counting).
Unreadable paths are reported as `Skipped` in the summary and listed in the
JSON output. The report also breaks totals down by file extension.

### Find duplicate files

`dupes` buckets files by size, hashes only the buckets with collisions
(SHA-256), and groups files with identical content — read-only, nothing is
deleted:

```bash
filewise dupes ~/Downloads                          # files >= 1MB by default
filewise dupes ~/Downloads --min-size 10MB --top 5 --json
```

### Delete the largest / oldest files

`top` lists the biggest or least-recently-used files in a folder. It is a
**dry run by default**; `--apply` deletes exactly the listed files after you
type `delete`. Hard protections always apply (`.git`, `.ssh`, `.env`,
`LICENSE`, symlinks, files outside the folder), but the usual
media/source suffix protection is lifted for this explicitly reviewed list —
that's what lets you reclaim space from big downloads:

```bash
filewise top downloads --by size --limit 10            # preview
filewise top downloads --by age --limit 10 --min-size 10MB
filewise top downloads --by size --limit 10 --apply    # delete listed files
filewise top downloads --by modified --json            # machine-readable
```

`--by age` uses last-access time (oldest first) and `--by modified` uses
last-modified time. Access times can be approximate on some filesystems.

---

## 2. Scan for cleanup candidates

`scan` groups files that are typically safe to remove:

- **Python cache** — `__pycache__/` directories and `.pyc` files
- **App cache** — contents of `.cache/` directories
- **Stale temporary files** — `.tmp` files not modified in 7+ days
- **Stale logs** — `.log` files not modified in 7+ days

Large personal files (≥10 MB, up to 20 shown) are listed **for review only**;
they are never included in the cleanup list.

```bash
# Linux/macOS/Termux
filewise scan
filewise scan --path ~/Downloads
filewise scan --path ~/Downloads --json
filewise scan --path ~/Downloads --top 10

# Windows
filewise scan --path "$HOME\Downloads"
```

---

## 3. Preview and clean

`clean` shows what would be deleted (same as `scan`). With `--apply` it asks
for confirmation, then deletes **all cleanup candidates** in the selected
folder. Every file is re-checked against the safety rules immediately before
deletion; deletion attempts are logged to `~/.filewise.log`. Stale empty
folders reported by `scan` are also removed (deepest first) as part of
`clean --apply`, and logged as `RMDIR`.

```bash
# Dry run (preview only)
filewise clean --path ~/Downloads

# Actually delete — type "delete" when prompted
filewise clean --path ~/Downloads --apply
```

> **Safety:** Filewise never removes protected files (source code, config,
> documents, images, databases, `.git`, `.env`, etc.), never follows symlinks,
> and never touches files modified in the last 7 days. The `--top` option only
> limits display; `--apply` always removes **all** candidates.

---

## 4. Common commands

```bash
filewise size ~/Downloads
filewise top downloads --by size --limit 10
filewise dupes ~/Downloads --min-size 10MB
filewise scan --path ~/Downloads
filewise clean --path ~/Downloads        # dry run
filewise clean --path ~/Downloads --apply
filewise --version
filewise --help
filewise scan --help
```

---

## Permissions notes

- **macOS:** The first scan of protected folders (Documents, Desktop,
  Downloads, iCloud Drive, etc.) will trigger a system prompt asking for
  Terminal/IDE "Full Disk Access" or folder-specific permission. Grant it to
  let Filewise read those locations.
- **Windows:** Running in a non-elevated PowerShell/CMD works for user folders.
  Scanning system folders (e.g. `C:\Windows\Temp`) requires an Administrator
  terminal.
- **Termux/Android:** `termux-setup-storage` is only needed for shared storage
  (`~/storage/shared/...`). The Termux home (`~/`) is always accessible.

---

## Running the tests

```bash
python3 -m unittest discover -s tests -v
# Windows:
py -m unittest discover -s tests -v
```

---

## License

MIT — see [LICENSE](LICENSE).
