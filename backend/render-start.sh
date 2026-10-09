#!/bin/sh
# Single-container start for the Render free demo (see docs/DEPLOY-RENDER.md).
# Render's free plan has no background workers or shell, so this runs migrations, an optional
# first-owner bootstrap, a small Celery worker + beat, and the web server in one container.
set -e
python manage.py migrate --noinput

if [ -n "$ORION_BOOTSTRAP_OWNER_EMAIL" ] && [ -n "$ORION_OWNER_PASSWORD" ]; then
  python manage.py create_restaurant \
    --org "${ORION_BOOTSTRAP_ORG:-My Restaurant}" \
    --location "${ORION_BOOTSTRAP_LOCATION:-Main}" \
    --owner-email "$ORION_BOOTSTRAP_OWNER_EMAIL" \
    --owner-name "${ORION_BOOTSTRAP_OWNER_NAME:-Owner}" \
    --timezone "${ORION_DEFAULT_TIMEZONE:-America/New_York}" \
    --currency "${ORION_DEFAULT_CURRENCY:-USD}" \
    || echo "create_restaurant skipped (already set up or invalid input)"
fi

# Set ORION_RESET_OWNER_PASSWORD=true (with ORION_OWNER_PASSWORD) if nobody can sign in; turn it
# off again afterwards so a restart never resets the password.
if [ "$ORION_RESET_OWNER_PASSWORD" = "true" ] && [ -n "$ORION_BOOTSTRAP_OWNER_EMAIL" ]; then
  python manage.py reset_owner_password --email "$ORION_BOOTSTRAP_OWNER_EMAIL" \
    || echo "reset_owner_password skipped (see the error above)"
fi

celery -A config worker -l info --concurrency 1 &
celery -A config beat -l info -s /tmp/celerybeat-schedule &

exec gunicorn config.asgi:application -k uvicorn_worker.UvicornWorker \
  -b "0.0.0.0:${PORT:-10000}" -w 1
