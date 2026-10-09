# Deploy a free demo on Render

This puts ORION online for testing and showing people. It is **not** for running a real restaurant: the free plan sleeps, the free database expires, and uploaded files do not survive a redeploy. For real service use a VPS and [DEPLOYMENT.md](DEPLOYMENT.md).

The setup is not verified on a live Render account yet (no access from the build environment). The first deploy may need a small fix; use Troubleshooting below.

## What you get

| Piece | Render service | Free plan limit (from memory, check current terms) |
|---|---|---|
| Website | `orion-web` (web service) | Sleeps after 15 min idle; first visit takes about a minute |
| API, worker, scheduler | `orion-api` (one web service) | Same; also about 512 MB memory, so one small worker only |
| Database | `orion-db` (Postgres) | Expires after about 30 days; export what you need first |
| Redis | `orion-redis` (Key Value) | Small memory cap |

Free instance hours are shared across the workspace (about 750 a month). Two services kept awake around the clock use more than that, so keep-alive pings for both run out partway through the month. Ping only during hours you need, or accept the cold start.

Email, payments and other outside services stay in fake mode (`INTEGRATIONS_MODE=fake`).

## Steps

1. Push the repo to GitHub (it already is) and sign in to [render.com](https://render.com) with GitHub.
2. **New > Blueprint**, choose `Swopnil38/orion-rms`, branch `main`. Render reads `render.yaml` and lists the four resources.
3. Fill the two prompted values:
   - `ORION_BOOTSTRAP_OWNER_EMAIL`: your email for the owner login.
   - `ORION_OWNER_PASSWORD`: a long password (10+ characters, not a common one). Do not reuse one you use elsewhere.
4. **Apply**. The first build takes several minutes. Deploy order is database and Redis first, then the API, then the website.
5. Open `https://orion-web.onrender.com`, sign in with the email and password, and set up two-step sign-in with an authenticator app. Save the recovery codes.
6. Follow the in-app setup order: menu, tables, staff and PINs, devices.

The owner is created once, at the API's first start. Later restarts skip it, so changing `ORION_OWNER_PASSWORD` afterwards does not change the password (see Troubleshooting for how to reset it). The password must be 10 or more characters.

## If the service names are taken

Render service names are global. If `orion-api` or `orion-web` is taken, Render adds a suffix and the addresses change. Edit these in `render.yaml` (or the service environment settings) to match the real addresses:

- `orion-api`: `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `ORION_FRONTEND_URL`
- `orion-web`: `BACKEND_URL` (this is baked in at build, so trigger a new deploy after changing it)

## Keeping it awake

An external pinger (for example UptimeRobot, free) hitting `https://orion-web.onrender.com/` and `https://orion-api.onrender.com/readyz` every 5 minutes avoids the sleep. See the hours note above.

## Limits to know

- No shell on the free plan, so there is no `manage.py` access. Owner creation is automatic (above); other one-off commands need a paid plan or a VPS.
- No persistent disk: employee documents and other uploads are lost when the API redeploys.
- No backups. The free database cannot be restored after it expires.
- Realtime screens (kitchen display) depend on the API being awake.

## Troubleshooting

- **Website shows 500 or "bad gateway" on `/api`:** `BACKEND_URL` is wrong or the API is still waking. Check the API address, fix the value and redeploy the website.
- **API fails with "DisallowedHost" or CSRF errors:** the three address values in "If the service names are taken" do not match.
- **Health check fails:** open the API deploy logs; migration errors show there first.
- **Locked out ("Too many failed sign-in attempts" or a 429):** five wrong passwords block that email from your address for 15 minutes. Wait, then try once with the right one.
- **Cannot sign in and the password is lost or unknown:** on `orion-api` Environment set `ORION_OWNER_PASSWORD` (10+ characters) and `ORION_RESET_OWNER_PASSWORD` to `true`, save and redeploy, then sign in and set the flag back to `false`. The owner is created only once, so changing the password variable alone does nothing after the first start.
- **Cannot sign in as the owner:** the password was rejected as too weak (look for `create_restaurant skipped` in the API logs). Set a stronger `ORION_OWNER_PASSWORD`, then re-run only if no owner exists yet.

## Moving to a real server later

Dump the database from Render (`pg_dump` with the external connection string), restore it on the new server, then follow [DEPLOYMENT.md](DEPLOYMENT.md).
