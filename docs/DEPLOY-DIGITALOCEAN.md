# Deploy ORION on DigitalOcean App Platform

A managed platform that runs the whole stack from this repository: website, API, background worker and scheduler, database and Redis (Valkey). It does not sleep, so there is nothing to ping. The setup lives in one file, `.do/app.yaml`.

This has **not** been run on a real DigitalOcean account yet (no access from the build environment). Expect to fix a small thing on the first deploy; send the error text and it gets fixed.

## Cost (from DigitalOcean's pricing pages, check the screen before you confirm)

| Piece | Size | Per month |
|---|---|---|
| API | 1 vCPU, 1 GB | about $10 |
| Website | 0.5 GB | about $5 |
| Worker and scheduler | 0.5 GB | about $5 |
| Postgres (development database) | 512 MB | $7 |
| Valkey (Redis) | development database | about $7 to $15 |
| Migration job | runs only at deploy | cents |

Total about **$35 to $45 a month**. There is no free plan that runs all of this reliably. The development databases are meant for trying ORION out: for real service, change the two `production: false` lines in `.do/app.yaml` to a managed cluster (more expensive, with backups).

## Steps

1. Create an account at [digitalocean.com](https://www.digitalocean.com) and add a card.
2. Open **Create, App Platform, GitHub**, allow access to `Swopnil38/orion-rms`, choose branch `main`. DigitalOcean reads `.do/app.yaml` from the repository. If it offers its own detected components instead, cancel and use **Edit App Spec** to paste the contents of `.do/app.yaml`.
3. Fill the three values it asks for:
   - `DJANGO_SECRET_KEY`: any random text of 50 or more characters (a password manager can generate it). Keep it private.
   - `ORION_OWNER_PASSWORD`: your sign-in password, 10 or more characters, not a common one.
   - `ORION_BOOTSTRAP_OWNER_EMAIL`: your email (your sign-in name).
4. Check that the summary shows about $35 to $45 a month, then **Create Resources**. The first build takes about 10 minutes.
5. When the app shows **Live**, open its address (`https://orion-xxxxx.ondigitalocean.app`), sign in with that email and password, and set up the authenticator app. Save the recovery codes.
6. In the app, follow the setup order: menu, tables, staff and PINs, devices.

## What happens on each deploy

A migration job runs first (database changes, and on the very first deploy your owner account is created). Then the API, website and worker start. The owner is created once; changing `ORION_OWNER_PASSWORD` later does nothing unless you also set `ORION_RESET_OWNER_PASSWORD` to `true` for one deploy and back to `false` afterwards.

## Limits to know

- **Uploaded files (employee documents) are lost on redeploy**, because App Platform has no disk. Use DigitalOcean Spaces (S3) by setting `AWS_S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_STORAGE_BUCKET_NAME` on the API and worker before storing real documents.
- Email, SMS and card charges stay simulated (`INTEGRATIONS_MODE=fake`) until you go live (see [DEPLOYMENT.md](DEPLOYMENT.md) section 8).
- Keep the worker at one instance (it also runs the scheduler).

## Troubleshooting

- **Deploy fails at the migration job:** open its logs. A weak or short `ORION_OWNER_PASSWORD` only skips owner creation (look for "create_restaurant skipped"); anything else is a real error to send over.
- **Website loads but sign-in fails with "incorrect":** the owner was not created. Set `ORION_OWNER_PASSWORD`, set `ORION_RESET_OWNER_PASSWORD` to `true`, deploy, sign in, then set it back to `false`.
- **Locked out:** five wrong passwords block that email for 15 minutes.
- **Realtime screens (kitchen) do not update:** check the `/ws` route in the app's Settings, Routes (it must go to `api`).

The full-control alternative is one server with Docker Compose: see [DEPLOYMENT.md](DEPLOYMENT.md).
