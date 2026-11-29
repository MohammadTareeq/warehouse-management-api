#!/usr/bin/env bash
set -euo pipefail

: "${PORT:?Set PORT before starting the service.}"
export WAREHOUSE_PRODUCTION=1
unset WAREHOUSE_MIGRATION_CONNECTION

python manage.py check --deploy
WAREHOUSE_MIGRATION_CONNECTION=1 python manage.py migrate --noinput

# Use the options below in place of Render's default preload and access log flags.
unset GUNICORN_CMD_ARGS
exec gunicorn warehouse_api.wsgi:application \
    --bind "0.0.0.0:${PORT}" --workers 1 --threads 4 --timeout 60
