#!/bin/sh
set -eu

WORK_DIR="${TELEGRAM_WORK_DIR:-/var/lib/telegram-bot-api}"
CLEAN_AGE_MIN="${TG_API_CLEAN_AGE_MIN:-30}"
CLEAN_INTERVAL_SEC="${TG_API_CLEAN_INTERVAL_SEC:-300}"

# Background cleanup loop for cached media downloads
(
  while true; do
    sleep "$CLEAN_INTERVAL_SEC"
    if [ -d "$WORK_DIR" ]; then
      find "$WORK_DIR" -type f \( \
        -path "*/videos/*" -o \
        -path "*/documents/*" -o \
        -path "*/photos/*" -o \
        -path "*/audio/*" -o \
        -path "*/voice/*" -o \
        -path "*/video_notes/*" -o \
        -path "*/animations/*" -o \
        -path "*/temp/*" \
      \) -mmin +"$CLEAN_AGE_MIN" -delete 2>/dev/null || true
    fi
  done
) &

# Hand off to the base image's original entrypoint (gramiojs installs it in PATH)
for candidate in \
  "$(command -v docker-entrypoint.sh 2>/dev/null || true)" \
  /usr/local/bin/docker-entrypoint.sh \
  /docker-entrypoint.sh \
  /app/docker-entrypoint.sh \
  /entrypoint.sh; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    exec "$candidate" "$@"
  fi
done

# Fallback if no wrapper script exists
exec telegram-bot-api \
  --api-id="${TELEGRAM_API_ID}" \
  --api-hash="${TELEGRAM_API_HASH}" \
  --dir="${WORK_DIR}" \
  --http-port="${TELEGRAM_HTTP_PORT:-8081}" \
  --local \
  "$@"
