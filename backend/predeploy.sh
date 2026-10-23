#!/bin/sh
# Runs once per deploy before the new version takes traffic (DigitalOcean App Platform
# PRE_DEPLOY job, see .do/app.yaml and docs/DEPLOY-DIGITALOCEAN.md).
set -e
python manage.py migrate --noinput

# First owner: created once; later deploys skip it (the email already exists).
if [ -n "$ORION_BOOTSTRAP_OWNER_EMAIL" ] && [ -n "$ORION_OWNER_PASSWORD" ]; then
  python manage.py create_restaurant \
    --org "${ORION_BOOTSTRAP_ORG:-My Restaurant}" \
    --location "${ORION_BOOTSTRAP_LOCATION:-Main}" \
    --owner-email "$ORION_BOOTSTRAP_OWNER_EMAIL" \
    --owner-name "${ORION_BOOTSTRAP_OWNER_NAME:-Owner}" \
    --timezone "${ORION_DEFAULT_TIMEZONE:-America/New_York}" \
    --currency "${ORION_DEFAULT_CURRENCY:-USD}" \
    || echo "create_restaurant skipped (already set up or invalid input, see the line above)"
fi

# Set ORION_RESET_OWNER_PASSWORD=true (with ORION_OWNER_PASSWORD) if nobody can sign in, then set it
# back to false so a later deploy never resets the password.
if [ "$ORION_RESET_OWNER_PASSWORD" = "true" ] && [ -n "$ORION_BOOTSTRAP_OWNER_EMAIL" ]; then
  python manage.py reset_owner_password --email "$ORION_BOOTSTRAP_OWNER_EMAIL" \
    || echo "reset_owner_password skipped (see the line above)"
fi
