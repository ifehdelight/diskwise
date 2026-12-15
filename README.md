# Filewise

A safety-first, standard-library file review and cleanup CLI. By default it
scans the Termux home directory, but you can point it at any local folder that
Python can access.

## What it can do

- Summarize reclaimable cache, stale temporary, and stale log files by priority.
- Show large personal files for review without making them deletion candidates.
- Report last-access and modification times where the filesystem provides them.
  Access times may be approximate or unchanged when updates are disabled.
- Export the scan as JSON for other tools.
- Preview cleanup before any deletion.

## Safety

1. Scans one selected folder at a time. Shared storage or another folder can be
   selected with `--path` if the operating system grants access.
2. `clean` is a dry run unless `--apply` is passed, then it requires typing
   `delete`.
3. Only known cache content and stale `.tmp`/`.log` files are cleanup
   candidates. Large personal files are review-only.
4. Protected project, source, configuration, media, document, and database
   files are not cleanup targets. Symlinks are never followed.
5. Temp and log files modified in the last seven days are left alone.
6. Every path is checked again immediately before deletion and must remain
   inside the selected folder.
7. Deletion attempts are logged to `~/.filewise.log`.

## Usage

```sh
python3 cleaner.py scan                         # grouped report of Termux home
python3 cleaner.py scan --path ~/storage/shared  # inspect Android shared files
python3 cleaner.py scan --path ~/Downloads --json
python3 cleaner.py clean --path ~/Downloads     # dry-run preview
python3 cleaner.py clean --path ~/Downloads --apply
```
