# Operations

## What needs you, and how often

| When | What | Command (from your computer) |
|---|---|---|
| About every 2 months | Apple asks to re-approve the icloudpd session | `ssh -t phone icloud-login`, then re-copy the cookies for pyicloud ([setup step 5](setup.md#5-sign-in-you-type-the-password-and-the-2fa-code)) |
| Every 30 days | rclone iCloud Drive trust token expires | `ssh -t phone drive-login` |
| After a phone reboot | adb loopback (only used for Tailscale auto-reconnect) | `adb tcpip 5555` over USB |
| Once a quarter | Restore drill: pick 5 random files and open them from the backup | see below |

The dashboard's **Sign-ins that expire** section counts these down. It raises a warning 7 days before an
expiry and a red alert at 2 days.

## Reading the dashboard

- The **top summary** is the one line to check: green means everything ran, yellow means something needs a look
  but backups are working, red means you need to act.
- **Missed nights** happen when the phone was off or offline at 03:00. That isn't an error: the retry engine
  catches up, and the next nightly copies everything that's missing anyway.
- The **changelog** lists files added, removed or modified under `Backup/` between scans (every 10 min).
  A *removed* entry there means something deleted files on the phone. iCloud deletions never propagate.

## Retries

Automatic retries happen at +10 min, +30 min, +2 h and +6 h after a failed or missed night, never between
02:30 and 04:30, and never for sign-in errors. To retry now, tap **Retry backup now** (it asks you to tap a
second time to confirm), or:

```bash
curl -X POST -H 'X-Backup-Dash: 1' http://<phone>:8099/api/run
curl -X POST -H 'X-Backup-Dash: 1' 'http://<phone>:8099/api/autoretry?on=0'   # pause auto-retry
```

## Logs

```bash
tail -50 ~/.icloudpd/logs/nightly.log            # per-step ok/FAILED
icloud-sync log 50; drive-sync log 50
tail $PREFIX/var/log/sv/watchdog/current          # tai64 timestamps: pipe through `tai64nlocal`
tail ~/.backup-dash/gphotos-import.log
backup-dash status | python3 -m json.tool | less
```

## Restoring

Everything is ordinary files on shared storage.

- **One photo:** use any file manager or gallery app, or `scp phone:/storage/emulated/0/Backup/iCloud-Photos/2024/05/IMG_1234.HEIC .`
- **Everything, to a computer:** `rsync -av --progress -e 'ssh -p 8022' <user>@<phone>:/storage/emulated/0/Backup/ ./Backup/`
- **An older version of an iCloud Drive file:** look in `iCloud-Drive-archive/<date>/`.
- **Contacts:** `iCloud-Data/<date>/contacts.json` has every field. Convert it to vCard if you need to re-import.
- **Notes:** `iCloud-Data/<date>/notes/` holds archival HTML plus assets. Locked notes are skipped, by design.
- **From tier 2 (S3):** see [tier2-s3.md](tier2-s3.md#restore).

## Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `photos FAILED` with `Standard library module ... was not found` | icloudpd (PyInstaller) failed to self-extract under proot | Already retried 5×. If it persists, run `proot-distro login ubuntu -- icloudpd --version` |
| `drive FAILED` + `401` / `trust token` | rclone token expired | `drive-login` |
| `data FAILED` + `TRY_AGAIN_LATER` | iCloud is still indexing | Retried automatically (6 × 60 s) |
| Watchdog log goes silent | Termux got killed by the OS | Recheck [battery settings](setup.md#1-keep-the-phone-alive) |
| Dashboard 403 from your laptop | You're not on the tailnet (LAN clients are refused on purpose) | Connect Tailscale |
