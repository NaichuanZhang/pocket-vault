import { test } from "node:test";
import * as assert from "node:assert/strict";
import * as cdk from "aws-cdk-lib";
import { Template, Match } from "aws-cdk-lib/assertions";
import { VaultStack, VaultSettings, PHONE_DENIED_ACTIONS } from "../lib/vault-stack";

const NEVER = /Delete|PutBucket|PutLifecycle|Bypass|Retention|LegalHold|Acl|PutEncryption/;

const base: VaultSettings = {
  bucketName: "example-pocket-vault",
  monthlyBudgetUsd: 2,
  dataNoncurrentDays: 365,
  indexNoncurrentDays: 90,
  objectLockDays: 0,
};

function synth(over: Partial<VaultSettings> = {}): Template {
  const app = new cdk.App();
  const stack = new VaultStack(app, "T", {
    settings: { ...base, ...over },
    env: { account: "111111111111", region: "us-west-2" },
    synthesizer: new cdk.LegacyStackSynthesizer(),
  });
  return Template.fromStack(stack);
}

type Stmt = { Effect: string; Action: string | string[]; Sid?: string };
const actions = (s: Stmt) => (Array.isArray(s.Action) ? s.Action : [s.Action]);

function userStatements(t: Template, userName: string): Stmt[] {
  const users = t.findResources("AWS::IAM::User", { Properties: { UserName: userName } });
  const ids = Object.keys(users);
  assert.equal(ids.length, 1, `user ${userName} exists`);
  const pols = Object.values(t.findResources("AWS::IAM::Policy")).filter((p) =>
    JSON.stringify(p.Properties.Users) === JSON.stringify([{ Ref: ids[0] }]),
  );
  assert.equal(pols.length, 1, `exactly one policy for ${userName}`);
  return pols[0].Properties.PolicyDocument.Statement;
}
const allowedOf = (st: Stmt[]) => st.filter((s) => s.Effect === "Allow").flatMap(actions);
const deniedOf = (st: Stmt[]) => st.filter((s) => s.Effect === "Deny").flatMap(actions);

test("bucket is private, versioned, TLS-only and retained", () => {
  const t = synth();
  t.hasResource("AWS::S3::Bucket", {
    DeletionPolicy: "Retain",
    UpdateReplacePolicy: "Retain",
    Properties: Match.objectLike({
      BucketName: "example-pocket-vault",
      VersioningConfiguration: { Status: "Enabled" },
      PublicAccessBlockConfiguration: {
        BlockPublicAcls: true,
        BlockPublicPolicy: true,
        IgnorePublicAcls: true,
        RestrictPublicBuckets: true,
      },
      OwnershipControls: { Rules: [{ ObjectOwnership: "BucketOwnerEnforced" }] },
    }),
  });
  t.hasResourceProperties("AWS::S3::BucketPolicy", {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({ Effect: "Deny", Condition: { Bool: { "aws:SecureTransport": "false" } } }),
      ]),
    },
  });
  // no auto-delete custom resource (would empty the bucket on destroy)
  assert.equal(Object.keys(t.findResources("Custom::S3AutoDeleteObjects")).length, 0);
  assert.equal(Object.keys(t.findResources("AWS::Lambda::Function")).length, 0);
});

test("lifecycle: data -> Deep Archive, old versions expire, stale multipart aborted", () => {
  const t = synth();
  t.hasResourceProperties("AWS::S3::Bucket", {
    LifecycleConfiguration: {
      Rules: Match.arrayWith([
        Match.objectLike({
          Id: "data-to-deep-archive",
          Prefix: "data/",
          Transitions: [{ StorageClass: "DEEP_ARCHIVE", TransitionInDays: 0 }],
          NoncurrentVersionExpiration: { NoncurrentDays: 365 },
        }),
        Match.objectLike({
          Id: "photos-to-deep-archive",
          Prefix: "photos/",
          Transitions: [{ StorageClass: "DEEP_ARCHIVE", TransitionInDays: 0 }],
          NoncurrentVersionExpiration: { NoncurrentDays: 365 },
        }),
        Match.objectLike({ Id: "index-old-versions", Prefix: "index/", NoncurrentVersionExpiration: { NoncurrentDays: 90 } }),
        Match.objectLike({ Id: "catalog-old-versions", Prefix: "catalog/", NoncurrentVersionExpiration: { NoncurrentDays: 90 } }),
        Match.objectLike({ Id: "abort-stale-multipart", AbortIncompleteMultipartUpload: { DaysAfterInitiation: 7 } }),
      ]),
    },
  });
});

test("current objects never expire unless retireEncrypted is set", () => {
  const rules = (t: Template) =>
    Object.values(t.findResources("AWS::S3::Bucket"))[0].Properties.LifecycleConfiguration.Rules as Array<Record<string, unknown>>;
  for (const r of rules(synth())) assert.equal(r.ExpirationInDays, undefined, `rule ${r.Id} must not expire objects`);
  const retired = rules(synth({ retireEncrypted: true }));
  const expiring = retired.filter((r) => r.ExpirationInDays !== undefined).map((r) => r.Prefix).sort();
  assert.deepEqual(expiring, ["data/", "index/"], "only the encrypted prefixes are retired");
  const photos = retired.find((r) => r.Prefix === "photos/")!;
  assert.ok(photos.Transitions, "plain archive keeps its Deep Archive transition");
  assert.ok(retired.some((r) => r.ExpiredObjectDeleteMarker === true), "delete markers cleaned up");
});

test("both users can reach the plain and the encrypted prefixes", () => {
  const json = JSON.stringify(synth().toJSON());
  for (const p of ["data/*", "index/*", "photos/*", "catalog/*"]) assert.ok(json.includes(`/${p}`), `${p} granted`);
});

test("backup user can upload but never restore, delete or reconfigure", () => {
  const st = userStatements(synth(), "example-pocket-vault-phone");
  const allowed = allowedOf(st);
  for (const a of ["s3:PutObject", "s3:GetObject", "s3:ListBucket", "s3:AbortMultipartUpload"]) {
    assert.ok(allowed.includes(a), `backup should be allowed ${a}`);
  }
  for (const a of allowed) {
    assert.ok(!a.includes("*"), `no wildcard actions (${a})`);
    assert.ok(!NEVER.test(a), `backup must not be allowed ${a}`);
    assert.ok(!/Restore|Version/.test(a), `backup must not be allowed ${a}`);
  }
  const denied = deniedOf(st);
  for (const a of ["s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutLifecycleConfiguration", "s3:RestoreObject"]) {
    assert.ok(denied.includes(a), `backup policy should explicitly deny ${a}`);
  }
});

test("restore user can read and restore but never write, delete or reconfigure", () => {
  const st = userStatements(synth(), "example-pocket-vault-restore");
  const allowed = allowedOf(st);
  for (const a of ["s3:RestoreObject", "s3:GetObject", "s3:GetObjectVersion", "s3:ListBucket"]) {
    assert.ok(allowed.includes(a), `restore should be allowed ${a}`);
  }
  for (const a of allowed) {
    assert.ok(!a.includes("*"), `no wildcard actions (${a})`);
    assert.ok(!NEVER.test(a) && !/^s3:Put|Abort|Replicate/.test(a), `restore must not be allowed ${a}`);
  }
  const denied = deniedOf(st);
  for (const a of ["s3:PutObject", "s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutLifecycleConfiguration"]) {
    assert.ok(denied.includes(a), `restore policy should explicitly deny ${a}`);
  }
});

test("bucket policy repeats each user's deny", () => {
  const t = synth();
  const stmts: (Stmt & { Principal?: unknown })[] = Object.values(t.findResources("AWS::S3::BucketPolicy"))[0].Properties
    .PolicyDocument.Statement;
  for (const sid of ["PhoneNever", "RestoreNever"]) {
    const st = stmts.find((s) => s.Sid === sid);
    assert.ok(st && st.Effect === "Deny", `${sid} present`);
    for (const a of PHONE_DENIED_ACTIONS) assert.ok(actions(st!).includes(a), `${sid} denies ${a}`);
  }
  assert.ok(actions(stmts.find((s) => s.Sid === "PhoneNever")!).includes("s3:RestoreObject"));
  assert.ok(actions(stmts.find((s) => s.Sid === "RestoreNever")!).includes("s3:PutObject"));
});

test("no access keys or secrets are created by the stack", () => {
  const t = synth();
  assert.equal(Object.keys(t.findResources("AWS::IAM::AccessKey")).length, 0);
  assert.equal(Object.keys(t.findResources("AWS::SecretsManager::Secret")).length, 0);
});

test("budget only when an alert email is given", () => {
  assert.equal(Object.keys(synth().findResources("AWS::Budgets::Budget")).length, 0);
  synth({ alertEmail: "owner@example.com", monthlyBudgetUsd: 3 }).hasResourceProperties("AWS::Budgets::Budget", {
    Budget: Match.objectLike({ BudgetLimit: { Amount: 3, Unit: "USD" }, TimeUnit: "MONTHLY" }),
  });
});

test("object lock is opt-in, governance mode", () => {
  const off = synth();
  off.hasResourceProperties("AWS::S3::Bucket", { ObjectLockEnabled: Match.absent() });
  synth({ objectLockDays: 365 }).hasResourceProperties("AWS::S3::Bucket", {
    ObjectLockEnabled: true,
    ObjectLockConfiguration: { ObjectLockEnabled: "Enabled", Rule: { DefaultRetention: { Mode: "GOVERNANCE", Days: 365 } } },
  });
});

test("no bootstrap artefacts are required", () => {
  const t = synth();
  assert.equal(t.toJSON().Parameters?.BootstrapVersion, undefined);
  assert.equal(t.toJSON().Rules?.CheckBootstrapVersion, undefined);
});

test("bad settings are refused", () => {
  assert.throws(() => synth({ bucketName: "Bad_Name" }), /not a valid S3 bucket name/);
  assert.throws(() => synth({ bucketName: "1.2.3.4" }), /not a valid S3 bucket name/);
  assert.throws(() => synth({ dataNoncurrentDays: 30 }), />= 180/);
  assert.throws(() => synth({ alertEmail: "nope" }), /email/);
});
