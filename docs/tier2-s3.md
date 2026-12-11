# Tier 2: S3 Glacier Deep Archive + index

> **Infrastructure:** [`infra/`](../infra/README.md) creates the bucket, lifecycle rules, the append-only phone user and an optional budget alert (AWS CDK). The upload job is `termux/bin/tier2-sync`; the index is not built yet.

Tier 1 keeps one copy, in one place, on one device. Tier 2 adds an **off-site, encrypted, append-only** copy
that costs about **$1 per TB per month**.

## Goals

1. Survives the phone being lost, wiped or stolen, and survives a bad script or a compromised phone
   deleting things.
2. AWS never sees plaintext file contents or names.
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

### The index

Deep Archive objects can't be read without a restore, so a separate small index is kept in **S3 Standard**
(about $0.023/GB-mo, and only ~200 MB):

- `index/catalog.sqlite`: one row per file with path, size, SHA-256, taken time, dimensions, camera,
  duration, live-photo pair, GPS, album, S3 key, version id, upload time and storage class.
- `index/thumbs/YYYY-MM.zip`: 320 px JPEG thumbnails and video poster frames, packed per month so there are
  few objects.
- Encrypted with the same crypt key, and versioned.

The **phone is the source of truth** for the index: it has the originals and does the uploads. The index is
mirrored to S3 after every upload. Keeping it only on the phone would lose it exactly when you need it; keeping
it only in S3 would mean every update is a read-modify-write over the network.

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
tier2-sync check     # rclone check --size-only --one-way (listing only)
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
- Save both crypt passwords in a password manager **before** relying on the archive. Without them nobody,
  including you, can read it.

## Restore

```bash
# 1. find the file in the index (catalog.sqlite / thumbnails), then:
rclone backend restore vault:iCloud-Photos/2024/05 -o priority=Bulk -o lifetime=7
# 2. wait 12–48 h, then
rclone copy vault:iCloud-Photos/2024/05 ./restore/
```

## Open questions before building

- Whether to add a USB SSD as a second *local* copy, so a dead phone doesn't mean a paid 48 h restore.
