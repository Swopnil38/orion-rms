#!/usr/bin/env bash
# Nightly database dump + media archive, keeping the last 14 days.
# Cron example (as the deploy user):  15 3 * * * /opt/orion/deploy/backup.sh >> /var/log/orion-backup.log 2>&1
# Copy BACKUP_DIR off the server too (object storage or another machine): a backup on the same disk is not a backup.
set -euo pipefail
cd "$(dirname "$0")/.."
BACKUP_DIR="${BACKUP_DIR:-$HOME/orion-backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
COMPOSE="docker compose -f docker-compose.prod.yml --env-file .env.prod"
mkdir -p "$BACKUP_DIR"
$COMPOSE exec -T postgres pg_dump -U orion -Fc orion > "$BACKUP_DIR/db-$STAMP.dump"
$COMPOSE exec -T backend tar -C /app -cz media > "$BACKUP_DIR/media-$STAMP.tar.gz"
find "$BACKUP_DIR" -type f -mtime +14 -delete
echo "backup $STAMP ok"
