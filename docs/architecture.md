# Architecture

pocket-vault is a handful of shell and Python scripts held together by three Termux pieces:
**Termux:Boot** (runs at boot), **runit** (`termux-services`, supervises long-running loops) and a
**proot Ubuntu** (runs `icloudpd` and `pyicloud`, which need glibc). Termux has no cron daemon, so
scheduling is done by the watchdog loop and the dashboard's retry engine.

## 1. Components

```mermaid
flowchart TB
  subgraph boot["Boot"]
    TB["Termux:Boot<br/>~/.termux/boot/start-server"] -->|"wake lock,<br/>start runit"| RS["runsvdir"]
  end
  RS --> WD["watchdog (runit)<br/>loop every 120 s"]
  RS --> BD["backup-dash (runit)<br/>HTTP :8099 + threads"]
  RS --> SSH["sshd :8022"]

  WD -->|"re-take wake lock,<br/>restart sshd"| SSH
  WD -->|"reconnect VPN via adb loopback"| TS["Tailscale app"]
  WD -->|"until first full pass done"| IS["icloud-sync start"]
  WD -->|"until first full pass done"| DS["drive-sync start"]
  WD -->|"hour 03, once a day"| NI["icloud-nightly"]

  subgraph ub["proot Ubuntu"]
    ICPD["icloudpd"]
    PYI["pyicloud → icloud_export.py"]
  end
  NI -->|"1"| ICPD
  NI -->|"2 · drive-sync once"| RC["rclone copy icloud:"]
  NI -->|"3"| PYI
  IS --> ICPD

  subgraph bdt["backup-dash threads"]
    SC["scanner (600 s)<br/>manifest + changelog"]
    RT["retry loop (60 s)"]
    HTTP["HTTP API + UI"]
  end
  BD --- SC & RT & HTTP
  RT -->|"failed / missed night"| NI
  RT -->|"finished takeout-*.zip"| GI["gphotos-import run"]
  APP["Backup Status app"] -->|"http://127.0.0.1:8099"| HTTP
  LAP["Laptop on tailnet"] -->|"http://&lt;tailnet-ip&gt;:8099"| HTTP
```

| Component | Runs as | Writes |
|---|---|---|
| `start-server` | Termux:Boot, once per boot | `~/boot.log` |
| `watchdog` | runit service | one status line per tick to `$PREFIX/var/log/sv/watchdog/current` |
| `icloud-nightly` | started by watchdog or retry engine | `~/.icloudpd/logs/nightly.log`, `Backup/*` |
| `icloud-sync`, `drive-sync` | CLI; `start` backgrounds itself with a pid file | `~/.icloudpd/{sync,drive}.pid`, logs |
| `gphotos-import` | started by backup-dash, or CLI | `Backup/Google-Photos/`, `~/.backup-dash/gphotos.json` |
| `backup-dash` | runit service | only `~/.backup-dash/` (never `Backup/`, never iCloud) |

## 2. The nightly run

```mermaid
sequenceDiagram
  autonumber
  participant W as watchdog
  participant N as icloud-nightly
  participant P as icloudpd (proot)
  participant R as rclone
  participant X as icloud_export.py (proot)
  participant D as backup-dash
  W->>W: hour == 03 and nightly-started != today
  W->>N: nohup icloud-nightly
  N->>P: --until-found 50 (stop after 50 already-saved items)
  P-->>N: photos ok / FAILED rc=N
  N->>R: copy icloud: → iCloud-Drive/ --backup-dir iCloud-Drive-archive/DATE
  R-->>N: drive ok / FAILED
  N->>X: contacts, calendars, reminders, notes → iCloud-Data/DATE/
  X-->>N: data ok / FAILED (keeps the 14 newest snapshots)
  N->>N: "=== nightly end" in nightly.log
  D->>D: parse nightly.log: per-step status, counts, sign-in errors
  D->>D: night failed or missed → schedule retry
```

Each step is independent: a failed photo step does not stop the Drive step. The dashboard decides
"succeeded" from the per-step `ok` / `FAILED` lines, not from the `nightly-last-ok` marker (that marker
only means "ran today").

## 3. Retry engine

Runs inside `backup-dash` every 60 s. State: `~/.backup-dash/retry.json`.

```mermaid
stateDiagram-v2
  [*] --> Healthy
  Healthy --> Incident: night FAILED, or 03:00 slot missed (+90 min grace)
  Incident --> Waiting: schedule attempt n at +10m, +30m, +2h, +6h
  Waiting --> Running: time reached and outside 02:30–04:30 and no backup job active
  Running --> Healthy: all steps ok
  Running --> Waiting: failed, attempts left
  Running --> GaveUp: failed after attempt 4
  Incident --> Blocked: failure is a sign-in error (re-auth needed)
  Blocked --> Healthy: user signs in, taps "Retry backup now", run ok
  GaveUp --> Healthy: next nightly ok, or manual run ok
  Healthy --> Running: manual "Retry backup now"
```

- **No retry on sign-in errors.** Retrying can't fix an expired Apple session, and repeated failed
  sign-ins can make Apple lock the account. The UI tells you which `*-login` command to run.
- **Quiet window 02:30–04:30**, so a retry never collides with the scheduled nightly.
- **One job at a time.** "Active" means any of these processes is alive: `icloud-nightly`, `icloudpd`,
  `rclone copy icloud:`, `icloud_export.py`, `drive-sync _bg`, `gphotos-import run`.
- Manual runs and the auto-retry on/off switch are `POST /api/run` and `POST /api/autoretry?on=0|1`, both
  requiring the `X-Backup-Dash: 1` header. A plain HTML form or another site can't send that header, so
  cross-site requests fail.

## 4. Google Photos import

```mermaid
flowchart LR
  A["takeout.google.com<br/>Photos only, .zip, email link"] --> B["Download link opened<br/>in Firefox on the phone"]
  B --> C{"Download/takeout-*.zip<br/>no .part file and<br/>size stable 120 s?"}
  C -- no --> C
  C -- yes --> D["zipfile.testzip()"]
  D -- corrupt --> F["state: failed<br/>(no auto retry, re-download)"]
  D -- ok --> E["for each media entry"]
  E --> G["find JSON sidecar<br/>(.supplemental-metadata, truncated<br/>names, (n) and -edited variants)"]
  G --> H["taken time: photoTakenTime →<br/>creationTime → date in filename →<br/>zip entry date"]
  H --> I{"sha256 already in<br/>iCloud-Photos/ or an<br/>earlier zip?"}
  I -- yes --> J["record only<br/>(dup_icloud / dup_takeout)"]
  I -- no --> K["Google-Photos/YYYY/MM/name<br/>(-gpN on collision),<br/>mtime = taken time"]
  J & K --> L["_takeout/&lt;zip&gt;.jsonl<br/>(time, GPS, albums, people,<br/>sha256, duplicate-of)"]
```

The iCloud hash index is cached in `~/.backup-dash/icloud-sha256.json`, keyed by path, size and mtime, so
only new iCloud files get hashed again. Why Takeout and not an API: see [google-takeout.md](google-takeout.md).

## 5. Tier 2 (planned)

```mermaid
flowchart LR
  BK[("phone Backup/")] -->|"rclone copy (never sync)<br/>after a successful nightly"| CR["rclone crypt<br/>(names + contents encrypted on the phone)"]
  CR --> DA[("S3 · DEEP_ARCHIVE<br/>versioned bucket")]
  IX["index builder<br/>SQLite metadata +<br/>320 px thumbs per month"] --> CR2["rclone crypt"] --> ST[("S3 · STANDARD<br/>index/ (browsable without a restore)")]
  BK --> IX
  IAM["IAM user on the phone:<br/>PutObject/List/Get only,<br/>no DeleteObject"] -.-> DA & ST
```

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
