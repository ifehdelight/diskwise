# Security policy

## Reporting a vulnerability

Please **do not** open a public issue for a safety problem — especially
anything that could let Diskwise delete files it should not.

Instead, report it privately using GitHub's vulnerability reporting:

1. Go to the repository's **Security** tab.
2. Choose **Report a vulnerability**.
3. Describe the issue, including the exact command and paths involved.

You can expect an acknowledgment within a few days. Fixes will be released
as a patch version with credit in the release notes (unless you prefer to
remain anonymous).

## Scope

In scope (report these privately):

- Any way to make `scan`/`clean`/`top` delete a file outside the selected
  folder
- Any way to delete protected locations (`~/.ssh`, `~/.gnupg`, `.git`
  contents, system files) or symlinked targets
- Deletion without the dry-run/confirmation/log guarantees

Out of scope:

- Bugs in Python itself or the host OS
- Social-engineering the user into typing `delete` on a malicious path
  they chose themselves

Thank you for helping keep Diskwise safe to run.
