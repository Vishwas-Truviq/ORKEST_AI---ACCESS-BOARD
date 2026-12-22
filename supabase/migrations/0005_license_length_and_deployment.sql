-- The license length is separate from how long a code can be used, and the chosen deployment model is kept with the order.
-- Apply this BEFORE deploying the API version that needs it. It adds columns only; older rows keep their old meaning (license ends with the code).
ALTER TABLE public.access_codes ADD COLUMN IF NOT EXISTS license_days integer CHECK (license_days BETWEEN 1 AND 1095);
ALTER TABLE public.access_codes ADD COLUMN IF NOT EXISTS deployment_model text NOT NULL DEFAULT 'local-docker' CHECK (deployment_model ~ '^[a-z0-9][a-z0-9-]{0,40}$');

-- Set when a computer activates: that moment plus the license length.
ALTER TABLE public.installations ADD COLUMN IF NOT EXISTS license_expires_at timestamptz;

-- When a client was suspended: the seven days in which its installations keep working are counted from here.
ALTER TABLE public.business_clients ADD COLUMN IF NOT EXISTS suspended_at timestamptz;
UPDATE public.business_clients SET suspended_at = updated_at WHERE status = 'suspended' AND suspended_at IS NULL;
