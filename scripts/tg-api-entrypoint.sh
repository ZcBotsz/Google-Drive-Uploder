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

# Hand off to the base image's original entrypoint
if [ -x /docker-entrypoint.sh ]; then
  exec /docker-entrypoint.sh "$@"
elif [ -x /entrypoint.sh ]; then
  exec /entrypoint.sh "$@"
else
  exec telegram-bot-api "$@"
fi
