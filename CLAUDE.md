# CLAUDE.md

Follow **[AGENTS.md](AGENTS.md)**. It is the single source of truth for this repo: layout, check-in rules and
safety guarantees.

The essentials, repeated because they're easy to get wrong:

1. **This repo is public. Never commit personal information or secrets**: names, emails, usernames, hostnames,
   tailnet or LAN IPs, `u0_aNN` ids, SSH or AWS keys, cookies, `rclone.conf`, keystores or passwords, real
   library file names, or screenshots containing any of these. Use placeholders (`phone`, `<phone tailnet IP>`,
   `<you>`, `YOUR-BUCKET`, `$BACKUP_ROOT`).
2. Before every commit, run `scripts/check-private.sh` (the `.githooks/pre-commit` hook does it once you've run
   `git config core.hooksPath .githooks`) and `python3 -m unittest discover tests`. Never use `--no-verify`.
3. Copy-only towards the phone: nothing may delete or change data in iCloud, Google or the S3 archive. The only
   exception is the opt-in, gated `icloud-prune` (see AGENTS.md); it must stay off by default.
4. Python stays stdlib-only. Config comes from `vault.conf`. Docs and diagrams change in the same commit as the
   behaviour they describe.
