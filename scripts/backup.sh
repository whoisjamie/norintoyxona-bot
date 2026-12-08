#!/bin/bash
#
# Nightly Postgres backup for the self-hosted database.
#
# Self-hosting means nobody else is taking backups. Run this from cron on the
# VPS:
#
#   0 3 * * * cd /opt/norintoyxona-bot && ./scripts/backup.sh >> /var/log/ntx-backup.log 2>&1
#
# Restore with:
#
#   gunzip -c backups/ntx-2026-08-11.sql.gz | docker compose exec -T db psql -U "$DB_USER" -d "$DB_NAME"
#
set -euo pipefail

cd "$(dirname "$0")/.."

BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"

# Read credentials from .env without sourcing it — .env may contain values with
# spaces or characters that would break under `source`.
get_env() { grep -E "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'"; }

# Environment wins over .env, so a restore or a one-off can override.
DB_USER="${DB_USER:-$(get_env DB_USER)}"; DB_USER="${DB_USER:-postgres}"
DB_NAME="${DB_NAME:-$(get_env DB_NAME)}"; DB_NAME="${DB_NAME:-norintoyxona}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y-%m-%d_%H%M)"
TARGET="$BACKUP_DIR/ntx-$STAMP.sql.gz"

echo "[$(date +%Y-%m-%dT%H:%M:%S)] backing up $DB_NAME as $DB_USER -> $TARGET"

# Write to a temp file first so an interrupted dump never leaves a corrupt
# archive that looks like a valid backup.
TMP="$TARGET.partial"
if docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" --clean --if-exists | gzip > "$TMP"; then
    mv "$TMP" "$TARGET"
else
    rm -f "$TMP"
    echo "[$(date +%Y-%m-%dT%H:%M:%S)] BACKUP FAILED" >&2
    exit 1
fi

# A dump of an empty database is still a few hundred bytes, so anything tiny
# means something went wrong even though pg_dump exited 0.
SIZE=$(wc -c < "$TARGET" | tr -d ' ')
if [ "$SIZE" -lt 1000 ]; then
    echo "[$(date +%Y-%m-%dT%H:%M:%S)] BACKUP SUSPICIOUSLY SMALL (${SIZE}B) — check the database" >&2
    exit 1
fi

echo "[$(date +%Y-%m-%dT%H:%M:%S)] wrote $TARGET (${SIZE}B)"

find "$BACKUP_DIR" -name 'ntx-*.sql.gz' -mtime "+$KEEP_DAYS" -delete
echo "[$(date +%Y-%m-%dT%H:%M:%S)] pruned backups older than $KEEP_DAYS days"
