#!/usr/bin/env bash
# One-time creation of the Terraform remote-state backend (S3 + DynamoDB).
# These resources are NOT managed by the main Terraform config (they hold its state).
# Usage: AWS_REGION=ap-south-1 STATE_BUCKET=my-tf-state-bucket ./infra/bootstrap.sh
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${STATE_BUCKET:?set STATE_BUCKET (must be globally unique)}"
LOCK_TABLE="${LOCK_TABLE:-url-shortener-tf-locks}"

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

echo "Creating lock table: ${LOCK_TABLE}"
aws dynamodb create-table \
  --table-name "${LOCK_TABLE}" \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region "${AWS_REGION}" >/dev/null

echo "OK: backend ready. Bucket=${STATE_BUCKET} Table=${LOCK_TABLE}"
echo "Put these into infra/versions.tf backend block and re-run 'terraform init'."
