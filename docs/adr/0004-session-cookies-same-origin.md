# ADR 0004: Session cookies via a same-origin proxy instead of JWTs in the browser

**Status:** Accepted · **Date:** 2026-10-04

## Context

Browsers must authenticate to the API; tokens in JavaScript-readable storage are exposed to XSS.

## Decision

Django sessions in Redis with HttpOnly, SameSite=Lax cookies, issued through the Next.js same-origin proxy. CSRF tokens are required on unsafe methods (the client reads `csrftoken` and sends `X-CSRFToken`). Registered devices hold a separate HttpOnly device cookie; PIN sessions are bound to it.

## Consequences

No token handling in the frontend; logout and revocation are server-side. Cross-site API use (public API, R4) will need its own token scheme.
