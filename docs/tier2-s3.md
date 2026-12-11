# Tier 2: S3 Glacier Deep Archive + index

> **Infrastructure:** [`infra/`](../infra/README.md) creates the bucket, lifecycle rules, the append-only phone user and an optional budget alert (AWS CDK). The phone-side upload job and index are not built yet.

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
| Storage class | `DEEP_ARCHIVE`, set at upload (`--s3-storage-class DEEP_ARCHIVE`) | $0.00099/GB-mo; uploading straight to it avoids lifecycle transition fees |
| Bucket | Versioning on; optional Object Lock (governance, 1 yr) | A changed file keeps its old version |
| Credentials on the phone | IAM user limited to `PutObject`, `GetObject`, `ListBucket`, `RestoreObject`, **no `DeleteObject`** | A compromised phone can add files but can't wipe the archive |
| Schedule | After a successful nightly, run by the backup-dash retry engine, outside 02:30–04:30 | Same retry policy as tier 1 |
| Verify | Weekly `rclone cryptcheck` (MD5 check, no download needed) | Catches silent corruption or upload gaps |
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

## rclone remotes (sketch)

```ini
[s3arch]
type = s3
provider = AWS
region = us-west-2
storage_class = DEEP_ARCHIVE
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
rclone copy "$BACKUP_ROOT" vault: --exclude '.gp-*/**' --transfers 4 --bwlimit 08:00,4M 23:00,off
rclone cryptcheck "$BACKUP_ROOT" vault: --one-way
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

## Restore

```bash
# 1. find the file in the index (catalog.sqlite / thumbnails), then:
rclone backend restore vault:iCloud-Photos/2024/05 -o priority=Bulk -o lifetime=7
# 2. wait 12–48 h, then
rclone copy vault:iCloud-Photos/2024/05 ./restore/
```

## Open questions before building

- Whether to add a USB SSD as a second *local* copy, so a dead phone doesn't mean a paid 48 h restore.
