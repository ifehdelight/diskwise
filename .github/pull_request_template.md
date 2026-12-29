## What does this PR do?

<!-- One or two sentences. -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Documentation
- [ ] CI / tooling
- [ ] Refactor (no behavior change)

## Safety checklist

- [ ] Read-only commands (`scan`, `size`, `dupes`, `folders`, `top` without `--apply`) stay read-only
- [ ] Deletion paths still require `--apply` + typed confirmation + logging
- [ ] The safety gate in `safety.py` is not weakened
- [ ] Standard library only, no new dependencies

## Tests

- [ ] `python3 -m unittest discover -s tests -v` passes locally
- [ ] New tests added for behavior changes
- [ ] `README.md` / `CHANGELOG.md` updated if needed
