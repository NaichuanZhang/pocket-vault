# AGENTS.md: guide for contributors and coding agents

Read this before changing or committing anything. (`CLAUDE.md` points here.)

## What this repo is

pocket-vault backs up iCloud (Photos, Drive, Contacts/Calendar/Reminders/Notes) and a Google Photos Takeout to an
Android phone running Termux, shows status in a local dashboard and app, and retries failed nights. The goal is to
cancel iCloud+ / Google One. Start with [docs/architecture.md](docs/architecture.md).

| Path | Role |
|---|---|
| `termux/bin/` | Backup jobs. Installed to `~/bin` on the phone |
| `termux/service/*/run` | runit services (`watchdog`, `backup-dash`) and their `log/run` |
| `termux/boot/start-server` | Termux:Boot entry |
| `dashboard/` | `backup-dash` (Python stdlib server, retry engine) and its single-file UI |
| `android/` | WebView app, built on the phone with `build.sh` |
| `infra/` | AWS CDK app for tier 2 (bucket, lifecycle, append-only phone user, budget). Has its own `npm` project |
| `docs/` | Architecture, setup, operations, cost, tier-2 design |
| `scripts/check-private.sh` | Personal-data and secret scanner. **Must pass before every commit** |

## Check-in rules

### 1. No personal information, ever

This is a public repo built from a real person's working setup. Before **every** commit, the diff must contain
none of the following:

- Names, usernames, GitHub or Apple IDs, email addresses, phone numbers.
- Hostnames and device names (tailnet machine names, `*.ts.net`, router names), and IP addresses: tailnet
  `100.x.y.z`, LAN `192.168.x.y` / `10.x.y.z`. The literal range `100.64.0.0/10` is fine.
- Android app user ids (`u0_aNN`), absolute home paths with a real username, and real Takeout or zip
  filenames with account-specific ids.
- AWS account ids, ARNs with a real account id, real bucket names, and `infra/cdk.local.json` /
  `infra/cdk.context.json` (both gitignored; they hold your bucket name, email and account lookups).
- Secrets of any kind: SSH keys, `rclone.conf`, icloudpd cookies, pyicloud sessions, AWS keys, keystores and
  their passwords, 2FA codes.
- Real file names or contents from someone's library, real log excerpts with names in them, mail contents.
- Screenshots that show any of the above. Screenshots must carry no EXIF data.

Use placeholders instead: `phone` (the SSH host alias), `<phone tailnet IP>`, `<you>`, `YOUR-BUCKET`, `you@example.com` (example.com/net/org addresses are skipped by the scanner),
`/storage/emulated/0/Backup` (the generic default), and `$BACKUP_ROOT`.

**Allowed:** aggregate library numbers in screenshots (file counts, GB), the phone *model* a setup was tested on,
generic prices.

### 2. Run the checks

```bash
git config core.hooksPath .githooks      # once per clone: runs the scanner on every commit
scripts/check-private.sh --all           # whole tree
python3 -m unittest discover tests -v    # tests (no phone needed)
(cd infra && npm ci && npm run typecheck && npm test)   # only if infra/ changed
bash -n termux/bin/* 2>/dev/null; python3 -m py_compile termux/bin/icloud_export.py
```

Put your **own** identifying strings (name, handle, hostnames) in `.private-patterns`, one regex per line.
That file is gitignored, so the scanner can catch them without them ever reaching the repo.

If the scanner flags a line that really is safe (a documentation example, for instance), append the marker
`allow-private` to that line, and explain why in the commit message. Never bypass the hook with `--no-verify`.
CI (`.github/workflows/ci.yml`) runs the same scan and tests on every push.

### 3. Safety rules the code must keep

These are product guarantees. A change that weakens any of them needs an explicit discussion in the PR.

- **Copy only towards the phone.** Nothing deletes or modifies data in iCloud or Google. No `rclone sync`, and no
  icloudpd `--delete-after-download` / `--keep-icloud-recent-days` in any default path.
  The one opt-in exception is `icloud-prune`: off unless `ICLOUD_PRUNE_KEEP_DAYS` is set, it runs only after a
  successful tier-2 upload and only when every file under `iCloud-Photos/` is confirmed in the archive. Keep
  those gates; never make it the default.
- `gphotos-import` only **adds** files under `Google-Photos/`, never deletes or moves the source zips, and never
  touches `iCloud-Photos/`.
- Tier 2 uploads with `rclone copy`, and the phone's IAM identity has **no** `DeleteObject`. In `infra/`, neither
  IAM user (`-phone` for backup, `-restore` for restores) is ever granted a delete, lifecycle, versioning,
  policy, ACL or Object Lock action, and those actions stay explicitly denied in both the user policy and
  the bucket policy. The backup user may never `RestoreObject`, because restores cost money and are a deliberate
  act, and the restore user may never write. `tier2-sync` uses only `tier2.conf`, never `restore.conf`. The bucket keeps
  `RemovalPolicy.RETAIN`, the stack never creates access keys or secrets, and `infra/test/` asserts all of this.
  Admin credentials used for `cdk deploy` never go on the phone.
- `vault-index` only reads `$BACKUP_ROOT`, and writes only under its index dir. It never deletes rows for files
  that left the phone, because the archive still has them.
- `backup-dash` only reads logs and file metadata. It never opens cookie files or `rclone.conf`, and only writes
  under `~/.backup-dash/`.
- The dashboard serves only loopback and Tailscale clients. State-changing endpoints stay `POST` and require the
  `X-Backup-Dash: 1` header.
- No automatic retry on sign-in failures, and no retry inside the 02:30–04:30 window.
- Sign-ins are interactive and typed by the owner. Never script password or 2FA entry.

### 4. Code style

- The dashboard and importer use the **Python stdlib only**, with no pip dependencies on the phone. Shell scripts
  `vault-index` is stdlib too, and shells out to Termux packages (`exiftool`, `vipsthumbnail`, `ffmpeg`), never pip.
  are bash, with Termux shebangs (`/data/data/com.termux/files/usr/bin/...`).
- Configuration comes from `~/.config/pocket-vault/vault.conf` (`BACKUP_ROOT`, `BACKUP_DASH_PORT`). Don't
  hard-code a new path. Add a variable to `config/vault.conf.example` with the current behaviour as its default.
- Jobs report through simple log lines (`<step> ok` / `<step> FAILED rc=N`) that the dashboard parses. If you
  change a log line, update the parser in `dashboard/backup-dash` in the same commit.
- UI text is plain English for a non-technical reader. It must fit a 320 px wide screen with no horizontal
  scrolling.
- `install.sh` must stay idempotent and must never touch sign-ins or `Backup/`.

### 5. Commits and docs

- Keep commits small, with an imperative subject (`gphotos-import: handle (n) sidecars`).
- Commit under a privacy-preserving identity, e.g. your GitHub `noreply` address. Don't use a personal email.
- When behaviour changes, update the matching doc in the same commit: `docs/architecture.md` (diagrams and the
  file layout), `docs/operations.md` or `README.md`.
- **Diagrams** are made with [archify](https://github.com/tt-a1i/archify), not Mermaid. Edit the spec
  `docs/diagrams/<name>.<type>.json`, then regenerate the HTML and the SVG and commit all three:
  `node <archify>/archify/bin/archify.mjs finalize <type> docs/diagrams/<name>.<type>.json docs/diagrams/<name>.html --quality showcase --json`
  then `node <archify>/archify/bin/export-svg.mjs docs/diagrams/<name>.html docs/diagrams/<name>.svg dark`.
  Set `ARCHIFY_CHROME` if Chrome isn't found. The delivery receipts contain absolute local paths, so they are
  gitignored and must never be committed. Look at the SVG before committing.
- **Charts**: `docs/cost_10yr.py` and `docs/price_chart.py` write `docs/img/*.png`. Keep the validated colour order
  (blue `#338ced`, orange `#e76624`, green `#00a888`, amber `#d28e05` on `#191919`), and print the assumptions on
  the chart itself.
- Tier 2 is a **design** until it ships. Don't describe it as working in the README.

## Testing on a real phone

Deploy with `./install.sh --check`, then `./install.sh`, run from a clone on the phone. After deploying:

- `sv status $PREFIX/var/service/*`
- `curl -s localhost:8099/api/status | head -c 300`
- A LAN client gets `403`.
- A POST without the header gets `400`.

Never test against a real iCloud account in a way that could delete, move or re-upload anything.
