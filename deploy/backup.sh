#!/bin/sh
# Daily PostgreSQL backup (runs in the "backup" container).
# Writes ./backups/<db>_<UTC time>.sql.gz on the server and keeps
# BACKUP_KEEP_DAYS days. Copy them OFF the server too (see DEPLOY.md).
set -u
KEEP="${BACKUP_KEEP_DAYS:-14}"
echo "backup: daily pg_dump of '${PGDATABASE}' to /backups, keeping ${KEEP} days"
while true; do
  f="/backups/${PGDATABASE}_$(date -u +%Y%m%d_%H%M%S).sql.gz"
  if pg_dump --no-owner --no-privileges | gzip > "${f}.part"; then
    mv "${f}.part" "${f}"
    echo "backup: wrote ${f} ($(du -h "${f}" | cut -f1))"
  else
    rm -f "${f}.part"
    echo "backup: FAILED at $(date -u)" >&2
  fi
  find /backups -name "*.sql.gz" -mtime +"${KEEP}" -delete
  sleep 86400
done
