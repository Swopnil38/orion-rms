# Running ORION in GitHub Codespaces

Codespaces is the only hosting setup ORION supports. It runs the whole stack (Postgres, Redis, Mailpit, Django, worker, scheduler, Next.js) in a cloud dev container and gives you a public link.

## Start

1. Open the repo on GitHub → **Code** → **Codespaces** → open your codespace (or create one).
2. In its terminal:

```bash
cp .env.example .env        # first time only
make up-codespaces          # builds and starts everything
make seed-codespaces        # Demo Bistro with sample data (first time only)
```

3. Open the **Ports** tab, add port **3000**, and set its visibility to **Public**. Open the forwarded address.

Sign-in details are printed by the seed command and listed in the README.

## Things to know

- **It sleeps.** A codespace stops after about 30 minutes without activity. Open it again and run `make up-codespaces`; data is kept.
- **Nepal defaults.** New locations start with NPR, the Asia/Kathmandu time zone and the `en-NP` locale. Override with `ORION_DEFAULT_CURRENCY`, `ORION_DEFAULT_TIMEZONE` and `ORION_DEFAULT_LOCALE` in `.env`.
- **Not for real service.** A codespace is for demos and testing. The demo seed uses a known password; never load it with real data.
- **Why the override file.** `docker-compose.codespaces.yml` routes container traffic through the host gateway, which Codespaces needs; plain `make up` can time out on the database there.
