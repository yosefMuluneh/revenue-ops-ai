# Authentication and workspace isolation

RevOps uses Clerk for identity and PostgreSQL for tenant isolation. The browser completes the Google OAuth flow; FastAPI verifies the resulting Clerk session JWT on every protected API request.

## Identity provider setup

1. Create a Clerk application in the Clerk Dashboard.
2. In User & Authentication → Social connections, enable Google.
3. Configure Google OAuth credentials as required by Clerk and enable Google as the sign-in method.
4. Disable password, email-code, and other sign-in methods if this deployment should be Google-only.
5. In API keys, copy the publishable key (pk_test_... for development), secret key (sk_test_... for development), and JWT public key (PEM).
6. In the Clerk instance/session token settings, obtain the exact iss value from a test session token. Set that value as CLERK_ISSUER; do not guess or derive it from the dashboard URL.
7. Add the frontend's exact origin(s) to the allowed origins / authorized parties configuration.

The frontend uses the Clerk React SDK. The backend does not handle Google OAuth redirects or passwords. It validates RS256 signatures, issuer, expiry, and authorized party, then retrieves a verified primary email from Clerk's Backend API when provisioning a local user record.

## Environment configuration

Backend .env:

    DATABASE_URL=postgresql+asyncpg://revops_app:APP_PASSWORD@localhost:5433/revops
    MIGRATION_DATABASE_URL=postgresql+psycopg2://user:ADMIN_PASSWORD@localhost:5433/revops
    WORKER_DATABASE_URL=postgresql+asyncpg://revops_worker:WORKER_PASSWORD@localhost:5433/revops
    CLERK_SECRET_KEY=sk_test_your_secret_key
    CLERK_JWT_KEY="-----BEGIN PUBLIC KEY-----\nYOUR_PEM_PUBLIC_KEY\n-----END PUBLIC KEY-----"
    CLERK_ISSUER=https://your-instance.clerk.accounts.dev
    CLERK_AUTHORIZED_PARTIES=http://localhost:5173,http://127.0.0.1:5173
    CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173
    LEGACY_WORKSPACE_OWNER_EMAIL=you@example.com

Frontend frontend/web/.env.local:

    VITE_API_URL=http://127.0.0.1:8001/api/v1
    VITE_CLERK_PUBLISHABLE_KEY=pk_test_your_publishable_key

The JWT key accepts escaped newlines as shown. CLERK_SECRET_KEY is backend-only and must never be placed in a Vite variable or committed. Vite exposes VITE_ variables in the browser bundle; only Clerk's publishable key and the API URL belong there.

For production, use Clerk live keys, the production Clerk issuer, the exact deployed frontend origin in both CLERK_AUTHORIZED_PARTIES and CORS_ALLOWED_ORIGINS, and managed secret storage. Never reuse development keys in production.

## PostgreSQL roles and least privilege

The database administrator role is reserved for migrations and administration. The API and worker must use separate login roles:

| Role | Attributes | Database privileges |
|---|---|---|
| `user` | Existing administrative role | Schema migrations and administration only |
| `revops_app` | NOSUPERUSER, NOBYPASSRLS | CRUD on leads, agent_runs, users, workspaces, workspace_memberships; subject to RLS |
| `revops_worker` | NOSUPERUSER, BYPASSRLS | SELECT and UPDATE on agent_runs only |

The worker needs BYPASSRLS to claim queue items across workspaces. Its credentials are separate from the API, it cannot read the leads or identity tables, and it is never exposed to HTTP requests. The API role cannot assume the worker role. Do not grant membership in either role to the other.

Create the roles interactively so passwords are entered at hidden prompts rather than saved in shell history:

    docker exec -it revops_db psql -U user -d revops

At the psql prompt:

    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revops_app') THEN
            CREATE ROLE revops_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
        END IF;
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'revops_worker') THEN
            CREATE ROLE revops_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
        END IF;
    END
    $$;

    ALTER ROLE revops_app NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    ALTER ROLE revops_worker NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT BYPASSRLS;
    GRANT CONNECT ON DATABASE revops TO revops_app, revops_worker;
    \password revops_app
    \password revops_worker
    \q

The follow-up Alembic migration verifies the role attributes, grants the API role workspace-scoped table privileges and grants the worker SELECT/UPDATE on agent_runs only. It also removes the application-settable worker-mode RLS policy bypass. Run it only after creating the roles.

If the roles already exist, the ALTER ROLE statements reconcile their security attributes. Use \password to rotate their passwords safely.

## Existing database migration and ownership

Back up PostgreSQL before applying migrations.

The workspace migration creates users (keyed by Clerk's stable user ID), workspaces, workspace_memberships, and workspace_id columns on leads and agent runs.

All pre-existing leads and agent runs are backfilled into one Legacy workspace. No existing research, sources, drafts, or runs are deleted.

Set LEGACY_WORKSPACE_OWNER_EMAIL to the verified Google email of the person who should retain the existing data before their first sign-in. When that account first authenticates, it is assigned to the legacy workspace. Other users receive a new private workspace. If the owner email is not configured or does not match, the legacy records remain inaccessible rather than being exposed to the first account that signs in.

Apply migrations using the administrator connection:

    uv sync
    uv run alembic upgrade head

## Tenant enforcement

- FastAPI derives the user from a verified bearer token. Client-supplied user or workspace IDs are never used to authorize access.
- Every lead repository operation is scoped by the authenticated workspace.
- Agent-run reads, creation, decisions, and list filters are workspace-scoped.
- Agent runs carry the same workspace ID as their lead.
- PostgreSQL row-level security (RLS) is enabled and forced on both leads and agent_runs. The API sets a transaction-local workspace context; a SQLAlchemy transaction hook reapplies it after commits.
- The worker uses a separate database login with BYPASSRLS and only SELECT/UPDATE privileges on agent_runs. It consumes immutable snapshots and does not query leads.
- Cross-workspace record lookups return 404, not a record or its metadata.

RLS is defense-in-depth for the API role. The administrative role and the separately credentialed worker role are privileged by design and must never be used by HTTP request handling.

## Local run

1. Configure both environment files.
2. Run the API: uv run uvicorn app.main:app --reload --port 8001.
3. Run the worker separately: uv run python -m app.workers.
4. Run the React app from frontend/web: npm install, then npm run dev.
5. Open http://localhost:5173 and continue with Google.

The frontend shows a setup screen when its publishable key is missing. The API returns 503 for authentication requests when backend Clerk verification is not configured; it does not silently fall back to unauthenticated access.

## Verification checklist

- No bearer token: protected API returns 401.
- Invalid signature, expired token, wrong issuer, or untrusted azp: request is rejected.
- API role has NOSUPERUSER and NOBYPASSRLS and does not own tenant tables.
- With no app.workspace_id setting, API-role queries return zero rows from leads and agent_runs.
- With workspace A's context, API-role queries see only workspace A.
- The worker role can SELECT/UPDATE agent_runs across workspaces but has no privilege on leads or identity tables.
- User A and User B receive different private workspaces.
- A cannot list, retrieve, update, or make decisions on B's lead or agent run, even when A knows its numeric/string ID.
- Existing leads and agent runs remain attached to the configured legacy owner workspace.
- Worker can claim and complete runs from multiple workspaces without changing the tenant ID.
