# Contributing to Filewise

Thanks for your interest in Filewise! Contributions of all sizes are welcome
— bug reports, documentation, tests, and code.

## Ground rules

Filewise is a **safety-first deletion tool**. The invariants below are not
style preferences; please preserve them:

- Standard library only. No new dependencies.
- `clean`/`top` are dry-runs by default; deletion requires `--apply` plus
  typed confirmation, and every attempt is written to the log.
- The safety gate in `safety.py` must never be weakened to make a feature
  easier. New deletion paths need safety tests first.
- Read-only commands (`scan`, `size`, `dupes`, `folders`, `top` without
  `--apply`) must stay read-only.
- Python 3.10+; code should work on Linux, macOS, Windows, and Termux.

## Development setup

```bash
git clone https://github.com/ifehdelight/filewise.git
cd filewise

# Run straight from the clone (no install needed):
./filewise --help            # Linux/macOS/Termux
# Windows: .\filewise.cmd --help

# Or install in editable mode:
pip install -e .
```

Requirements: Python 3.10+ and Git. On Termux: `pkg install python git`.
Setuptools is only needed for `pip install`; the launcher works without it.

## Running the tests

```bash
python3 -m unittest discover -s tests -v
# Windows:
py -m unittest discover -s tests -v
```

Please run the full suite before opening a pull request — CI runs it on
Ubuntu, macOS, and Windows across Python 3.10–3.13.

## Pull request process

1. Fork the repo and create a branch from `main`
   (e.g. `feat/by-extension`, `fix/windows-paths`).
2. Keep changes focused: one logical change per PR.
3. Add or update tests for behavior changes — especially anything touching
   deletion, scanning, or path handling.
4. Update `README.md`/`CHANGELOG.md` when behavior or usage changes.
5. Use clear commit messages (`feat:`, `fix:`, `docs:`, `ci:`, `test:`).

## Reporting bugs

Please include:

- Your OS (Termux/Android version, Linux/macOS/Windows) and Python version
- The exact command you ran and its full output
- What you expected to happen

For anything that could delete files it should not, see `SECURITY.md`
instead of opening a public issue.
