#!/usr/bin/env bash
# Blocks direct access to .env files across Read, Edit, Write, Grep, and Bash tools.
# Output: {"continue": false, "stopReason": "..."} to block, or nothing to allow.

set -euo pipefail

input="$(cat)"
tool="$(printf '%s' "$input" | jq -r '.tool_name // empty')"

deny() {
  printf '{"continue":false,"stopReason":"❌ BLOCKED: %s"}\n' "$1"
  exit 0
}

case "$tool" in
  Read|Edit|Write)
    fp="$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty')"
    [[ "${fp##*/}" == ".env" || "$fp" =~ \.env\. ]] && \
      deny "Reading/writing .env files is not allowed. Use core/config.py (Pydantic BaseSettings) instead."
    ;;

  Grep)
    path="$(printf '%s' "$input" | jq -r '.tool_input.path // empty')"
    [[ "${path##*/}" == ".env" ]] && \
      deny "Grepping .env files is not allowed. Use core/config.py (Pydantic BaseSettings) instead."
    ;;

  Bash)
    cmd="$(printf '%s' "$input" | jq -r '.tool_input.command // empty')"
    printf '%s' "$cmd" | grep -qE '(^|[[:space:]])(cat|head|tail|less|more|grep|awk|sed)[[:space:]]+.*\.env([[:space:]]|$)' && \
      deny "Reading .env via shell commands is not allowed. Use core/config.py (Pydantic BaseSettings) instead."
    ;;
esac

exit 0
