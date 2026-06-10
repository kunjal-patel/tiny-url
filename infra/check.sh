#!/usr/bin/env bash
# Offline validation of the Terraform config — NO AWS calls, no cost.
# Runs: fmt -check, init (backend disabled), and validate.
# Use this before any apply, and in CI, to catch syntax/reference errors early.
#
# Usage:
#   ./infra/check.sh
#
# For a real backend init + plan (needs AWS credentials), see docs/INFRASTRUCTURE.md.
set -euo pipefail

# Run from the directory this script lives in, so it works from anywhere.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

echo "==> terraform fmt -check (formatting)"
terraform fmt -check -recursive

echo "==> terraform init -backend=false (download providers, no remote state)"
terraform init -backend=false -input=false >/dev/null

echo "==> terraform validate (schema + references)"
terraform validate

echo "OK: offline checks passed (fmt, init -backend=false, validate)."
