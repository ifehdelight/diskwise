# Launch pack — Diskwise

Copy-paste drafts and posting notes for announcing Diskwise. Versions
referenced here: 0.5.0+ (PyPI: `pip install diskwise`).

## WhatsApp channel post (admin channel, ~520 followers)

🚀 **New tool: Diskwise — clean your phone storage safely, from Termux**

I built Diskwise to answer one question: *"what is eating my storage, and
what can I safely delete?"*

Most cleanup tools either show you files or delete blindly. Diskwise does
both — safely:

```bash
diskwise size downloads        # total size of any folder, instantly
diskwise folders               # shortcuts: downloads, pictures, videos…
diskwise scan                  # find cache & temp files safe to delete
diskwise top downloads --by size --limit 10   # your biggest files
diskwise find "mr robot" downloads            # a whole series, by name
diskwise dupes downloads       # duplicate files wasting space
```

**Safety built in:** dry-run previews first, you type `delete` to confirm,
protected files (documents, databases, `.env`, `.git`) can never be
touched, and every deletion is logged.

**Try it:**
```
pip install diskwise
diskwise size downloads
```

Works on Termux/Android, Linux, macOS & Windows. Pure Python, zero
dependencies.

⭐ GitHub: https://github.com/ifehdelight/diskwise
📦 PyPI: https://pypi.org/project/diskwise/

Built by **Ifedelight** 🇳🇬 — if Diskwise frees up space on your phone, a
⭐ on GitHub helps a lot. Found a bug? Drop it in the comments or open an
issue. 🙏

*New in 0.5.0: search a whole series by name — preview all episodes,
delete them in one pass.*

Posting notes:
- Pin the post; attach one screenshot (e.g. `diskwise size downloads`
  output).
- Post ~7–9pm local time when people are on their phones.
- Reply to every early comment — first engagement drives shares.

## r/termux post

**Title:** Diskwise — a safe, stdlib-only cleanup CLI for Termux (find/delete big files, duplicate finder, folder shortcuts)

**Body:**

Hey everyone — I built Diskwise because I kept losing track of what was
eating my Termux/shared storage, and generic cleaners delete too blindly.

It's a small pure-Python CLI (zero dependencies) with a safety-first
design: dry-run previews, typed `delete` confirmation, hard protections
for `.git`/`.env`/documents/databases, and a deletion log.

```bash
pip install diskwise
diskwise size downloads            # 16.9GB ... without the long path
diskwise folders                   # downloads → ~/storage/shared/Download
diskwise top downloads --by size --limit 10
diskwise find "mr robot" downloads # whole series, preview then delete
diskwise dupes downloads
```

Aliases (`downloads`, `pictures`, `videos`, ...) resolve to shared storage
on Termux and `~/Downloads` etc. on desktop OSes. Also works on Linux,
macOS and Windows, with CI on all three.

Repo: https://github.com/ifehdelight/diskwise
PyPI: https://pypi.org/project/diskwise/

Feedback welcome — especially Termux edge cases (shared-storage
permissions, slow SD scans, atime quirks).

## Awesome-list PR blurbs

**awesome-termux** (Apps / Utilities or similar section):

Limit to ~150 chars following the list's format, e.g.:

```
- [diskwise](https://github.com/ifehdelight/diskwise) - Safety-first CLI to measure, scan, deduplicate and clean Termux/shared-storage folders (dry-run, typed confirmation, audit log).
```

**awesome-python / awesome-cli** (if the format fits):

```
- [diskwise](https://github.com/ifehdelight/diskwise) - Zero-dependency disk-usage reporter and safe cache/duplicate cleanup CLI for Linux, macOS, Windows and Termux.
```

Rules: one PR per list, follow each list's contributing guide, disclose
that it's your own project in the PR description.
