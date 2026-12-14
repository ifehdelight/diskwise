# phone-cleaner

A small, safety-first cleanup tool for a Termux (Android) home directory.
Written in plain Python 3 with **no third-party dependencies**, because disk
space is exactly what this project is trying to recover.

## Goal

Find reclaimable space under the Termux home (`__pycache__`, caches, stale
temp/log files, empty directories) and delete it safely, with a clear report
of what will go before anything is removed.

## Scope (v1)

- **Only** the Termux home and its caches.
- Shared storage (`~/storage/shared`, `Download`, `DCIM`) is out of scope
  until the safety model is proven.

## Safety rules

1. **Dry-run by default.** `clean` without `--apply` never deletes anything.
2. **Typed confirmation.** `clean --apply` asks you to type `delete`.
3. **Deletion log.** Every attempt is appended to `~/.phone-cleaner.log`.
4. **Protected paths.** `.git`, source files, configuration (including
   `.env`), project metadata and licenses, web assets, shell history, live
   SQLite `-wal`/`-shm`/`-journal` files and virtualenvs are never deleted.
   Symlinks are never followed or deleted through.
5. **Recent files exempt.** Temp/log files modified in the last 7 days are
   left alone — they may still be in active use by a running program.
6. **Re-check before unlink.** Every path passes the safety gate again
   immediately before deletion, after the scan.

## Usage

```bash
python3 cleaner.py scan                 # report reclaimable space (read-only)
python3 cleaner.py scan --json          # machine-readable report
python3 cleaner.py scan --top 10        # only the 10 largest files
python3 cleaner.py clean                # dry-run preview
python3 cleaner.py clean --apply        # delete after typing 'delete'
```

## Status

- Step 1 complete: CLI skeleton, docs, local git repository.
- Step 2 complete: `safety.py` guards (allowed roots, protected paths,
  symlink rejection) with a demo verification pass.
- Step 3 complete: `scan` reports reclaimable files (text or `--json`).
- Step 5 complete: `clean` dry-run preview.
- Step 6 complete: `clean --apply` deletes after typed confirmation and
  logs every attempt to `~/.phone-cleaner.log`.
- Next: prune cache directories that deletion leaves empty.
