# Filewise

A safety-first, standard-library file review and cleanup tool for Termux. It
shows safe cleanup opportunities separately from personal files that need a
human decision.

## What it can do

- Summarize reclaimable cache, stale temporary, and stale log files by priority.
- Show large personal files for review without making them deletion candidates.
- Report last-access and modification times where Android provides them. Access
  times may be approximate or unchanged when the filesystem disables updates.
- Export the scan as JSON for other tools.
- Preview cleanup before any deletion.

## Safety

1. Scans only the Termux home directory. Shared storage is out of scope.
2. `clean` is a dry run unless `--apply` is passed, then it requires typing
   `delete`.
3. Only known cache content and stale `.tmp`/`.log` files are cleanup
   candidates. Large personal files are review-only.
4. Protected project, source, configuration, media, document, and database
   files are not cleanup targets. Symlinks are never followed.
5. Temp and log files modified in the last seven days are left alone.
6. Every path passes the safety check again immediately before deletion.
7. Deletion attempts are logged to `~/.filewise.log`.

## Usage

```sh
python3 cleaner.py scan                 # grouped report and large-file review
python3 cleaner.py scan --json          # machine-readable summary
python3 cleaner.py scan --top 10        # largest safe candidates
python3 cleaner.py clean                # dry-run preview
python3 cleaner.py clean --apply        # delete after typed confirmation
```
