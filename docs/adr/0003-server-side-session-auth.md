# ADR 0003: Server-side session auth for the doctor workspace

## Status

Accepted (2026-12-02)

## Context

The doctor workspace runs in an untrusted browser. A shared **API key cannot be embedded** in frontend JavaScript — it would be extractable from every bundle and would grant service-level access.

Doctors need familiar email/password login, idle timeout, CSRF protection on mutations, and an audit trail tied to staff identity. Patient-data routes must not accept credentials in query strings or `localStorage` bearer tokens that XSS can steal.

Hospital deployments may lack OIDC integration in v1; we still need a pattern that works on loopback and on TLS-terminated reverse proxies.

## Decision

Use **server-side sessions** for staff:

1. On successful login, issue a random session id stored in Postgres; return only a **public session token** in an `HttpOnly`, `SameSite=Strict` cookie (path `/api`).
2. Derive a **CSRF token** from the session secret; require `X-CSRF-Token` on `POST`/`PUT`/`PATCH`/`DELETE` from the SPA.
3. Keep **`X-Athena-Api-Key`** for service/admin automation and tests — never from the browser bundle.
4. Expose `GET /api/auth/me` with `seconds_until_idle_expiry` so the client can warn before idle logout.

Implementation: `src/secondlook/staff/sessions.py`, `src/secondlook/api/routes/auth.py`, workspace `AuthProvider.jsx`.

## Alternatives considered

| Alternative | Why not now |
|-------------|-------------|
| JWT in `localStorage` | XSS exfiltration; no server-side revoke without a blocklist |
| JWT in HttpOnly cookie only | Still needs rotation/revoke story; CSRF remains |
| OIDC (Keycloak, etc.) | Desirable for hospital SSO; not required for v1 demo/staging |
| Mutual TLS client certs | Heavy operational burden for clinic laptops |

## Consequences

**Positive**

- Sessions revocable server-side (`revoke_all_for_staff` on password reset).
- CSRF and cookie flags align with OWASP SPA guidance.
- Same API can serve workspace (cookie) and ingest automation (API key).

**Negative**

- Sticky sessions or shared session store required when scaling API horizontally (Postgres session table is source of truth today).
- CORS and cookie `Secure` flag must match deployment (`ATHENA_COOKIE_INSECURE` for local dev only).
- E2E and integration tests must manage cookies/CSRF like a browser (`validation/e2e_workspace.py`).

## Related

- `docs/doctor-accounts.md` — operational detail
- ADR 0002 — de-identification (patient data still never in staff audit detail blobs)