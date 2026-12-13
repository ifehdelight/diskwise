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
2. **Typed confirmation.** `clean --apply` asks for explicit confirmation.
3. **Deletion log.** Every deletion is appended to a log file.
4. **Protected paths.** `.git`, source files, configs and virtualenvs are
   never deleted. Symlinks are never followed or deleted through.
5. **Recent files exempt.** Temp/log files modified in the last 7 days are
   left alone.

## Usage

```bash
python3 cleaner.py scan                 # report reclaimable space (read-only)
python3 cleaner.py clean                # dry-run preview
python3 cleaner.py clean --apply        # delete after confirmation (Step 6)
```

## Status

- Step 1 complete: CLI skeleton, docs, local git repository.
- Step 2 complete: `safety.py` guards (allowed roots, protected paths,
  symlink rejection) with a demo verification pass.
- Step 3 complete: read-only `scanner.py` classifying python cache, home
  cache, stale temp/log files and old empty directories; fixture test 10/10.
- `scan`, `clean` and deletion are implemented incrementally (see project plan).
