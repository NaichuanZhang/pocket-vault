# Architecture

pocket-vault is a handful of shell and Python scripts held together by three Termux pieces:
**Termux:Boot** (runs at boot), **runit** (`termux-services`, supervises long-running loops) and a
**proot Ubuntu** (runs `icloudpd` and `pyicloud`, which need glibc). Termux has no cron daemon, so
scheduling is done by the watchdog loop and the dashboard's retry engine.

## 1. Components

<p align="center"><a href="diagrams/overview.html"><img src="diagrams/overview.svg" alt="Components" width="100%"></a></p>

<sub>Made with [archify](https://github.com/tt-a1i/archify) from [`overview` spec](diagrams/) · download the `.html` for the interactive version (search, trace, explanations).</sub>

| Component | Runs as | Writes |
|---|---|---|
| `start-server` | Termux:Boot, once per boot | `~/boot.log` |
| `watchdog` | runit service | one status line per tick to `$PREFIX/var/log/sv/watchdog/current` |
| `icloud-nightly` | started by watchdog or retry engine | `~/.icloudpd/logs/nightly.log`, `Backup/*` |
| `icloud-sync`, `drive-sync` | CLI; `start` backgrounds itself with a pid file | `~/.icloudpd/{sync,drive}.pid`, logs |
| `gphotos-import` | started by backup-dash, or CLI | `Backup/Google-Photos/`, `~/.backup-dash/gphotos.json` |
| `backup-dash` | runit service | only `~/.backup-dash/` (never `Backup/`, never iCloud) |

## 2. The nightly run

<p align="center"><a href="diagrams/nightly.html"><img src="diagrams/nightly.svg" alt="Nightly run sequence" width="100%"></a></p>

<sub>Made with [archify](https://github.com/tt-a1i/archify) from [`nightly` spec](diagrams/) · download the `.html` for the interactive version (search, trace, explanations).</sub>

Each step is independent: a failed photo step does not stop the Drive step. The dashboard decides
"succeeded" from the per-step `ok` / `FAILED` lines, not from the `nightly-last-ok` marker (that marker
only means "ran today").

## 3. Retry engine

Runs inside `backup-dash` every 60 s. State: `~/.backup-dash/retry.json`.

<p align="center"><a href="diagrams/retry.html"><img src="diagrams/retry.svg" alt="Retry engine lifecycle" width="100%"></a></p>

<sub>Made with [archify](https://github.com/tt-a1i/archify) from [`retry` spec](diagrams/) · download the `.html` for the interactive version (search, trace, explanations).</sub>

- **No retry on sign-in errors.** Retrying can't fix an expired Apple session, and repeated failed
  sign-ins can make Apple lock the account. The UI tells you which `*-login` command to run.
- **Quiet window 02:30–04:30**, so a retry never collides with the scheduled nightly.
- **One job at a time.** "Active" means any of these processes is alive: `icloud-nightly`, `icloudpd`,
  `rclone copy icloud:`, `icloud_export.py`, `drive-sync _bg`, `gphotos-import run`.
- Manual runs and the auto-retry on/off switch are `POST /api/run` and `POST /api/autoretry?on=0|1`, both
  requiring the `X-Backup-Dash: 1` header. A plain HTML form or another site can't send that header, so
  cross-site requests fail.

## 4. Google Photos import

<p align="center"><a href="diagrams/takeout.html"><img src="diagrams/takeout.svg" alt="Google Takeout import data flow" width="100%"></a></p>

<sub>Made with [archify](https://github.com/tt-a1i/archify) from [`takeout` spec](diagrams/) · download the `.html` for the interactive version (search, trace, explanations).</sub>

The iCloud hash index is cached in `~/.backup-dash/icloud-sha256.json`, keyed by path, size and mtime, so
only new iCloud files get hashed again. Why Takeout and not an API: see [google-takeout.md](google-takeout.md).

## 5. Tier 2 (planned)

<p align="center"><a href="diagrams/tier2.html"><img src="diagrams/tier2.svg" alt="Tier 2 S3 archive design" width="100%"></a></p>

<sub>Made with [archify](https://github.com/tt-a1i/archify) from [`tier2` spec](diagrams/) · download the `.html` for the interactive version (search, trace, explanations).</sub>

Details, IAM policy and cost: [tier2-s3.md](tier2-s3.md).

## 6. Files on the phone

```
/storage/emulated/0/Backup/            # $BACKUP_ROOT, shared storage (survives a Termux reinstall)
├── iCloud-Photos/YYYY/MM/…            # icloudpd, originals + live-photo .MOV
├── iCloud-Drive/…                     # rclone copy of iCloud Drive
├── iCloud-Drive-archive/YYYY-MM-DD/…  # old versions of files that changed in iCloud
├── iCloud-Data/YYYY-MM-DD/            # contacts.json, calendar-events-*.json, reminders-*.json, notes/
├── Google-Photos/YYYY/MM/…            # from Takeout
│   └── _takeout/<zip>.jsonl           # per-item metadata + dedupe record
~/.icloudpd/                           # icloudpd state — SECRET: cookies/, pyicloud-session/
│   ├── config.env                     # APPLE_ID, DOMAIN
│   ├── logs/{sync,drive,nightly}.log
│   └── initial-done, drive-initial-done, nightly-started, nightly-last-ok, drive-login-at
~/.config/rclone/rclone.conf           # SECRET: iCloud Drive trust token, obscured password
~/.backup-dash/                        # dashboard state (no secrets)
    ├── manifest.json.gz, changes.jsonl  # last scan + changelog
    ├── retry.json                       # retry engine
    ├── gphotos.json, gphotos-import.log # Takeout import
    └── icloud-sha256.json               # hash cache for dedupe
```

## 7. HTTP API

| Method | Path | Notes |
|---|---|---|
| GET | `/` | the UI (`backup-dash.html`) |
| GET | `/api/status` | everything the UI shows, as JSON |
| GET | `/api/changes?n=` | changelog entries |
| GET | `/api/log?name=nightly\|drive\|photos\|watchdog\|gphotos&n=` | tail of a log |
| POST | `/api/rescan` | rescan `Backup/` now |
| POST | `/api/run` | start the nightly now (manual retry) |
| POST | `/api/autoretry?on=0\|1` | switch automatic retries on or off |

Every POST needs `X-Backup-Dash: 1`. Requests from outside loopback or the tailnet get `403`.

## Design choices

- **Stdlib only** for the dashboard and importer (Python's `http.server`, `zipfile`, `hashlib`), so there's
  nothing to `pip install` on the phone and nothing to break on a Termux upgrade.
- **The phone is the source of truth.** It has the originals and does the uploads, so the index lives
  there and is mirrored to S3 (S3 Standard, not Deep Archive) for when the phone is gone.
- **Logs are the interface.** The jobs print simple `step ok` / `step FAILED rc=N` lines, and the dashboard
  parses them. You can still check any job by hand with `tail`.
