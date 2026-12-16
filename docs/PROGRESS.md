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
| 1 | Portability hardening: UTF-8 output, case-insensitive protection, broken-pipe guard | Completed (`b29958e`, pushed) |
| 2 | Packaging: `pyproject.toml`, `filewise` console script, `--version`, `LICENSE` (MIT) | Completed (`1fb454f`, pushed) |
| 3 | CI: GitHub Actions matrix (Ubuntu/macOS/Windows × Python 3.10–3.13) | Completed (`9850f4d`, pushed; macOS fix verified) |
| 4 | Per-OS documentation (install + usage for Windows/macOS/Linux/Termux) | Completed (`cd27939`, pushed) |
| 5 | Empty-folder reporting in `scan` (cleaning deferred) | Completed (`80c8107`, pushed) |
| 6 | `size --depth` and `--min-size` | Completed (this commit) |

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
