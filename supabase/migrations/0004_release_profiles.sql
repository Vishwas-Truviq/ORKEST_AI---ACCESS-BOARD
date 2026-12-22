-- Pin the provider configuration selected when the access code was issued.
ALTER TABLE public.access_codes ADD COLUMN IF NOT EXISTS release_profile text NOT NULL DEFAULT 'default';
ALTER TABLE public.access_codes DROP CONSTRAINT IF EXISTS access_code_release_profile_format;
ALTER TABLE public.access_codes ADD CONSTRAINT access_code_release_profile_format CHECK (
  release_profile = 'default' OR release_profile ~ '^auth-[a-z0-9][a-z0-9-]{0,47}\.memory-[a-z0-9][a-z0-9-]{0,47}\.secrets-[a-z0-9][a-z0-9-]{0,47}$'
);

ALTER TABLE public.access_codes ADD COLUMN IF NOT EXISTS request_id text;
CREATE UNIQUE INDEX IF NOT EXISTS access_codes_request_id_unique ON public.access_codes (request_id) WHERE request_id IS NOT NULL;
