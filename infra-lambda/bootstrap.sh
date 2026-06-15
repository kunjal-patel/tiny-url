#!/usr/bin/env bash
# One-time, idempotent creation of the Terraform remote-state backend (S3 + DynamoDB).
# Safe to re-run and safe if the ECS plan already created these (it reuses them).
# Usage: AWS_REGION=ap-south-1 STATE_BUCKET=my-tf-state-bucket ./infra-lambda/bootstrap.sh
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${STATE_BUCKET:?set STATE_BUCKET (must be globally unique)}"
LOCK_TABLE="${LOCK_TABLE:-url-shortener-tf-locks}"

if aws s3api head-bucket --bucket "${STATE_BUCKET}" 2>/dev/null; then
  echo "State bucket ${STATE_BUCKET} already exists; reusing."
else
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
fi

if aws dynamodb describe-table --table-name "${LOCK_TABLE}" --region "${AWS_REGION}" >/dev/null 2>&1; then
  echo "Lock table ${LOCK_TABLE} already exists; reusing."
else
  echo "Creating lock table: ${LOCK_TABLE}"
  aws dynamodb create-table \
    --table-name "${LOCK_TABLE}" \
    --attribute-definitions AttributeName=LockID,AttributeType=S \
    --key-schema AttributeName=LockID,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --region "${AWS_REGION}" >/dev/null
fi

echo "OK: backend ready. Bucket=${STATE_BUCKET} Table=${LOCK_TABLE}"
echo "Put the bucket/region into infra-lambda/versions.tf backend block, then 'terraform init'."
