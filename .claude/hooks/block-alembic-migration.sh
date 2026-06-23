#!/usr/bin/env bash
# Blocks Alembic and other DB migration commands from being run via Claude Code.
# Covers: upgrade, downgrade, stamp, revision, merge, and destructive ops.
# Output: {"continue": false, "stopReason": "..."} to block, or nothing to allow.

set -euo pipefail

input="$(cat)"
tool="$(printf '%s' "$input" | jq -r '.tool_name // empty')"

deny() {
  printf '{"continue":false,"stopReason":"❌ BLOCKED: %s"}\n' "$1"
  exit 0
}

[[ "$tool" != "Bash" ]] && exit 0

cmd="$(printf '%s' "$input" | jq -r '.tool_input.command // empty')"

# Alembic
printf '%s' "$cmd" | grep -qiE '(^|[[:space:]])alembic[[:space:]]+(upgrade|downgrade|stamp|heads?|current|history|branches|merge|revision|check)' && \
  deny "Alembic migration commands are not allowed via Claude Code. Run migrations manually: alembic upgrade head"

# Prisma
printf '%s' "$cmd" | grep -qiE 'prisma[[:space:]]+migrate' && \
  deny "Prisma migration commands are not allowed via Claude Code."

# Django
printf '%s' "$cmd" | grep -qiE 'manage\.py[[:space:]]+migrate' && \
  deny "Django migrate commands are not allowed via Claude Code."

# Generic db:migrate / db:rollback (Rails, Knex, Sequelize, etc.)
printf '%s' "$cmd" | grep -qiE '\b(db:migrate|db:rollback|db:undo)\b' && \
  deny "Database migration commands are not allowed via Claude Code."

exit 0
