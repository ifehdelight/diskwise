# Changelog

All notable changes to Diskwise are documented here, following
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.0] - 2026-12-29

### Added

- Open-source scaffolding: PR template with safety checklist, issue
  templates, security policy, contributor guide, funding config,
  Dependabot for GitHub Actions, and a social-preview card.
- The project was renamed from Filewise to Diskwise in 0.4.0; this
  release is the first with the full community surface in place.

## [0.5.0] - 2026-12-26

### Added

- `find` command: search files by name — separator- and case-insensitive
  (`mr robot` matches `Mr.Robot.S01E01…mkv` and files inside a
  `Mr Robot/` folder) — with a full preview before any deletion.
  `--apply` deletes all matches in one confirmed pass (minimum
  2-character queries, hard safety protections retained), which makes
  removing a whole downloaded series (episodes 1–10) a single command.

## [0.4.0] - 2026-12-19

### Renamed

- Filewise is now **Diskwise**. The name `filewise` is already taken on
  PyPI by an unrelated package, while `diskwise` was available. The
  command, GitHub repository, and PyPI distribution all use `diskwise`
  now; the deletion log moved from `~/.filewise.log` to
  `~/.diskwise.log` (the old name remains safety-protected).

### Added

- `folders` command and known-folder path shortcuts (`downloads`,
  `pictures`, `videos`, ...) that resolve per platform, so long
  storage paths never need to be typed or remembered.
- `top` command: preview or delete the largest / least recently
  accessed / oldest modified files in a folder (`--by size|age|modified`),
  always with an exact-path preview and typed confirmation.

## [0.3.0] - 2026-12-17

First tagged release.

### Added

- `size` command: total size of any file or folder (positional path),
  largest files, per-subfolder breakdown (`--depth`), by-extension
  breakdown, and `--min-size` noise filtering (human sizes like `10MB`).
- `dupes` command: duplicate finder using size bucketing + SHA-256,
  with wasted-space reporting.
- `scan`/`clean` `--path` for scanning any folder, prioritized cleanup
  candidates (Python cache, app cache, stale temp/log files), and
  large personal files reported for review only (`--sort age|size`).
- `scan` reports stale empty folders; `clean --apply` removes them
  deepest-first.
- Progress indicator on stderr for long walks (TTY only).
- Packaging: `pip install` provides the `diskwise` console script;
  clones run without installation via the `./diskwise` launcher
  (or `diskwise.cmd` on Windows).
- Cross-platform support: Linux, macOS, Windows, and Termux/Android,
  with a GitHub Actions test matrix (3 OSes × Python 3.10–3.13).

### Safety

- Dry-run by default; `--apply` requires typing `delete`.
- Every deletion re-checked against the safety gate; attempts logged
  to `~/.diskwise.log`.
- Protected source/config/documents/databases/`.git`/`.env`, live
  SQLite `-wal`/`-shm` files, recent (7-day) temp/log files, and
  symlink traversal are all refused — case-insensitively, so Windows
  and macOS filesystems are covered too.

### Fixed

- macOS scan roots under `/var` (symlink to `/private/var`) no longer
  cause every path to be vetoed as symlinked.
- Windows console output forced to UTF-8.
