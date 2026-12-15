# Filewise — Progress

Overall objective: make Filewise work well on **Linux, macOS, Windows, and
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
| 1 | Portability hardening: UTF-8 output, case-insensitive protection, broken-pipe guard | Completed (this commit) |
| 2 | Packaging: `pyproject.toml`, `filewise` console script, `--version`, `LICENSE` (MIT) | Pending |
| 3 | CI: GitHub Actions matrix (Ubuntu/macOS/Windows × Python 3.10–3.13) | Pending |
| 4 | Per-OS documentation (install + usage for Windows/macOS/Linux/Termux) | Pending |
| 5 | Empty-folder reporting in `scan` (cleaning deferred) | Pending |
| 6 | `size --depth` and `--min-size` | Pending |

## Completed

- `db0d653` — `feat: add size command for folders and files` (pushed)

## Decisions

- Packaging uses setuptools `py-modules` (flat layout) to keep the current
  `python cleaner.py ...` usage working; no package restructure.
- Distribution via pip/pipx, not standalone binaries.
- Empty folders: report first, cleaning only as a later fast follow.
- PyPI publishing: deferred; needs explicit approval later.
