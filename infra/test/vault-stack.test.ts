import { test } from "node:test";
import * as assert from "node:assert/strict";
import * as cdk from "aws-cdk-lib";
import { Template, Match } from "aws-cdk-lib/assertions";
import { VaultStack, VaultSettings, PHONE_DENIED_ACTIONS } from "../lib/vault-stack";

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
    synthesizer: new cdk.CliCredentialsStackSynthesizer(),
  });
  return Template.fromStack(stack);
}

type Stmt = { Effect: string; Action: string | string[]; Sid?: string };
const actions = (s: Stmt) => (Array.isArray(s.Action) ? s.Action : [s.Action]);

function phoneStatements(t: Template): Stmt[] {
  const pols = Object.values(t.findResources("AWS::IAM::Policy"));
  assert.equal(pols.length, 1, "exactly one phone policy");
  return pols[0].Properties.PolicyDocument.Statement;
}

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
        Match.objectLike({ Id: "index-old-versions", Prefix: "index/", NoncurrentVersionExpiration: { NoncurrentDays: 90 } }),
        Match.objectLike({ Id: "abort-stale-multipart", AbortIncompleteMultipartUpload: { DaysAfterInitiation: 7 } }),
      ]),
    },
  });
});

test("phone user can append and restore but never delete or reconfigure", () => {
  const stmts = phoneStatements(synth());
  const allowed = stmts.filter((s) => s.Effect === "Allow").flatMap(actions);
  for (const a of ["s3:PutObject", "s3:GetObject", "s3:ListBucket", "s3:RestoreObject"]) {
    assert.ok(allowed.includes(a), `phone should be allowed ${a}`);
  }
  for (const a of allowed) {
    assert.ok(!a.includes("*"), `no wildcard actions (${a})`);
    assert.ok(!/Delete|PutBucket|PutLifecycle|Bypass|Retention|LegalHold|Acl/.test(a), `phone must not be allowed ${a}`);
  }
  const denied = stmts.filter((s) => s.Effect === "Deny").flatMap(actions);
  for (const a of ["s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutLifecycleConfiguration", "s3:BypassGovernanceRetention"]) {
    assert.ok(denied.includes(a), `phone policy should explicitly deny ${a}`);
  }
});

test("bucket policy denies the phone principal the same actions", () => {
  synth().hasResourceProperties("AWS::S3::BucketPolicy", {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({ Sid: "PhoneNeverDeletes", Effect: "Deny", Action: PHONE_DENIED_ACTIONS }),
      ]),
    },
  });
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
