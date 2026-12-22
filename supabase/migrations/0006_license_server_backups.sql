-- Copies of the license server's own records (InstaBox), so a lost disk there loses nothing. The API keeps the 30 newest.
-- It adds one table only. Until it is run, everything else keeps working and the license server says that backups are not set up.
CREATE TABLE IF NOT EXISTS public.license_server_backups (
  seq bigint PRIMARY KEY CHECK (seq > 0),
  data text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Row level security with no policy: the browser's public key can neither read nor write it. Only the API's own database user can.
ALTER TABLE public.license_server_backups ENABLE ROW LEVEL SECURITY;
