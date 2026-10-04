# Decisions log

Product and implementation decisions made where the docs were silent (CLAUDE.md §2). Newest first.
Architectural decisions live in `docs/adr/`.

## 2026-10-04 · R0 foundation

**Open owner questions (PRD §7) built on defaults, kept easy to change.**
- Market and currency: US. New locations default to `USD`, `America/New_York`, `en-US` from the `ORION_DEFAULT_*` settings in `.env`; every location stores its own currency, timezone and locale, so changing the default touches no code.
- SaaS vs single group: multi-tenant SaaS. The Organization → Brand → Location model and the tenant-isolation suite work the same for a single group, which is just one organization.
- Brand: navy + coral from the design system. All colour lives in `frontend/src/styles/tokens.css`; a rebrand is a token change.

**Implementation choices.**
- **PINs** are stored as an HMAC-SHA256 keyed digest (server secret + organization), unique per organization. A 4–6 digit PIN has too little entropy for slow hashing to help, so lockout carries the defence: 10 wrong PINs per device per 5 minutes. The keyed digest allows an indexed lookup without trying every user's hash.
- **PIN sessions** last 8 hours, only work while the browser still presents the same device cookie, and only reach the device's own location (even for an org-wide owner).
- **Login lockout** (PLT-02): 5 failures per 15 minutes per account + IP, counted in the cache. A different IP for the same account is not locked, so one attacker cannot lock a manager out everywhere.
- **Device registration codes** are 8 characters from an unambiguous alphabet, single-use, valid 15 minutes, case-insensitive. The device token is a 256-bit random value stored only as a keyed digest; the browser holds it in an HttpOnly cookie for a year.
- **Owners are org-wide**: an Owner membership has no location and reaches every location in the organization. Other roles are granted per location.
- **Location you cannot reach returns 404**, also for authenticated users of other orgs, so existence is not leaked (Architecture §6). Unauthenticated requests get 401 everywhere.
- **Fail closed on permissions**: an endpoint without a declared permission is denied at runtime as well as failing `tests/test_permissions_coverage.py`.
- **Audit entries** are blocked from UPDATE/DELETE by a Postgres trigger (migration `audit/0002`), so the guarantee holds for every client, not only the app's DB role. TRUNCATE is not blocked so test databases can be flushed; production should still deny it via grants.
- **Lower-layer events audited by subscribers**: `tenancy` and `accounts` publish `DeviceRegistered`, `DeviceRevoked`, `RoleGranted`, `PinChanged`; `audit` subscribes. This keeps the dependency direction of Architecture §4.1 (audit sits above accounts in the import-linter layers).
- **Idempotency keys** are scoped per user (or device, or anonymous session), stored 48 hours, and a 5xx response frees the key for a retry. Reusing a key with a different body returns 422 `idempotency_key_reused`; a duplicate still in flight returns 409.
- **PIN pad length** is 4 digits in R0 (all seeded PINs are 4). The backend accepts 4–6; a per-location PIN length setting comes with STF-01 so the pad knows when to auto-submit.
- **Tailwind v4** maps tokens in `frontend/src/app/globals.css` (`@theme`) instead of `tailwind.config.ts`, and removes the default palette entirely, so raw palette classes do not exist. The ESLint rule still reports them, plus inline hex colours and arbitrary pixel values.
- **KDS route** is `/kds` until stations exist (KDS-01, R1); it then becomes `/kds/[stationId]` as in Architecture §3.
- **Alerts bell, global search and assistant button** are not in the R0 Desk top bar; they arrive with the features behind them (PLT-07, AI-ASSIST-01) rather than as dead controls.
- **Demo data**: `seed_demo` creates Demo Bistro Group → Demo Bistro → Downtown with one user per role (`<role>@demo.orion.local`, password `orion-demo-2026`, PINs 1000–9000). The 90 days of sales history in Architecture §11 needs R1's orders and is added then.
