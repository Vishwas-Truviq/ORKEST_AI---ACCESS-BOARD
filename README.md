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
3. Create an administrator user in **Authentication → Users**, and add their email to `ADMIN_EMAILS` in `api/.env` (or set `app_metadata.role = "admin"`).

---

## 2. Local Development

### Backend (FastAPI)

```bash
cd apps/access-board/api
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
cd apps/access-board/web
npm install
cp .env.example .env.local  # fill in NEXT_PUBLIC_API_URL, NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY
npm run dev
```

Open `http://localhost:3000`.

---

## 3. Deployment

- **Backend (Render)**: Point a Render Web Service at `apps/access-board/api` (uses `render.yaml`), set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `ADMIN_EMAILS`, `ACCESS_CODE_PEPPER`, and `CORS_ORIGINS=https://your-vercel-domain.vercel.app`.
- **Frontend (Vercel)**: Import the repo in Vercel with Root Directory `apps/access-board/web`, and set `NEXT_PUBLIC_API_URL` (your Render URL), `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.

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
