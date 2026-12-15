-- Orkest AI Enterprise Access Board - Initial Schema
-- Run against Supabase Postgres (SQL Editor or `supabase db push`).

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Business Clients
CREATE TABLE IF NOT EXISTS public.business_clients (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (char_length(trim(name)) BETWEEN 1 AND 160),
  contact_name text NOT NULL DEFAULT '',
  contact_email text NOT NULL DEFAULT '',
  notes text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_business_clients_status ON public.business_clients(status);

-- 2. Technology Packs (configurable, not hardcoded)
CREATE TABLE IF NOT EXISTS public.technology_packs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,60}$'),
  name text NOT NULL CHECK (char_length(trim(name)) BETWEEN 1 AND 120),
  description text NOT NULL DEFAULT '',
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- 3. Pack Capabilities
CREATE TABLE IF NOT EXISTS public.pack_capabilities (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  pack_id uuid NOT NULL REFERENCES public.technology_packs(id) ON DELETE CASCADE,
  slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,80}$'),
  name text NOT NULL CHECK (char_length(trim(name)) BETWEEN 1 AND 140),
  description text NOT NULL DEFAULT '',
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_pack_capabilities_pack ON public.pack_capabilities(pack_id);

-- 4. Access Codes (only HMAC-SHA256 hash stored; plaintext shown once at creation)
CREATE TABLE IF NOT EXISTS public.access_codes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL REFERENCES public.business_clients(id) ON DELETE RESTRICT,
  code_prefix text NOT NULL,
  code_hash text NOT NULL UNIQUE,
  max_installations integer NOT NULL DEFAULT 1 CHECK (max_installations BETWEEN 1 AND 1000),
  used_installations integer NOT NULL DEFAULT 0 CHECK (used_installations >= 0),
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  revoked_reason text NOT NULL DEFAULT '',
  created_by text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_access_codes_client ON public.access_codes(client_id);
CREATE INDEX IF NOT EXISTS idx_access_codes_hash ON public.access_codes(code_hash);

-- 5. Access Code <-> Capability Join Table
CREATE TABLE IF NOT EXISTS public.access_code_capabilities (
  code_id uuid NOT NULL REFERENCES public.access_codes(id) ON DELETE CASCADE,
  capability_id uuid NOT NULL REFERENCES public.pack_capabilities(id) ON DELETE RESTRICT,
  PRIMARY KEY (code_id, capability_id)
);

-- 6. Installations (one row per activated machine per code)
CREATE TABLE IF NOT EXISTS public.installations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code_id uuid NOT NULL REFERENCES public.access_codes(id) ON DELETE RESTRICT,
  client_id uuid NOT NULL REFERENCES public.business_clients(id) ON DELETE RESTRICT,
  machine_id text NOT NULL CHECK (char_length(trim(machine_id)) BETWEEN 1 AND 160),
  hostname text NOT NULL DEFAULT '',
  os_info text NOT NULL DEFAULT '',
  cli_version text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
  activated_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz,
  UNIQUE (code_id, machine_id)
);

CREATE INDEX IF NOT EXISTS idx_installations_client ON public.installations(client_id);
CREATE INDEX IF NOT EXISTS idx_installations_status ON public.installations(status);

-- 7. Audit Logs (tamper-evident hash chain, no secrets or plaintext codes)
CREATE TABLE IF NOT EXISTS public.audit_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seq bigserial NOT NULL UNIQUE,
  actor_type text NOT NULL CHECK (actor_type IN ('admin', 'cli', 'system')),
  actor_id text NOT NULL DEFAULT '',
  actor_label text NOT NULL DEFAULT '',
  action text NOT NULL,
  target_type text NOT NULL DEFAULT '',
  target_id text NOT NULL DEFAULT '',
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  prev_hash text NOT NULL,
  entry_hash text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_seq ON public.audit_logs(seq DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON public.audit_logs(action);

-- Enable RLS on all tables (FastAPI connects with service role / privileged DB role;
-- direct anon/authenticated PostgREST access is denied by default).
ALTER TABLE public.business_clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.technology_packs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pack_capabilities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.access_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.access_code_capabilities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.installations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
