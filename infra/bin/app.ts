#!/usr/bin/env node
import * as fs from "node:fs";
import * as path from "node:path";
import * as cdk from "aws-cdk-lib";
import { VaultStack, VaultSettings } from "../lib/vault-stack";

const app = new cdk.App();

// Personal values (bucket name, alert email) come from -c flags or the gitignored cdk.local.json,
// never from a committed file.
const localFile = path.join(__dirname, "..", "cdk.local.json");
const local: Record<string, unknown> = fs.existsSync(localFile) ? JSON.parse(fs.readFileSync(localFile, "utf8")) : {};
const get = (k: string): unknown => app.node.tryGetContext(k) ?? local[k];
const num = (k: string): number => Number(get(k));

const bucketName = get("bucketName");
if (typeof bucketName !== "string" || !bucketName) {
  throw new Error('Set the bucket name: cdk deploy -c bucketName=YOUR-BUCKET, or put {"bucketName": "..."} in cdk.local.json');
}

const settings: VaultSettings = {
  bucketName,
  alertEmail: (get("alertEmail") as string | undefined) || undefined,
  monthlyBudgetUsd: num("monthlyBudgetUsd"),
  dataNoncurrentDays: num("dataNoncurrentDays"),
  indexNoncurrentDays: num("indexNoncurrentDays"),
  objectLockDays: num("objectLockDays"),
};

new VaultStack(app, "PocketVault", {
  settings,
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: String(get("region")) },
  description: "pocket-vault tier-2 archive: S3 Deep Archive bucket + append-only phone user",
  // No `cdk bootstrap` needed: deploys with your own CLI credentials, and the template is small enough
  // to send inline, so no CDKToolkit stack, staging bucket or roles are created in the account.
  synthesizer: new cdk.CliCredentialsStackSynthesizer(),
  tags: { project: "pocket-vault" },
});
