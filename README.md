# Filewise

Filewise helps you see what may be safe to clean in a folder. It groups known
cache files and old temporary files, summarizes how much space they use, and
shows large personal files separately so you can decide what is useful.

Filewise uses Python's standard library; it needs no extra Python packages.

## 1. Install and open Filewise

In Termux, install Python and Git if you do not already have them:

```sh
pkg install python git
```

Download the project and enter its folder:

```sh
git clone https://github.com/ifehdelight/filewise.git
cd filewise
```

If you already downloaded Filewise, open a terminal in its folder instead.

## 2. Scan a folder first

Start with a read-only scan of your Termux home folder:

```sh
python cleaner.py scan
```

To inspect a different folder, add `--path`:

```sh
python cleaner.py scan --path "$HOME/Downloads"
```

On Android, to scan shared storage, grant Termux storage access when asked:

```sh
termux-setup-storage
python cleaner.py scan --path "$HOME/storage/shared/Download"
```

You can also ask for JSON output or show only the largest cleanup candidates:

```sh
python cleaner.py scan --path "$HOME/Downloads" --json
python cleaner.py scan --path "$HOME/Downloads" --top 10
```

On Windows, use `py cleaner.py ...` instead of `python cleaner.py`. For
example:

```powershell
py cleaner.py scan --path "$HOME\Downloads"
```

## 3. Understand the report

The report separates files into these groups:

- **Python cache** and **app cache:** generated cache files that are usually
  safe to recreate.
- **Stale temporary files** and **stale logs:** `.tmp` and `.log` files that
  have not changed in at least seven days.
- **Large personal files:** shown for review only. Filewise never includes
  these in the cleanup list.

Each file includes its size and a last-access date when available. Some file
systems do not update access dates, so treat them as a hint rather than proof
that a file was opened recently.

A scan does not change or delete anything.

## 4. Preview, then clean if you choose

Preview the cleanup candidates for a folder:

```sh
python cleaner.py clean --path "$HOME/Downloads"
```

This is a dry run. If you decide to remove the listed candidates, run:

```sh
python cleaner.py clean --path "$HOME/Downloads" --apply
```

Read the list and confirm the selected folder. Filewise then asks you to type
`delete`. Only type it if you want to remove **all cleanup candidates in that
folder**. The `--top` option only limits how many files are displayed; it does
not limit what `--apply` removes.

Every file is checked again before removal. Filewise only cleans recognized
cache files and stale `.tmp`/`.log` files inside the folder you selected. It
skips protected source, project, document, media, and database files, and does
not follow symlinks. Deletion attempts are recorded in `~/.filewise.log`.

## Common commands

```sh
python cleaner.py scan
python cleaner.py scan --path "$HOME/storage/shared/Download"
python cleaner.py scan --path "$HOME/Downloads" --json
python cleaner.py clean --path "$HOME/Downloads"
python cleaner.py clean --path "$HOME/Downloads" --apply
```

Use `python cleaner.py --help`, `python cleaner.py scan --help`, or
`python cleaner.py clean --help` to see the available options.
