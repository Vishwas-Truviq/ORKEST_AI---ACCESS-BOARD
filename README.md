# Orkest AI Enterprise Access Board

Enterprise licensing, access code generation, and installation monitoring for Orkest AI.

- **Frontend (`web/`)**: Next.js (App Router, TypeScript) — deploys to **Vercel**
- **Backend (`api/`)**: FastAPI (Python) — deploys to **Render**
- **Database & Auth (`supabase/`)**: Supabase Postgres + Supabase Auth

---

## 1. Supabase Setup

1. Create a Supabase project.
2. Run the SQL migrations in order via the Supabase SQL Editor (or `supabase db push`):
   - `supabase/migrations/0001_initial_schema.sql`
   - `supabase/migrations/0002_seed_packs.sql` (seeds **Camunda**, **Temporal**, and **Kogito** packs and capabilities; packs remain fully configurable from the dashboard)
   - `supabase/migrations/0003_sync_capabilities.sql`
   - `supabase/migrations/0004_release_profiles.sql`
   - `supabase/migrations/0005_license_length_and_deployment.sql` (apply it before you deploy the API version that needs it)
   - `supabase/migrations/0006_license_server_backups.sql` (the license server's records are copied here; without it only that backup is off)
3. Create an administrator user in **Authentication → Users**, set `app_metadata.role = "admin"`, and optionally add their email to `ADMIN_EMAILS` in `api/.env` (when set, `ADMIN_EMAILS` narrows access — it does not grant access without the `admin` role).

---

## 2. Local Development

### Backend (FastAPI)

```bash
cd Others/apps/access-board/api
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # fill in DATABASE_URL, SUPABASE_URL, SUPABASE_JWT_SECRET, ACCESS_CODE_PEPPER, ADMIN_EMAILS
uvicorn app.main:app --reload --port 8000
```

Run backend tests:

```bash
pytest tests -v
```

### Frontend (Next.js)

```bash
cd Others/apps/access-board/web
npm install
cp .env.example .env.local  # fill in NEXT_PUBLIC_API_URL, NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY
npm run dev
```

Open `http://localhost:3000`.

---

## 3. Deployment

- **Backend (Render)**: Point a Render Web Service at `Others/apps/access-board/api` (uses `render.yaml`), set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `ADMIN_EMAILS`, `ACCESS_CODE_PEPPER`, and `CORS_ORIGINS=https://your-vercel-domain.vercel.app`.
- **Frontend (Vercel)**: Import the repo in Vercel with Root Directory `Others/apps/access-board/web`, and set `NEXT_PUBLIC_API_URL` (your Render URL), `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.

---

## 4. Activation API Example (`curl`)

Once an admin generates an access code (e.g. `ork_...`) in the Access Board:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/activate \
  -H "Content-Type: application/json" \
  -d '{
    "code": "ork_your_generated_code_here",
    "machine_id": "prod-server-01",
    "hostname": "orkest-prod-01",
    "os_info": "Ubuntu 24.04",
    "cli_version": "0.1.0"
  }'
```

Duplicate activation from the same `machine_id` or exceeding `max_installations` returns `403` (`{"detail": "This access code is not valid."}`).


## Customer distribution

Keycloak and OpenBao are the default identity and secret-store services in the Orkest distribution manager. The Access Board authorizes the purchased capability set and the chosen provider profile. The license server signs a manifest for a matching published release.

To connect existing vendor deployments:

1. Apply `supabase/migrations/0004_release_profiles.sql` to the Access Board database.
2. Configure the same randomly generated service token in the Board API as `DISTRIBUTION_SERVICE_TOKEN` and in the license server as `ORKEST_ACCESS_BOARD_TOKEN`. Use a secret manager. Never include the token in browser or customer settings.
3. Set `DISTRIBUTION_SERVICE_URL` to the license server's HTTPS origin and `ORKEST_ACCESS_BOARD_URL` to the Board API's HTTPS origin. Local HTTP is accepted for isolated fixtures only on loopback.
4. Publish a verified customer release with the distribution build script. The catalog requires a runtime signing-key fingerprint, a staged file inventory digest and the exact purchased module selection. Dummy releases are excluded.
5. The operator selects the customer, the purchased capabilities, the sign-in, the memory and where it runs. If that client has no ready images, **Build This Client's Images** builds them. Then the operator chooses the license length and how long the code can be used, and generates the access code. The customer uses the regular distribution manager. A retry on the same installation identity does not consume a second seat. Revocation prevents new registry credentials at once. The vendor's copy of a client's images is removed one day after activation, unless a code with a free seat still needs it; build again to let the client download again.
6. Deploy a single license-server process per state directory and configure trusted ingress rate limiting. The current file-backed registry credential store is not a distributed state store. If forwarded client addresses are needed, configure `ORKEST_TRUST_PROXY=true` plus `ORKEST_TRUSTED_PROXY_IPS` (the direct trusted proxy addresses). The ingress must replace incoming forwarding headers.

When distribution is configured, the former public Board activation endpoint directs users to the distribution manager. The private preview, commit and grant endpoints require the vendor service token. The license server checks grant status before issuing each registry token. No access code is stored in plain text.

The in-memory fixture integration can be run from the parent source checkout with `ORKEST_BOARD_PYTHON` set to a Python executable with Board API dependencies installed, then `node --test licensing/license-server/test/board-integration.test.js`. Production database and registry acceptance require disposable infrastructure and remain separate checks.


## Administrator access, replicas and revocation

**Who is an administrator.** Every `/api/v1/admin/*` call needs a Supabase JWT that is signed correctly, was issued by `SUPABASE_URL/auth/v1`, has audience `authenticated`, carries `sub`, `exp`, `iss` and `aud`, is unexpired, and has `app_metadata.role == "admin"`. If `ADMIN_EMAILS` is set, the token's email must also be on that list (a narrower policy, never a wider one). An operator *receives* access when the Supabase project owner sets `app_metadata.role = "admin"` for that user (and adds their email to `ADMIN_EMAILS` if used); they *lose* it when the role is removed or the email is taken off the list. Supabase access tokens expire on their own schedule (default one hour), so removal takes effect when the current token expires; for immediate removal also revoke the user's sessions in Supabase. Production role mapping remains an owner decision.

**Signed out after 5 minutes.** The console signs the operator out after five minutes without mouse, keyboard or touch, also when the browser is closed and opened again later. It waits while images are being built and while a new access code is on the screen. This is a rule of the web page; the access token itself still ends on Supabase's schedule.

**The build server (InstaBox) sleeps when nobody uses it.** Opening the dashboard wakes it. The uptime check on `/health` keeps only this API and the database awake.

**Replicas and rate limits.** The activation rate limiter and lockout counters live in each API process. The supported topology is **one API instance**. Running N replicas multiplies the effective quota by N because the counters are not shared. The API therefore refuses to start when `EXPECTED_REPLICAS` is greater than 1, unless `ALLOW_PROCESS_LOCAL_RATE_LIMIT=true` acknowledges that a shared limit is enforced at the ingress. A database-backed atomic counter is not implemented; this bound is documented rather than qualified. Trusted proxy handling is explicit (`TRUST_PROXY`, `TRUSTED_PROXY_IPS`). Seat decisions do not depend on the limiter: they are decided inside one database transaction (`SELECT ... FOR UPDATE` on the code row plus a unique `(code_id, machine_id)` key), so two replicas racing for the last seat still grant exactly one.

**Duplicate issuance.** The web console sends one `request_id` per order. If a response is lost and the operator retries, the second request returns `409` without a code; the first code is in the code list. If its plaintext was never copied, revoke that prefix and issue a replacement.

**Revoking a code is not ending a session.** Revoking a code blocks new activations and later registry-grant checks. An installation that renews its license online can renew for seven more days after its code or installation is revoked, or its client is suspended, and then stops. An installation that does not renew keeps the license it was given until its end date. The console lists the affected installations before it asks for confirmation.

**Logs.** Security events use logger `orkest.board` and contain only keyed opaque identifiers (for example `client=3f9a…`) and activation UUIDs. Raw access codes, bearer tokens, machine names, e-mail addresses and client addresses are never logged.

**Tests.** `python -m pytest tests -ra` runs offline. The PostgreSQL concurrency tests (`tests/test_postgres_concurrency.py`) run only when `BOARD_TEST_DATABASE_URL` points at a disposable server whose role can create databases; each test creates and drops its own database. `cd web && npm test` runs the console tests (Vitest, jsdom).
