#!/usr/bin/env bash
# One-command install of ORION on a fresh Ubuntu 22.04/24.04 server (Oracle Always Free Arm VM,
# Hetzner, DigitalOcean, ...). Run from the cloned repo:
#     git clone https://github.com/Swopnil38/orion-rms.git /opt/orion && cd /opt/orion
#     sudo bash deploy/bootstrap.sh
# Asks a few questions, installs Docker, writes .env.prod with generated secrets, starts the stack
# and creates your owner account. Safe to re-run: an existing .env.prod is kept as it is.
# See docs/DEPLOYMENT.md. Not yet run on a real server; send fixes back as a PR.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then echo "Run with sudo: sudo bash deploy/bootstrap.sh" >&2; exit 1; fi
cd "$(dirname "$0")/.."
COMPOSE="docker compose -f docker-compose.prod.yml --env-file .env.prod"

ask() { # ask VAR "Question" "default"
  local reply
  read -r -p "$2${3:+ [$3]}: " reply
  printf -v "$1" '%s' "${reply:-${3:-}}"
}

echo "== 1/5 Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
docker compose version >/dev/null

echo "== 2/5 Firewall (ports 80 and 443)"
# Oracle's Ubuntu images ship iptables rules that drop everything except SSH. Also open
# 80 and 443 in the cloud console (VCN security list), which this script cannot do.
if command -v iptables >/dev/null 2>&1; then
  for port in 80 443; do
    iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null \
      || iptables -I INPUT 1 -p tcp --dport "$port" -j ACCEPT
  done
  if command -v netfilter-persistent >/dev/null 2>&1; then netfilter-persistent save >/dev/null; fi
fi
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
fi

echo "== 3/5 Configuration"
OWNER_EMAIL="" OWNER_NAME="" ORG_NAME="" LOCATION_NAME="" TIMEZONE="" CURRENCY=""
if [ -f .env.prod ]; then
  echo ".env.prod already exists, keeping it (secrets are not regenerated)."
else
  PUBLIC_IP="$(curl -fsS https://api.ipify.org 2>/dev/null || true)"
  DEFAULT_DOMAIN="${PUBLIC_IP:+${PUBLIC_IP//./-}.sslip.io}"
  echo "No domain yet? Press Enter to use a free address that points at this server."
  ask DOMAIN "Domain for ORION" "$DEFAULT_DOMAIN"
  [ -n "$DOMAIN" ] || { echo "A domain is required." >&2; exit 1; }
  ask TIMEZONE "Time zone (IANA name)" "America/New_York"
  ask CURRENCY "Currency (3 letters)" "USD"
  umask 077
  {
    echo "ORION_DOMAIN=$DOMAIN"
    echo "DJANGO_SECRET_KEY=$(openssl rand -base64 48 | tr -d '\n')"
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
    echo "ORION_FIELD_ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n')"
    echo "ORION_DEFAULT_TIMEZONE=$TIMEZONE"
    echo "ORION_DEFAULT_CURRENCY=$CURRENCY"
    echo "INTEGRATIONS_MODE=fake"
  } > .env.prod
  chmod 600 .env.prod
  echo "Wrote .env.prod. BACK UP ORION_FIELD_ENCRYPTION_KEY: without it employee documents are unreadable."
fi
DOMAIN="$(grep '^ORION_DOMAIN=' .env.prod | cut -d= -f2-)"
TIMEZONE="${TIMEZONE:-$(grep '^ORION_DEFAULT_TIMEZONE=' .env.prod | cut -d= -f2-)}"
CURRENCY="${CURRENCY:-$(grep '^ORION_DEFAULT_CURRENCY=' .env.prod | cut -d= -f2-)}"

echo "== 4/5 Starting ORION (the first build takes several minutes)"
$COMPOSE up -d --build
echo -n "Waiting for the backend"
for _ in $(seq 1 90); do
  if [ "$($COMPOSE ps --format '{{.Health}}' backend 2>/dev/null)" = "healthy" ]; then break; fi
  echo -n "."; sleep 5
done
echo

echo "== 5/5 Owner account"
if $COMPOSE exec -T backend python manage.py shell -c \
  "import sys; from apps.accounts.models import User; sys.exit(0 if User.objects.exists() else 1)" \
  >/dev/null 2>&1; then
  echo "An account already exists, skipping."
else
  ask ORG_NAME "Restaurant (company) name" "My Restaurant"
  ask LOCATION_NAME "First location name" "Main"
  ask OWNER_NAME "Your name" "Owner"
  ask OWNER_EMAIL "Your email (your sign-in)" ""
  [ -n "$OWNER_EMAIL" ] || { echo "An email is required." >&2; exit 1; }
  while true; do
    read -r -s -p "Password (10+ characters, not a common one): " OWNER_PASSWORD; echo
    read -r -s -p "Repeat password: " REPEAT; echo
    [ "$OWNER_PASSWORD" = "$REPEAT" ] && break
    echo "They did not match, try again."
  done
  $COMPOSE exec -T -e ORION_OWNER_PASSWORD="$OWNER_PASSWORD" backend \
    python manage.py create_restaurant \
    --org "$ORG_NAME" --location "$LOCATION_NAME" \
    --owner-email "$OWNER_EMAIL" --owner-name "$OWNER_NAME" \
    --timezone "$TIMEZONE" --currency "$CURRENCY"
  unset OWNER_PASSWORD REPEAT
fi

echo
echo "Done. Open https://$DOMAIN and sign in. You will be asked to set up an authenticator app."
echo "Nightly backup (run once):"
echo "  (crontab -l 2>/dev/null; echo '15 3 * * * $PWD/deploy/backup.sh >> /var/log/orion-backup.log 2>&1') | crontab -"
