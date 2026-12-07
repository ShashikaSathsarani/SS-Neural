#!/bin/sh
# Daily PostgreSQL backup (runs in the "backup" container).
# Writes ./backups/<db>_<UTC time>.sql.gz and keeps BACKUP_KEEP_DAYS days.
# A dump only counts if pg_dump succeeded AND finished; otherwise it retries.
set -u
KEEP="${BACKUP_KEEP_DAYS:-14}"
TRIES=5
echo "backup: daily pg_dump of '${PGDATABASE}' to /backups, keeping ${KEEP} days"

backup_once() {
  f="/backups/${PGDATABASE}_$(date -u +%Y%m%d_%H%M%S).sql.gz"
  tmp="/backups/.dump.sql"
  # 1) Dump to a plain file first: no pipe, so a pg_dump failure can't be hidden.
  if ! pg_dump --no-owner --no-privileges -f "$tmp"; then
    rm -f "$tmp"
    return 1
  fi
  # 2) pg_dump writes this line only when the dump finished completely.
  if ! tail -n 20 "$tmp" | grep -q "PostgreSQL database dump complete"; then
    echo "backup: dump looks incomplete, discarding it" >&2
    rm -f "$tmp"
    return 1
  fi
  # 3) Compress, then rename, so a half-written .gz never looks like a backup.
  gzip -c "$tmp" > "${f}.part" && mv "${f}.part" "$f"
  rm -f "$tmp"
  echo "backup: wrote ${f} ($(du -h "$f" | cut -f1))"
}

while true; do
  i=1
  until backup_once; do
    if [ "$i" -ge "$TRIES" ]; then
      echo "backup: FAILED after ${TRIES} attempts at $(date -u)" >&2
      break
    fi
    echo "backup: attempt ${i} failed, retrying in 60 s" >&2
    i=$((i + 1))
    sleep 60
  done
  find /backups -name "*.sql.gz" -mtime +"${KEEP}" -delete
  sleep 86400
done