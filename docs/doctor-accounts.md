# Doctor accounts, sessions, and access

## Accounts and roles

Staff accounts live in Postgres (`staff_accounts`) via `secondlook.staff`. Roles: `doctor`, `admin` (see `STAFF_ROLES` in `src/secondlook/staff/models.py`).

Staff tables **intentionally store clinician PII** (login email, display name). They are exempt from the patient no-PHI column policy documented in `POLICY.md` §5.4 and the staff models module docstring — patient tables reference staff by opaque ids only.

Create and maintain accounts with the admin CLI:

```bash
export ATHENA_DATABASE_URL=postgresql+psycopg://…
python validation/staff_admin.py create --email you@clinic.example --name "Dr Example" --role doctor
python validation/staff_admin.py reset-password --email you@clinic.example
python validation/staff_admin.py grant --email you@clinic.example --case-id <uuid> --role owner
python validation/staff_admin.py revoke --email you@clinic.example --case-id <uuid>
python validation/staff_admin.py list
```

(`validation/staff_admin.py` — subcommands: `create`, `reset-password`, `deactivate`, `grant`, `revoke`, `list`.)

## Sessions

Doctor browsers authenticate with **server-side sessions** (see ADR 0003):

| Mechanism | Detail |
|-----------|--------|
| Cookie | `HttpOnly`, `SameSite=Strict`, path `/api`, name from `SESSION_COOKIE` |
| CSRF | `X-CSRF-Token` header on mutating requests; HMAC-derived from session secret |
| Idle timeout | Configurable; client shows warning 120s before idle expiry (`AuthProvider.jsx`) |
| Absolute expiry | `expires_at` on login/refresh; server rejects expired sessions |
| Rate limit | Login: 20 attempts / 10 minutes per client IP (`auth.py`) |
| Lockout | Failed password policy → locked account with retry window |

API routes: `POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/auth/refresh`, `GET /api/auth/me`.

Service and automation callers continue to use `X-Athena-Api-Key` (not stored in the browser).

## Case access

`CaseAccess` rows tie a staff account to a case with role `owner` or `member`. The intake/workspace API checks the principal on every case-scoped route.

## Audit log

`StaffStore.append_audit` records actor (`staff` or `service`), action, case/target ids, and JSON detail **without patient free-text**. Typical actions: `case.ask`, `case.trials`, `case.seen`, login failures, proposal accept/reject (via intake routes).

Audit rows are queryable via the staff store / DB for support; production monitoring should aggregate by action, not export PHI.

## Workspace client behaviour

- Unsigned users hitting `/w/*` redirect to `/w/sign-in` (`RequireAuth.jsx`).
- 401 responses trigger sign-in redirect with return path preserved where safe.
- Typed correction drafts live in `sessionStorage` only (cleared on sign-out).