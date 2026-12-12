import * as cdk from "aws-cdk-lib";
import { Construct } from "constructs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as iam from "aws-cdk-lib/aws-iam";
import * as budgets from "aws-cdk-lib/aws-budgets";

/**
 * Key prefixes inside the bucket.
 * - photos/ + catalog/: plain files (TIER2_ENCRYPT=0) — browsable, readable by anyone holding a key.
 * - data/ + index/: rclone-crypt ciphertext (TIER2_ENCRYPT=1, the default for new installs).
 * Archive prefixes go to Deep Archive; index prefixes stay STANDARD.
 */
export const DATA_PREFIX = "data/";
export const INDEX_PREFIX = "index/";
export const PHOTOS_PREFIX = "photos/";
export const CATALOG_PREFIX = "catalog/";
export const ARCHIVE_PREFIXES = [DATA_PREFIX, PHOTOS_PREFIX];
export const INDEX_PREFIXES = [INDEX_PREFIX, CATALOG_PREFIX];

export interface VaultSettings {
  /** Globally unique S3 bucket name. */
  bucketName: string;
  /** Email for the monthly cost alert. Omit to skip the budget. */
  alertEmail?: string;
  /** Monthly budget in USD that triggers the alert (forecast > 100% or actual > 80%). */
  monthlyBudgetUsd: number;
  /** Days an overwritten version under data/ is kept before S3 expires it. >= 180 (Deep Archive minimum). */
  dataNoncurrentDays: number;
  /** Days an overwritten version under index/ is kept. */
  indexNoncurrentDays: number;
  /** Object Lock (governance) default retention in days; 0 = off. Can only be turned on when the bucket is created. */
  objectLockDays: number;
  /**
   * Expire everything under the encrypted prefixes (data/, index/) — current and old versions.
   * Only for after a verified switch to plain mode. Deep Archive objects younger than 180 days are billed
   * for the remainder of their minimum. Default false.
   */
  retireEncrypted?: boolean;
}

export interface VaultStackProps extends cdk.StackProps {
  settings: VaultSettings;
}

/** Actions the phone must never have, denied explicitly so a later broad grant can't add them back. */
export const PHONE_DENIED_ACTIONS = [
  "s3:DeleteObject",
  "s3:DeleteObjectVersion",
  "s3:DeleteObjectTagging",
  "s3:DeleteObjectVersionTagging",
  "s3:DeleteBucket",
  "s3:DeleteBucketPolicy",
  "s3:PutBucketPolicy",
  "s3:PutBucketVersioning",
  "s3:PutLifecycleConfiguration",
  "s3:PutBucketObjectLockConfiguration",
  "s3:PutObjectRetention",
  "s3:PutObjectLegalHold",
  "s3:BypassGovernanceRetention",
  "s3:PutBucketAcl",
  "s3:PutObjectAcl",
  "s3:PutBucketPublicAccessBlock",
  "s3:PutEncryptionConfiguration",
];

/** The nightly backup identity additionally may not start (paid) restores. */
export const BACKUP_ALSO_DENIED = ["s3:RestoreObject"];
/** The restore identity additionally may not write anything. */
export const RESTORE_ALSO_DENIED = [
  "s3:PutObject",
  "s3:PutObjectTagging",
  "s3:PutObjectVersionTagging",
  "s3:AbortMultipartUpload",
  "s3:ReplicateObject",
];

/** Explicit deny on the user's own policy *and* in the bucket policy, so a later broad grant can't undo it. */
function denyBoth(stack: VaultStack, user: iam.User, sid: string, actions: string[], resources: string[]): void {
  user.addToPolicy(new iam.PolicyStatement({ sid: "Never", effect: iam.Effect.DENY, actions, resources }));
  stack.bucket.addToResourcePolicy(
    new iam.PolicyStatement({ sid: `${sid}Never`, effect: iam.Effect.DENY, principals: [user], actions, resources }),
  );
}

/**
 * Tier-2 archive: one private, versioned bucket and two IAM users.
 *
 * - `<bucket>-phone` (nightly backup) can upload and list. It can't restore, delete or change settings.
 * - `<bucket>-restore` can list, read and request restores. It can't upload, delete or change settings.
 *
 * Deleting, expiring history early or changing any bucket setting needs the admin identity that deploys this
 * stack, which never lives on the phone. Access keys are deliberately NOT created here: a key made by CloudFormation would sit in
 * the stack's outputs or state. Create it in the IAM console after deploying (see infra/README.md).
 */
export class VaultStack extends cdk.Stack {
  readonly bucket: s3.Bucket;
  readonly phoneUser: iam.User;
  readonly restoreUser: iam.User;

  constructor(scope: Construct, id: string, props: VaultStackProps) {
    super(scope, id, props);
    const s = props.settings;
    validateSettings(s);

    this.bucket = new s3.Bucket(this, "Archive", {
      bucketName: s.bucketName,
      versioned: true,
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      objectOwnership: s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
      // SSE-S3 is AWS's mandatory default (free, transparent). It protects the disks, not against key holders;
      // only rclone crypt (encrypted mode) does that.
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      minimumTLSVersion: 1.2,
      // Never let a `cdk destroy` take the archive with it.
      removalPolicy: cdk.RemovalPolicy.RETAIN,
      autoDeleteObjects: false,
      ...(s.objectLockDays > 0
        ? {
            objectLockEnabled: true,
            objectLockDefaultRetention: s3.ObjectLockRetention.governance(cdk.Duration.days(s.objectLockDays)),
          }
        : {}),
      lifecycleRules: lifecycleRules(s),
    });

    const objects = this.bucket.arnForObjects("*");
    const vaultObjects = [...ARCHIVE_PREFIXES, ...INDEX_PREFIXES].map((p) => this.bucket.arnForObjects(`${p}*`));

    // Backup identity (lives in the phone's tier-2 rclone config, used every night).
    // Upload only: no restores (they cost money), no version history, no deletes.
    this.phoneUser = new iam.User(this, "PhoneUser", { userName: `${s.bucketName}-phone` });
    this.phoneUser.addToPolicy(
      new iam.PolicyStatement({
        sid: "ListArchive",
        actions: ["s3:ListBucket", "s3:ListBucketMultipartUploads", "s3:GetBucketLocation"],
        resources: [this.bucket.bucketArn],
      }),
    );
    this.phoneUser.addToPolicy(
      new iam.PolicyStatement({
        sid: "Append",
        // GetObject is what authorises HEAD (rclone checks size/mtime); a GET on a Deep Archive object
        // fails without a restore, so this can't trigger retrieval charges.
        actions: ["s3:PutObject", "s3:GetObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
        resources: vaultObjects,
      }),
    );
    denyBoth(this, this.phoneUser, "Phone", [...PHONE_DENIED_ACTIONS, ...BACKUP_ALSO_DENIED], [this.bucket.bucketArn, objects]);

    // Restore identity: kept in a separate config, used only by an explicit restore.
    // Read and request restores only: no uploads, no deletes.
    this.restoreUser = new iam.User(this, "RestoreUser", { userName: `${s.bucketName}-restore` });
    this.restoreUser.addToPolicy(
      new iam.PolicyStatement({
        sid: "ListArchive",
        actions: ["s3:ListBucket", "s3:ListBucketVersions", "s3:GetBucketLocation"],
        resources: [this.bucket.bucketArn],
      }),
    );
    this.restoreUser.addToPolicy(
      new iam.PolicyStatement({
        sid: "ReadAndRestore",
        actions: ["s3:GetObject", "s3:GetObjectVersion", "s3:GetObjectAttributes", "s3:RestoreObject"],
        resources: vaultObjects,
      }),
    );
    denyBoth(this, this.restoreUser, "Restore", [...PHONE_DENIED_ACTIONS, ...RESTORE_ALSO_DENIED], [this.bucket.bucketArn, objects]);

    if (s.alertEmail) {
      const subscribers = [{ subscriptionType: "EMAIL", address: s.alertEmail }];
      new budgets.CfnBudget(this, "MonthlyBudget", {
        budget: {
          budgetName: `${s.bucketName}-monthly`,
          budgetType: "COST",
          timeUnit: "MONTHLY",
          budgetLimit: { amount: s.monthlyBudgetUsd, unit: "USD" },
        },
        notificationsWithSubscribers: [
          {
            notification: { notificationType: "ACTUAL", comparisonOperator: "GREATER_THAN", threshold: 80 },
            subscribers,
          },
          {
            notification: { notificationType: "FORECASTED", comparisonOperator: "GREATER_THAN", threshold: 100 },
            subscribers,
          },
        ],
      });
    }

    const region = cdk.Stack.of(this).region;
    new cdk.CfnOutput(this, "BucketName", { value: this.bucket.bucketName });
    new cdk.CfnOutput(this, "PhoneUserName", { value: this.phoneUser.userName });
    new cdk.CfnOutput(this, "RestoreUserName", { value: this.restoreUser.userName });
    new cdk.CfnOutput(this, "CreateAccessKey", {
      description: "Create the backup user's access key here (IAM console); the restore user's is the same page for <bucket>-restore",
      value: `https://console.aws.amazon.com/iam/home#/users/details/${this.phoneUser.userName}?section=security_credentials`,
    });
    new cdk.CfnOutput(this, "RcloneRemotes", {
      description: "Remote names and paths the phone's rclone.conf should use",
      value: `region=${region} no_check_bucket=true storage_class=STANDARD | plain: ${s.bucketName}/photos + ${s.bucketName}/catalog | encrypted: ${s.bucketName}/data + ${s.bucketName}/index`,
    });
  }
}

/** Lifecycle: archive prefixes -> Deep Archive on day 0; old versions expire; optional retirement of data/ + index/. */
export function lifecycleRules(s: VaultSettings): s3.LifecycleRule[] {
  const rules: s3.LifecycleRule[] = [];
  for (const prefix of ARCHIVE_PREFIXES) {
    const retire = s.retireEncrypted && prefix === DATA_PREFIX;
    rules.push({
      id: `${prefix.slice(0, -1)}-to-deep-archive`,
      prefix,
      // Uploads arrive as STANDARD (some org SCPs block writing DEEP_ARCHIVE directly); this moves them.
      transitions: retire ? undefined : [{ storageClass: s3.StorageClass.DEEP_ARCHIVE, transitionAfter: cdk.Duration.days(0) }],
      ...(retire
        ? { expiration: cdk.Duration.days(1), noncurrentVersionExpiration: cdk.Duration.days(1) }
        : { noncurrentVersionExpiration: cdk.Duration.days(s.dataNoncurrentDays) }),
    });
  }
  for (const prefix of INDEX_PREFIXES) {
    const retire = s.retireEncrypted && prefix === INDEX_PREFIX;
    rules.push({
      id: `${prefix.slice(0, -1)}-old-versions`,
      prefix,
      ...(retire
        ? { expiration: cdk.Duration.days(1), noncurrentVersionExpiration: cdk.Duration.days(1) }
        : { noncurrentVersionExpiration: cdk.Duration.days(s.indexNoncurrentDays) }),
    });
  }
  if (s.retireEncrypted) {
    // After expiry, versioning leaves delete markers; clean those up too.
    rules.push({ id: "retire-delete-markers", expiredObjectDeleteMarker: true });
  }
  rules.push({ id: "abort-stale-multipart", abortIncompleteMultipartUploadAfter: cdk.Duration.days(7) });
  return rules;
}

const BUCKET_RE = /^(?!xn--)(?!.*-s3alias$)(?!.*\.\.)[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$/;

export function validateSettings(s: VaultSettings): void {
  const errs: string[] = [];
  if (!BUCKET_RE.test(s.bucketName) || /^\d+\.\d+\.\d+\.\d+$/.test(s.bucketName)) {
    errs.push(`bucketName "${s.bucketName}" is not a valid S3 bucket name`);
  }
  if (s.bucketName.length > 56) errs.push("bucketName must be at most 56 characters (IAM user names add -restore)");
  if (!(s.dataNoncurrentDays >= 180)) errs.push("dataNoncurrentDays must be >= 180 (Deep Archive minimum storage)");
  if (!(s.indexNoncurrentDays >= 1)) errs.push("indexNoncurrentDays must be >= 1");
  if (!(s.objectLockDays >= 0)) errs.push("objectLockDays must be >= 0");
  if (!(s.monthlyBudgetUsd > 0)) errs.push("monthlyBudgetUsd must be > 0");
  if (s.alertEmail !== undefined && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(s.alertEmail)) {
    errs.push("alertEmail does not look like an email address");
  }
  if (errs.length) throw new Error(`pocket-vault infra settings:\n  - ${errs.join("\n  - ")}`);
}
