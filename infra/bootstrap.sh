#!/usr/bin/env bash
# One-time creation of the Terraform remote-state backend (S3 bucket only).
# State locking uses S3-native lockfiles (use_lockfile in the backend block),
# so no DynamoDB table is required.
# This bucket is NOT managed by the main Terraform config (it holds its state).
# Usage: AWS_REGION=ap-south-1 STATE_BUCKET=my-tf-state-bucket ./infra/bootstrap.sh
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${STATE_BUCKET:?set STATE_BUCKET (must be globally unique)}"

echo "Creating state bucket: ${STATE_BUCKET} in ${AWS_REGION}"
if [ "${AWS_REGION}" = "us-east-1" ]; then
  aws s3api create-bucket --bucket "${STATE_BUCKET}" --region "${AWS_REGION}"
else
  aws s3api create-bucket --bucket "${STATE_BUCKET}" --region "${AWS_REGION}" \
    --create-bucket-configuration "LocationConstraint=${AWS_REGION}"
fi

aws s3api put-bucket-versioning --bucket "${STATE_BUCKET}" \
  --versioning-configuration Status=Enabled

aws s3api put-public-access-block --bucket "${STATE_BUCKET}" \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

echo "OK: backend ready. Bucket=${STATE_BUCKET}"
echo "Put the bucket name and region into infra/versions.tf backend block,"
echo "then run 'terraform init'."
