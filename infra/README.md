# infra: the tier-2 archive as code (AWS CDK)

This directory creates everything tier 2 ([../docs/tier2-s3.md](../docs/tier2-s3.md)) needs in AWS, and nothing else:

| Resource | What it is |
|---|---|
| S3 bucket | Private, versioned, TLS only, SSE-S3, **retained** if the stack is ever deleted. `data/` goes to Deep Archive; `index/` stays in Standard |
| Lifecycle | Safety net that moves anything under `data/` into Deep Archive. Overwritten versions expire after 365 days (`data/`) or 90 days (`index/`). Unfinished uploads are aborted after 7 days |
| IAM user `<bucket>-phone` | **Backup, used nightly.** It can upload and list. It can't restore (restores cost money), read old versions, delete, or change any bucket setting |
| IAM user `<bucket>-restore` | **Restore, used by hand.** It can list, read and request restores. It can't upload, delete or change settings |
| Denies | Every delete and settings action is explicitly denied for both users, on the user *and* in the bucket policy |
| Budget (optional) | Emails you when the month's actual cost passes 80% of the budget, or the forecast passes 100% |
| Object Lock (optional, off by default) | Governance-mode retention. It can only be turned on when the bucket is created |

The stack does **not** create an access key: CloudFormation would keep the secret in the stack. You create the
phone's key yourself in the IAM console after deploying.

There is no `cdk bootstrap` step. The app uses `LegacyStackSynthesizer`, which deploys with your own CLI credentials, and the template is only about
5 KB, so it is sent inline. Nothing besides this stack (no `CDKToolkit` stack, staging bucket or roles) is
created in your account.

## Deploy

You need Node 20+ and the AWS CLI v2. Use an **admin** identity, on a computer you control, and never on the
phone.

```bash
cd infra
npm ci
cp cdk.local.json.example cdk.local.json      # set bucketName (globally unique), optional alertEmail
                                               # cdk.local.json is gitignored

aws login --profile vault-admin               # browser sign-in; add --remote when on a box over SSH
npx cdk diff   --profile vault-admin          # review
npx cdk deploy --profile vault-admin          # prints BucketName, PhoneUserName, CreateAccessKey link
aws logout --profile vault-admin              # don't leave admin credentials lying around
```

Settings can also be passed on the command line, e.g. `-c bucketName=YOUR-BUCKET -c objectLockDays=365`.
Defaults are in `bin/app.ts`. A `-c` flag beats `cdk.local.json`, which beats the default:

| Context key | Default | Notes |
|---|---|---|
| `bucketName` | (required) | 3–54 characters, lowercase |
| `region` | `us-west-2` | |
| `alertEmail` | (none) | No email means no budget |
| `monthlyBudgetUsd` | `2` | |
| `dataNoncurrentDays` | `365` | At least 180, the Deep Archive minimum billed duration |
| `indexNoncurrentDays` | `90` | |
| `objectLockDays` | `0` | Must be chosen **before** the first deploy |
| `retireEncrypted` | `false` | `true` expires everything under `data/` + `index/` (the rclone-crypt prefixes) after a verified switch to plain mode; see docs/tier2-s3.md |

## After deploying: the keys

Create one access key per user. With the admin CLI that's `aws iam create-access-key --user-name <bucket>-phone`,
or use the `CreateAccessKey` console link. Then pipe the key straight into the phone's config files, never into chat
or a file you keep:

- `<bucket>-phone` goes into `~/.config/pocket-vault/tier2.conf`.
- `<bucket>-restore` goes into `~/.config/pocket-vault/restore.conf`.

Both files are mode 600. See [tier2-s3.md](../docs/tier2-s3.md#rclone-remotes) for the remotes, and set
`no_check_bucket = true`, because neither user may create buckets. To rotate a key, create a second one,
switch the phone to it, then deactivate the old one.

If your AWS Organization blocks Glacier/Deep Archive uploads (an SCP returns `explicit deny in a service control
policy` on `PutObject`), set `storage_class = STANDARD` on the phone. The `data-to-deep-archive` lifecycle rule then
moves objects into Deep Archive after upload.

## Develop

```bash
npm ci
npm run typecheck
npm test                                       # template assertions, no AWS account needed
npx cdk synth -c bucketName=example-bucket -q  # writes cdk.out/ (gitignored)
```

Tests check the guarantees listed in [../AGENTS.md](../AGENTS.md): the phone is never granted a delete or
reconfigure action, and the stack never creates keys or secrets.

## Removing it

`cdk destroy` removes the user, the policies and the budget, and **keeps the bucket** together with every object
in it. To really delete the archive, empty and delete the bucket by hand with the admin identity.
