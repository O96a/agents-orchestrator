#!/usr/bin/env bash
# scripts/backup.sh — Automated pg_dump with gzip, 7-day retention.
# Phase 12, Task 12.5
#
# Usage:
#   ./scripts/backup.sh [backup_dir]
#
# Environment variables (override defaults):
#   BACKUP_DIR      — destination directory   (default: /var/backups/agents-orchestrator)
#   BACKUP_RETAIN   — days of backups to keep (default: 7)
#   PGUSER          — PostgreSQL user          (default: agents)
#   PGPASSWORD      — PostgreSQL password      (required in production)
#   PGHOST          — PostgreSQL host          (default: postgres)
#   PGPORT          — PostgreSQL port          (default: 5432)
#   PGDATABASE      — database name            (default: agents_orchestrator)
#
# To run daily via cron (add with `crontab -e`):
#   0 2 * * * /path/to/agents-orchestrator/scripts/backup.sh >> /var/log/agents-orchestrator/backup.log 2>&1

set -euo pipefail

# ── Configuration ─────────────────────────────────────────────────────────────
BACKUP_DIR="${1:-${BACKUP_DIR:-/var/backups/agents-orchestrator}}"
BACKUP_RETAIN="${BACKUP_RETAIN:-7}"
PGUSER="${PGUSER:-agents}"
PGPASSWORD="${PGPASSWORD:-agentic}"
PGHOST="${PGHOST:-postgres}"
PGPORT="${PGPORT:-5432}"
PGDATABASE="${PGDATABASE:-agents_orchestrator}"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_FILE="${BACKUP_DIR}/backup_${TIMESTAMP}.sql.gz"
LOG_PREFIX="[backup ${TIMESTAMP}]"

# ── Ensure backup directory exists ────────────────────────────────────────────
mkdir -p "${BACKUP_DIR}"
echo "${LOG_PREFIX} Backup directory: ${BACKUP_DIR}"

# ── Run pg_dump ───────────────────────────────────────────────────────────────
echo "${LOG_PREFIX} Starting pg_dump → ${BACKUP_FILE}"

export PGPASSWORD
pg_dump \
    --host="${PGHOST}" \
    --port="${PGPORT}" \
    --username="${PGUSER}" \
    --dbname="${PGDATABASE}" \
    --format=plain \
    --no-password \
    --verbose \
    2>&1 | gzip -9 > "${BACKUP_FILE}"

BACKUP_SIZE="$(du -sh "${BACKUP_FILE}" | cut -f1)"
echo "${LOG_PREFIX} Backup complete: ${BACKUP_FILE} (${BACKUP_SIZE})"

# ── Retention: remove backups older than BACKUP_RETAIN days ──────────────────
echo "${LOG_PREFIX} Removing backups older than ${BACKUP_RETAIN} days..."
DELETED=0
while IFS= read -r -d '' old_file; do
    rm -f "${old_file}"
    echo "${LOG_PREFIX}   Deleted: ${old_file}"
    DELETED=$((DELETED + 1))
done < <(find "${BACKUP_DIR}" -name "backup_*.sql.gz" -mtime +"${BACKUP_RETAIN}" -print0)

echo "${LOG_PREFIX} Retention cleanup: removed ${DELETED} old backup(s)"

# ── List current backups ──────────────────────────────────────────────────────
echo "${LOG_PREFIX} Current backups in ${BACKUP_DIR}:"
ls -lh "${BACKUP_DIR}"/backup_*.sql.gz 2>/dev/null || echo "  (none)"

echo "${LOG_PREFIX} Done."
