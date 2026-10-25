#!/bin/sh
# Runs migrations first when RUN_MIGRATIONS=1 (the api container), then starts the command.
set -e

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    python manage.py migrate --noinput
fi

exec "$@"
