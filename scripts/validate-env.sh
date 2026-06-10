#!/usr/bin/env bash
# Validates that the required runtime config keys (the .env contract) are
# present and non-default. Reads them from the current environment.
# Usage:
#   scripts/validate-env.sh                 # validate current environment
#   set -a && . ./.env && set +a && scripts/validate-env.sh   # validate a .env file
set -euo pipefail

REQUIRED_KEYS=(DATABASE_URL REDIS_URL BASE_URL JWT_SECRET)
INSECURE_JWT_DEFAULT="dev-secret-change-me"

missing=()
for key in "${REQUIRED_KEYS[@]}"; do
  if [ -z "${!key:-}" ]; then
    missing+=("$key")
  fi
done

if [ "${#missing[@]}" -gt 0 ]; then
  echo "ERROR: missing required config keys: ${missing[*]}" >&2
  exit 1
fi

if [ "${JWT_SECRET}" = "${INSECURE_JWT_DEFAULT}" ]; then
  echo "ERROR: JWT_SECRET is the insecure dev default; set a real secret" >&2
  exit 1
fi

echo "OK: all required config keys present and JWT_SECRET is non-default"
