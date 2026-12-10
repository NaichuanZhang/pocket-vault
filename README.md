# pocket-vault

**Turn an old Android phone into the home of your photo library, so you can stop paying for iCloud+ and Google One.**

pocket-vault runs in [Termux](https://termux.dev) on a phone that stays plugged in at home. Every night it copies
everything reachable in iCloud (Photos, Drive, Contacts, Calendars, Reminders, Notes) onto the phone. It also
imports a one-time Google Photos Takeout and drops exact duplicates. A small dashboard app on the phone shows, in
plain English, what ran, what failed and what changed, and it retries failed nights by itself. A second tier
(encrypted, append-only S3 Glacier Deep Archive plus a browsable index) is designed and documented, but not built yet.

<p align="center"><img src="docs/img/dashboard.png" width="300" alt="Backup Status app on the phone"></p>

> **Status:** tier 1 (iCloud → phone, Google Takeout → phone, dashboard, retries, Android app) runs daily on a
> HarmonyOS 4.2 / Android 12 phone. Tier 2 (phone → S3) is a [design](docs/tier2-s3.md) only.

## Why

| | Cost for ~50 GB of photos | Notes |
|---|---|---|
| iCloud+ 50 GB | $0.99/mo, $11.88/yr | Jumps to $2.99/mo at 200 GB |
| Google One 100 GB | $1.99/mo, $23.88/yr | |
| **pocket-vault tier 1** | **$0** | A phone you already own, plugged in at home |
| **+ tier 2, S3 Deep Archive** | **~$0.05/mo** | $0.00099/GB-mo; restores take 12–48 h and cost money |

Once the phone (plus S3) holds a verified copy, the cloud services only need to hold *recent* photos, which fits in
the free tiers (iCloud 5 GB, Google 15 GB). See [docs/cost.md](docs/cost.md) for the full comparison and chart.

## How it works

```mermaid
flowchart LR
  subgraph cloud["Cloud (paid today)"]
    IC["iCloud<br/>Photos · Drive · Contacts<br/>Calendar · Reminders · Notes"]
    GP["Google Photos"]
  end
  subgraph phone["Phone at home · Termux"]
    direction TB
    WD["watchdog<br/>(runit, every 2 min)"] -->|"03:00 daily"| NI["icloud-nightly"]
    NI --> P1["icloudpd<br/>(photos)"]
    NI --> P2["rclone copy<br/>(iCloud Drive)"]
    NI --> P3["icloud_export.py<br/>(pyicloud data)"]
    GI["gphotos-import<br/>(Takeout zips)"]
    BD["backup-dash<br/>:8099 · retry engine"]
    BK[("Backup/<br/>iCloud-Photos · iCloud-Drive<br/>iCloud-Data · Google-Photos")]
    P1 & P2 & P3 & GI --> BK
    BD -. "reads logs, scans" .-> BK
    BD -->|"retry / start"| NI
    BD -->|"auto-start"| GI
    APP["Backup Status app<br/>(WebView)"] --> BD
  end
  IC -->|"copy only, never deletes"| P1 & P2 & P3
  GP -->|"Takeout zip via email link"| GI
  BK -. "tier 2 (planned): rclone crypt, append-only" .-> S3[("S3 Glacier Deep Archive<br/>+ index in S3 Standard")]
```

More diagrams (nightly sequence, retry state machine, Takeout import, tier 2, file layout):
**[docs/architecture.md](docs/architecture.md)**.

## Safety rules the code follows

- **Copy only.** Nothing is ever deleted or changed in iCloud or Google. Every cloud deletion is a manual step
  you do yourself, after the phone copy (and ideally tier 2) has been verified.
- iCloud Drive files that change are kept: the old version moves to `iCloud-Drive-archive/<date>/`.
- The Takeout importer only *adds* files, never deletes the zip, and skips files that are byte-identical
  (SHA-256) to ones already in `iCloud-Photos/`.
- The dashboard answers only tailnet (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`) and loopback clients. Every
  state-changing request needs an `X-Backup-Dash: 1` header. It never reads cookies or `rclone.conf`.
- Sign-ins (Apple password, 2FA) are always typed by you. Nothing here stores them in the repo.

## Repository layout

| Path | What |
|---|---|
| `termux/bin/icloud-nightly` | The nightly job: photos → drive → data snapshot (keeps 14 daily) |
| `termux/bin/icloud-sync`, `icloud-login`, `icloud-common.sh` | [icloudpd](https://github.com/icloud-photos-downloader/icloud_photos_downloader) wrappers (inside a proot Ubuntu), with a retry for PyInstaller self-extract failures |
| `termux/bin/drive-sync`, `drive-login` | iCloud Drive → phone with [rclone](https://rclone.org/iclouddrive/) `copy --backup-dir` |
| `termux/bin/icloud_export.py` | Contacts, Calendar, Reminders and Notes to JSON/HTML via [pyicloud](https://github.com/timlaing/pyicloud) |
| `termux/bin/gphotos-import` | Google Takeout importer: integrity check, date fix-up from the JSON sidecars, dedupe, metadata log |
| `termux/bin/albums-check` | Read-only listing of the Hidden and Recently Deleted albums |
| `termux/service/watchdog/run` | Keep-alive loop: wake lock, sshd, Tailscale, first-sync resumes, 03:00 trigger |
| `dashboard/backup-dash`(`.html`) | Python stdlib web server: status, changelog, retry engine, plain-English UI |
| `android/` | 60-line WebView app ("Backup Status"), built on the phone itself, no Android Studio |
| `install.sh` | Copies everything into place in Termux (idempotent; `--check` for a dry run) |
| `tests/` | `python3 -m unittest discover tests` (Takeout import, dedupe, re-run) |
| `scripts/check-private.sh`, `.githooks/` | Personal-data and secret scanner, run by the pre-commit hook and CI |
| `AGENTS.md`, `CLAUDE.md` | Check-in guide for contributors and coding agents |

## Quick start

Full walkthrough: **[docs/setup.md](docs/setup.md)**. Short version, in Termux on the phone:

```bash
pkg install git python rclone proot-distro termux-services openssh
git clone https://github.com/<you>/pocket-vault && cd pocket-vault
./install.sh
proot-distro install ubuntu   # then install icloudpd + pyicloud inside it (docs/setup.md step 3)
icloud-login                   # Apple ID password + 2FA, typed by you
drive-login                    # rclone iCloud Drive sign-in
icloud-sync start              # first full photo download (hours)
```

Then open `http://127.0.0.1:8099/` on the phone, or build the [Backup Status app](docs/android-app.md).

## Docs

- [Architecture](docs/architecture.md): components, diagrams, state files
- [Setup](docs/setup.md): phone prep (keeping it alive on aggressive OEM ROMs), Termux, sign-ins
- [Operations](docs/operations.md): sign-in renewals, retries, the dashboard, restoring files
- [Google Photos → phone](docs/google-takeout.md): the Takeout route, and why the API can't do it
- [Tier 2: S3 Deep Archive + index](docs/tier2-s3.md): design, IAM policy, costs (not built yet)
- [Cutting the subscriptions](docs/cost.md#the-plan-to-cut-subscriptions): phased plan, prices
- [Security](SECURITY.md): what secrets live on the phone and how they're protected

## Limits

- iCloud web access must stay on, so Advanced Data Protection has to be off. Apple asks you to re-approve the
  icloudpd session about every 2 months and the rclone Drive token every 30 days. The dashboard counts down both.
- iCloud Messages, Health and device backups are not reachable this way.
- One phone is one copy at one location. Tier 2 (off-site) or a USB SSD is what makes it a real backup.

## Contributing

Read [AGENTS.md](AGENTS.md) first. This repo is public, so every commit has to pass the personal-data scanner
(`git config core.hooksPath .githooks` turns it on), and the copy-only safety rules can't be weakened.

## License

MIT. Built on icloudpd, rclone, pyicloud and Termux. Not affiliated with Apple, Google or Amazon.
