# Diskwise — Progress

Overall objective: make Diskwise work well on **Linux, macOS, Windows, and
Termux/Android**, level up its features, and keep each change small,
tested, committed, and pushed before moving on.

Rules for this work:

- Standard library only; no new dependencies.
- Python floor: 3.10+.
- Every chunk: implement → test → update docs → commit → push → verify.
- Never claim a push succeeded without checking.

## Chunks

| # | Chunk | Status |
|---|-------|--------|
| 0 | Progress tracking (`docs/PROGRESS.md`) | Completed (`c059f50`, pushed) |
| 1 | Portability hardening: UTF-8 output, case-insensitive protection, broken-pipe guard | Completed (`b29958e`, pushed) |
| 2 | Packaging: `pyproject.toml`, `diskwise` console script, `--version`, `LICENSE` (MIT) | Completed (`1fb454f`, pushed) |
| 3 | CI: GitHub Actions matrix (Ubuntu/macOS/Windows × Python 3.10–3.13) | Completed (`9850f4d`, pushed; macOS fix verified) |
| 4 | Per-OS documentation (install + usage for Windows/macOS/Linux/Termux) | Completed (`cd27939`, pushed) |
| 5 | Empty-folder reporting in `scan` (cleaning deferred) | Completed (`80c8107`, pushed) |
| 6 | `size --depth` and `--min-size` | Completed (`40c168d`, pushed) |
| 7 | Fix: `diskwise` command not found from a clone on Termux | Completed (this commit) |

## Chunk 7 notes

- Root cause: `diskwise` was never installed on the Termux device
  (`pip install .` needs setuptools + PyPI, both unavailable there), so
  every `diskwise ...` command failed with "command not found" even though
  `python3 cleaner.py ...` worked.
- Fix: repo-root `diskwise` launcher (POSIX, executable) and `diskwise.cmd`
  (Windows) so a clone runs with no install; README updated; launcher
  symlinked into `$PREFIX/bin` on the device.
- Also: `--min-size` now accepts human sizes (`10MB`, `1.5KB`), and empty
  directories no longer appear as 0-byte rows in `size` output.
- Everything was tested locally (full unit suite + full CLI matrix through
  both `cleaner.py` and the `diskwise` launcher) before committing.

## Polish batch (2026-12-17)

| # | Chunk | Status |
|---|-------|--------|
| 8 | CI: bump actions to v7 + Windows `diskwise.cmd` smoke test | Completed (`ea9aade`, pushed) |
| 9 | Empty-folder cleaning in `clean --apply` | Completed (`ec05be3`, pushed) |
| 10 | `size` by-extension breakdown | Completed (`a189312`, pushed) |
| 11 | `scan --sort size\|age` for the review list | Completed (`b367c02`, pushed) |
| 12 | Progress indicator for long scans/measures | Completed (`2d0c38a`, pushed) |
| 13 | `dupes` command: duplicate finder (same-size hashing) | Completed (`9393115`, pushed) |
| 14 | Release hygiene: CHANGELOG, version bump, tag, GitHub release | Completed (`86cefa1`, tagged `v0.3.0`, released) |
| 15 | Fix Windows path-separator assertion in empty-dir clean test | Completed (`aaec84d`, pushed) |
| 16 | Known-folder shortcuts (`folders` command + path aliases) | Completed (`69d9b56`, pushed) |
| 17 | `top` command: delete largest/oldest files by explicit list | Completed (`ce691a1`, pushed) |
| 18 | Launch prep 1: CI re-run on main + license verification | Completed (MIT confirmed via API; CI re-run triggered) |
| 19 | Launch prep 2: README showcase (badges, why, demo) + repo topics | Completed (`47144a6`, pushed) |
| 20 | Launch prep 3: community files (CONTRIBUTING, templates, SECURITY) | Completed (`e942a06`, pushed) |
| 21 | Rename Filewise → Diskwise (single-word PyPI name), release 0.4.0 | Completed (`3601bba`, pushed, tagged, released) |
| 22 | PyPI trusted-publishing workflow (publish.yml) | Completed (`4165a65`); **published v0.4.0 to PyPI** (wheel + sdist verified, `pip install diskwise` tested on Termux) |
| 23 | `find` command: search by name (series cleanup) | Completed (`3bbb758`, pushed) |
| 24 | Release 0.5.0 (`find` to PyPI) | Completed (`0edf74f`, tagged, released; PyPI 0.5.0 verified) |
| 25 | Launch pack drafts (`docs/launch/`) | Completed (`a44075e`, pushed) |
| 26 | Open-source polish (templates, funding, Dependabot, SOCIAL card) | Completed (`313c8e4`, pushed) |
| 27 | Profile README: feature Diskwise + Discord badge | Completed (`f624382` on ifehdelight/ifehdelight) |
| 28 | Release 0.6.0 | Completed (this commit) |

## Completed

- `db0d653` — `feat: add size command for folders and files` (pushed)

## Decisions

- Packaging uses setuptools `py-modules` (flat layout) to keep the current
  `python cleaner.py ...` usage working; no package restructure.
- Distribution via pip/pipx, not standalone binaries.
- Empty folders: report first, cleaning only as a later fast follow.
- PyPI publishing: deferred; needs explicit approval later.
- Chunk 2 note: a local `pip install .` could not run in the Termux
  environment (PyPI/apt unreachable, setuptools absent). Verified locally:
  TOML parse and the `--version` unit test. The real install is verified
  by CI in Chunk 3.
