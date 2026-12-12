# Tier 2: S3 Glacier Deep Archive + index

> **Infrastructure:** [`infra/`](../infra/README.md) creates the bucket, lifecycle rules, the append-only phone user and an optional budget alert (AWS CDK). The upload job is `termux/bin/tier2-sync`, and the index is `termux/bin/vault-index`.

Tier 1 keeps one copy, in one place, on one device. Tier 2 adds an **off-site, append-only** copy, encrypted on
the phone by default, that costs about **$1 per TB per month**.

## Goals

1. Survives the phone being lost, wiped or stolen, and survives a bad script or a compromised phone
   deleting things.
2. In encrypted mode (the default), AWS never sees plaintext file contents or names.
3. You can browse what's in the archive (thumbnails, dates, places) **without** paying for a restore.
4. Restores are rare, slow (12–48 h) and cheap. That's the deal Deep Archive offers.

## Design

| Piece | Choice | Why |
|---|---|---|
| Transport | `rclone copy` (never `sync`) | Nothing deleted on the phone is ever deleted in S3 |
| Encryption | rclone `crypt` remote over the S3 remote | Encrypted on the phone; names and contents are both encrypted |
| Storage class | `DEEP_ARCHIVE`: either set at upload, or upload as `STANDARD` and let the day-0 lifecycle rule move it | $0.00099/GB-mo. Some AWS Organizations block Glacier/Deep Archive *uploads* with an SCP; the lifecycle route still works and costs about the same (a transition is $0.05 per 1,000, like a Deep Archive PUT, plus about a day in Standard). Objects under 128 KB stay in Standard, which costs pennies |
| Bucket | Versioning on; optional Object Lock (governance, 1 yr) | A changed file keeps its old version |
| Credentials on the phone | Two IAM users. **Backup** (`<bucket>-phone`, in `tier2.conf`, used nightly) can only upload and list. **Restore** (`<bucket>-restore`, in `restore.conf`, used by hand) can only read and request restores. Neither can delete | A compromised phone can add files but can't wipe the archive, and the nightly job can't start a paid restore by mistake |
| Schedule | After a successful nightly, run by the backup-dash retry engine, outside 02:30–04:30 | Same retry policy as tier 1 |
| Verify | `tier2-sync check`: name + size against the bucket listing (no retrieval) | Catches upload gaps. `rclone cryptcheck` can't be used on Deep Archive: it needs to read each object's header |
| Restore drill | Quarterly: Bulk-restore 5 random files and open them | Proves both the passphrase and the procedure work |

### Encrypted or plain (`TIER2_ENCRYPT` in `vault.conf`)

| | Encrypted (`TIER2_ENCRYPT=1`, default) | Plain (`TIER2_ENCRYPT=0`) |
|---|---|---|
| Bucket prefixes | `data/` (archive), `index/` (index) | `photos/` (archive), `catalog/` (index) |
| rclone remotes | `vault:` / `vault-index:` (crypt) | `vault-plain:` / `vault-plain-index:` (alias) |
| Who can read it | Only someone with the crypt passwords | Anyone with either access key, a shell on the phone, or your AWS account |
| Browse in the AWS console | No (names are ciphertext) | Yes, same paths as on the phone (downloading still needs a restore) |
| Lose the passwords | Archive is unreadable, forever | Nothing to lose |
| Verify | `tier2-sync check`: name + size | `tier2-sync check`: MD5 per file from the listing, works in Deep Archive too |

SSE-S3 (AWS-managed AES-256) is on in both modes; it is AWS's default for every object and can't be turned off.
It protects AWS's disks, not against key holders.

**Switching an existing archive** is a re-upload, not a setting: add the plain remotes to `tier2.conf` and
`restore.conf` (`type = alias`, `remote = <s3 remote>:YOUR-BUCKET/photos` and `.../catalog`), set
`TIER2_ENCRYPT=0`, run `tier2-sync run`, then `tier2-sync check` and `vault-index run`. Once the plain copy is
verified, retire the encrypted one with `cdk deploy -c retireEncrypted=true` (a lifecycle rule that expires
`data/` and `index/`; Deep Archive objects younger than 180 days are billed for the rest of their minimum).
Keep the crypt passwords until that has finished.

### The index (`vault-index`)

Deep Archive objects can't be read without a restore, so `termux/bin/vault-index` keeps a browsable index on the
phone and mirrors it to **S3 Standard** under `index/` (encrypted) or `catalog/` (plain) (about $0.023/GB-mo; roughly 300 MB for
17k files). Restore only what the index shows you need.

| Piece | On the phone (`~/.local/share/pocket-vault/index/`) | In S3 (`vault-index:` / `vault-plain-index:`) |
|---|---|---|
| Catalog | `catalog.sqlite`, table `files`, one row per file under `$BACKUP_ROOT` | `catalog.sqlite.gz` (a gzipped `VACUUM INTO` snapshot, ~10 MB for 17k files) |
| Thumbnails | `thumbs/YYYY-MM/<sha256[:16]>.jpg`, 320 px, content-addressed | `thumbs/YYYY-MM.zip`, one zip per month, so there are few objects |

Columns in `files`:

- **Identity:** `path`, `source` (icloud-photos / google-photos / icloud-drive / icloud-data), `kind`
  (image / raw / video / other), `size`, `mtime`, `sha256`, `dup_of`, `on_phone`.
- **When and where:** `taken_at` (ISO 8601, with an offset when the camera recorded one), `taken_src` (exif /
  quicktime / google / mtime), `gps_lat`, `gps_lon`, `gps_alt`.
- **Camera:** `make`, `model`, `lens`, `iso`, `fnumber`, `exposure`, `focal_length`, `width`, `height`,
  `orientation`, `duration`.
- **Google Takeout:** `title`, `description`, `people`, `albums` (from the sidecars that gphotos-import recorded).
- **Live Photos:** `content_id` and `live_pair`. The still and the video are paired by Apple's
  ContentIdentifier, or for Google exports, which drop it, by name and a duration of 4 s or less.
- **All metadata:** `exif_json`, the full `exiftool -json -G -n -a` output for the file.
- **Archive:** `s3_key` (the object key: `data/<ciphertext>` or `photos/<path>`), `s3_size`, `s3_uploaded`, `s3_seen`, filled in by
  `vault-index s3` from a bucket *listing*, so it costs no retrieval.

How it runs:

- Thumbnails:
  - **HEIC:** the small preview the camera embeds (`vips copy file.heic[thumbnail]`, already rotated by libheif),
    then shrunk to 320 px. About 5× faster than decoding the full 12 MP image, which remains the fallback.
  - **JPEG / PNG:** `vipsthumbnail`, which shrinks on load and auto-rotates.
  - **RAW:** the camera's embedded JPEG (`exiftool -b -JpgFromRaw`).
  - **Video:** an `ffmpeg` poster frame, decoding only the keyframe at or after 1 s.

  A failure is recorded in `thumb_err` and doesn't stop the run.
- Work runs in parallel: `VAULT_INDEX_JOBS` workers (default: CPU cores minus 2, at most 5) for hashing, exiftool
  batches and thumbnails. Measured on an 8-core phone while an upload was running: HEIC 1 → 11 files/s, video 1 → 7 files/s, and about 9 files/s
  overall. That is roughly 30 minutes for a first build of 17k files.
- Runs are incremental: a file is re-read only if its size or mtime changed. A file that leaves the phone keeps its row with
  `on_phone = 0`, because the archive still has it.
- `tier2-sync` runs `vault-index run` (update, then s3, then mirror) after every successful upload. 
- The dashboard's **Browse all photos** page (`/gallery`) reads the catalog read-only. It shows a grid by month,
  search, and a detail sheet with the full metadata. A dot shows whether each file is confirmed in the archive.
- `vault-index` itself is stdlib Python. It calls `exiftool`, `vipsthumbnail` and `ffmpeg`
  (`pkg install exiftool libvips ffmpeg`; `install.sh` does this).

The **phone is the source of truth** for the index: it has the originals and does the uploads. Keeping the index only on the phone
would lose it exactly when you need it. Keeping it only in S3 would turn every update into a read-modify-write over the
network.

## IAM policy (phone user)

`infra/lib/vault-stack.ts` is the source of truth. It also explicitly denies every delete and bucket-configuration action, both on the user and in the bucket policy. In short:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow", "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
      "Resource": "arn:aws:s3:::YOUR-BUCKET" },
    { "Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject", "s3:RestoreObject", "s3:GetObjectVersion"],
      "Resource": "arn:aws:s3:::YOUR-BUCKET/*" }
  ]
}
```

Deletions and lifecycle changes go through a separate admin identity that never lives on the phone.

## rclone remotes

```ini
[s3arch]
type = s3
provider = AWS
region = us-west-2
storage_class = DEEP_ARCHIVE   # or STANDARD if your org blocks archive-class uploads (see above)
no_check_bucket = true   # the phone user may not create buckets
# access_key_id / secret_access_key: phone IAM user

[vault]
type = crypt
remote = s3arch:YOUR-BUCKET/data
filename_encryption = standard
# password / password2: generated with `rclone config`, kept in your password manager.
# Lose these and the archive can't be read.
```

```bash
tier2-sync run       # rclone copy $BACKUP_ROOT vault: --update --use-server-modtime, Wi-Fi only, bandwidth-capped
tier2-sync check     # rclone check --one-way (listing only): --size-only when encrypted, MD5 when plain
```

## Cost, for 50 GB and about 10k files

| Item | Price (us-west-2) | Monthly |
|---|---|---|
| Deep Archive storage | $0.00099/GB-mo | $0.05 |
| Index in Standard (0.2 GB) | $0.023/GB-mo | $0.005 |
| PUT requests, first upload (one-time) | $0.05 per 1,000 | $0.50 once |
| Per-object overhead (40 KB billed as Standard, 8 KB as DA) | n/a | under $0.01 |
| **Full restore** (rare) | Bulk $0.0025/GB + egress $0.09/GB | about $4.60 once |

Watch out for:

- **180-day minimum.** Anything deleted or overwritten sooner is billed for the full 180 days. The
  `iCloud-Data/` daily snapshots add a few cents a year.
- **Glacier Instant Retrieval** ($0.004/GB-mo, about 4× the cost) is the alternative if you need
  millisecond access. With the index, Deep Archive is usually enough.

## Running it

- `~/.config/pocket-vault/tier2.conf` holds the backup identity's remotes (`vault:`, `vault-index:`), and
  `restore.conf` the restore identity's (`vault-restore:`). Both are mode 600 and never committed or printed.
- The watchdog starts `tier2-sync` once the night's iCloud refresh has succeeded, and retries every 2 h
  until it has succeeded that day. It only runs on Wi-Fi.
- The upload is capped by `TIER2_BWLIMIT` in `vault.conf` (default `08:00,2M 23:00,6M`). An uncapped first upload
  can saturate a home uplink badly enough that the phone drops off Tailscale.
- State is kept in `~/.backup-dash/tier2/state.json`, with the log in `upload.log`.
- Encrypted mode: save both crypt passwords in a password manager **before** relying on the archive. Without them nobody,
  including you, can read it.

## Freeing iCloud (`icloud-prune`, opt-in)

Set `ICLOUD_PRUNE_KEEP_DAYS=N` in `vault.conf` and the daily order becomes **download** (`icloud-nightly`) →
**upload** (`tier2-sync`) → **delete from iCloud** (`icloud-prune`, started by `tier2-sync` after a successful run).
It skips (and the next night tries again) unless the upload succeeded today, `rclone check` finds every file under
`iCloud-Photos/` in the archive, and no other icloudpd run is going. Then `icloudpd --keep-icloud-recent-days N`
deletes assets older than N days that exist on the phone. Deleted items sit in iCloud's Recently Deleted for 30 days,
and they disappear from every device that uses iCloud Photos. Apple throttles bulk deletes (roughly 600 in a row);
a throttled run stops, and the rest go the next night. `icloud-prune dry-run` lists what would go; `icloud-prune
status` shows the last result (state in `~/.backup-dash/icloud-prune/`).

## Restore

```bash
# 1. find the file in the index (catalog.sqlite / thumbnails), then:
# (crypt remotes can't issue restores: use the underlying S3 remote with the encrypted path, or in plain
#  mode simply the plain path, e.g. s3restore:YOUR-BUCKET/photos/iCloud-Photos/2024/05)
rclone backend restore <s3-remote>:YOUR-BUCKET/photos/iCloud-Photos/2024/05 -o priority=Bulk -o lifetime=7
# 2. wait 12–48 h, then
rclone copy vault-plain:iCloud-Photos/2024/05 ./restore/    # or vault: in encrypted mode
```

## Open questions before building

- Whether to add a USB SSD as a second *local* copy, so a dead phone doesn't mean a paid 48 h restore.
