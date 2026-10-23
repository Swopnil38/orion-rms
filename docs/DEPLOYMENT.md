# Deploying ORION to a server

This guide puts the whole stack on **one Linux server** with Docker Compose and automatic HTTPS. It works the same on any VPS (Hetzner, DigitalOcean, Vultr) and on Oracle Cloud Always Free (an Arm VM with up to 4 CPUs and 24 GB RAM; capacity in busy regions can need retries, so check Oracle's current terms). Free web hosts that sleep or expire their databases are fine for a demo but not for a real restaurant: the kitchen screen must be up at service time.

Nothing here has been run against a real server yet (the build environment has no Docker). `make check` and CI build the images, but expect to fix small things on the first deploy and send them back as a PR.

## What runs

| Service | Role |
|---|---|
| caddy | HTTPS on 80/443, certificates renewed automatically, the only public port |
| frontend | Next.js; also proxies `/api` and `/ws` to Django, so one domain is enough |
| backend | Django (ASGI) with REST and the realtime socket |
| worker, beat | Celery tasks and the schedule (auto-posting of closed days, reminders, sync) |
| postgres, redis | Data and queues, on a private network with volumes |

Files: `docker-compose.prod.yml`, `deploy/Caddyfile`, `.env.prod.example`, `deploy/backup.sh`.

Prefer a managed platform with no server to look after? See [DEPLOY-DIGITALOCEAN.md](DEPLOY-DIGITALOCEAN.md). The free Render demo ([DEPLOY-RENDER.md](DEPLOY-RENDER.md)) is for trials only.

## Quick start (recommended): one command

On a fresh Ubuntu server (a free Oracle Cloud Always Free Arm VM, or any $5 to $10 VPS), after opening ports 80 and 443 in the provider's firewall:

```bash
sudo git clone https://github.com/Swopnil38/orion-rms.git /opt/orion
cd /opt/orion && sudo bash deploy/bootstrap.sh
```

It installs Docker, asks for your domain (press Enter to use a free `<ip>.sslip.io` address with automatic HTTPS), generates the secrets, starts everything and creates your owner account. Back up the `ORION_FIELD_ENCRYPTION_KEY` line from `/opt/orion/.env.prod`. The manual sections below explain each step. If the repository is private, Git asks for your GitHub username and a personal access token.

## 1. Server

- Ubuntu 22.04 or 24.04, at least 2 CPUs and 4 GB RAM (the 4 CPU / 24 GB Oracle Arm shape is plenty). Arm is fine: every image used has an arm64 build.
- Open inbound ports 80 and 443 (and 22 for SSH) in the provider's firewall and in the server firewall.
- Install Docker: <https://docs.docker.com/engine/install/ubuntu/> (includes the `docker compose` plugin).
- Add a non-root deploy user in the `docker` group and use SSH keys, not passwords.

## 2. Domain

Buy or use a domain, add an **A record** (and AAAA if the server has IPv6) for e.g. `orion.yourrestaurant.com` pointing at the server's public IP. Caddy cannot get a certificate until this resolves.

## 3. Get the code and configure

```bash
sudo mkdir -p /opt/orion && sudo chown $USER /opt/orion
git clone https://github.com/Swopnil38/orion-rms.git /opt/orion && cd /opt/orion
cp .env.prod.example .env.prod && chmod 600 .env.prod
```

Edit `.env.prod`:

- `ORION_DOMAIN`, `ORION_DEFAULT_TIMEZONE`, `ORION_DEFAULT_CURRENCY`.
- `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD`: `openssl rand -base64 48` for each.
- `ORION_FIELD_ENCRYPTION_KEY`: the Fernet key command is in the file's header. **Back this key up somewhere safe.** Without it the encrypted employee documents cannot be read again.
- Leave `INTEGRATIONS_MODE=fake` for the first deploy. Email, SMS and card charges stay simulated until you choose to go live (section 8).

## 4. Start

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
```

The first build takes several minutes. When `backend` is healthy, open `https://<your domain>/login`. Health endpoints: `/healthz` (process up) and `/readyz` (database and Redis reachable).

## 5. Create your restaurant and owner

This is a real account, not the demo data (do not run `seed_demo` in production).

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec backend \
  python manage.py create_restaurant \
  --org "Your Restaurant Group" --location "Main" \
  --owner-email you@example.com --owner-name "Your Name" \
  --timezone America/New_York --currency USD
```

It asks for the owner password (or reads `ORION_OWNER_PASSWORD`). Sign in; you are asked to set up two-step verification with an authenticator app. Store the recovery codes. Then follow the setup order in the app: menu, tables and floor plan, staff and PINs, devices (register each tablet with a one-time code), printers, tax and tips settings.

## 6. Backups (do this before real use)

```bash
chmod +x deploy/backup.sh
crontab -e   # add:  15 3 * * * /opt/orion/deploy/backup.sh >> /var/log/orion-backup.log 2>&1
```

It writes a database dump and a media archive nightly and keeps 14 days. **Copy the backup folder off the server** (another machine or object storage); a backup on the same disk is lost with the disk. Test a restore once:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T postgres \
  pg_restore -U orion -d orion --clean --if-exists < ~/orion-backups/db-<stamp>.dump
```

## 7. Updates

```bash
cd /opt/orion && git pull
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

Migrations run automatically when the backend starts. They are written to be backward compatible, so a brief overlap of old and new containers is safe. Take a backup first for any release that adds migrations.

## 8. Going live with real services (ask the owner first)

Each of these needs the owner's explicit go-ahead because it uses real accounts or money:

- **Email** (Brevo SMTP): set `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD`, and use a verified sender in `DEFAULT_FROM_EMAIL`. Add your own address to `ORION_OUTBOUND_ALLOWLIST` first and test; real guests only receive mail once the allow-list is widened.
- **Card payments** (Stripe): test keys first. Add a webhook endpoint in Stripe pointing at `https://<domain>/api/v1/webhooks/stripe` and put its signing secret in `STRIPE_WEBHOOK_SECRET`. Live keys only after a full test-mode run and the owner's approval.
- Then set `INTEGRATIONS_MODE=live` and restart.
- Tax rules, receipts and labor presets are defaults, not legal advice: have an accountant confirm them for your jurisdiction.

## 9. Monitoring

Point a free uptime monitor (UptimeRobot, Better Stack) at `https://<domain>/readyz` every 1 to 5 minutes and alert to your phone. Logs: `docker compose -f docker-compose.prod.yml logs -f backend worker`.

## Troubleshooting

- **Certificate not issued:** the DNS record must point at this server and ports 80/443 must be open; check `docker compose ... logs caddy`.
- **`readyz` fails:** `docker compose ... logs backend`; usually a wrong `.env.prod` value or Postgres still starting.
- **Kitchen screens do not update:** the realtime socket goes through the same domain; make sure no proxy or firewall in front strips WebSocket upgrades.
- **Out of disk:** `docker system prune -f` removes unused images; check backup folder size.
