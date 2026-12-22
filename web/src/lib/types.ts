export type TabId =
  | 'dashboard'
  | 'clients'
  | 'packs'
  | 'codes'
  | 'installations'
  | 'audit';

export interface BusinessClient {
  id: string;
  name: string;
  contact_name: string;
  contact_email: string;
  notes: string;
  status: 'active' | 'suspended';
  created_at: string;
  updated_at: string;
}

export interface PackCapability {
  id: string;
  pack_id: string;
  slug: string;
  name: string;
  description: string;
  is_active: boolean;
  created_at: string;
}

export interface TechnologyPack {
  id: string;
  slug: string;
  name: string;
  description: string;
  is_active: boolean;
  created_at: string;
  capabilities: PackCapability[];
}

export interface AccessCode {
  id: string;
  client_id: string;
  client_name: string;
  code_prefix: string;
  release_profile: string;
  license_days: number | null;
  deployment_model: string;
  max_installations: number;
  used_installations: number;
  status: 'active' | 'revoked' | 'expired' | 'exhausted';
  expires_at: string;
  revoked_at: string | null;
  revoked_reason: string;
  created_by: string;
  created_at: string;
  capabilities: PackCapability[];
}

export interface AccessCodeCreated {
  code: string;
  record: AccessCode;
  notice: string;
}

export interface Installation {
  id: string;
  code_id: string;
  code_prefix: string;
  client_id: string;
  client_name: string;
  machine_id: string;
  hostname: string;
  os_info: string;
  cli_version: string;
  status: 'active' | 'revoked';
  activated_at: string;
  last_seen_at: string;
  revoked_at: string | null;
  license_expires_at: string | null;
}

export interface AuditEntry {
  id: string;
  seq: number;
  actor_type: 'admin' | 'cli' | 'system';
  actor_id: string;
  actor_label: string;
  action: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown>;
  prev_hash: string;
  entry_hash: string;
  created_at: string;
}

export interface AuditListResponse {
  chain: { ok: boolean; checked: number; broken_at: number | null };
  entries: AuditEntry[];
}

export interface DashboardData {
  active_clients: number;
  suspended_clients: number;
  active_packs: number;
  active_capabilities: number;
  active_codes: number;
  active_installations: number;
  recent_audit: AuditEntry[];
}

export interface DistributionOption {
  id: string;
  label: string;
  available: boolean;
}

/** What can be chosen for a client. The server decides what is available; the console never guesses. */
export interface DistributionOptions {
  configured: boolean;
  auth?: DistributionOption[];
  memory?: DistributionOption[];
  secrets?: DistributionOption[];
  deployment?: DistributionOption[];
  builder?: boolean;
  cli_download_url?: string | null;
}

export interface ReleaseBuildOrder {
  client_id: string;
  capability_ids: string[];
  providers: { auth: string; memory: string; secrets: string };
  deployment_model: string;
  rebuild?: boolean;
}

export interface ReleaseProfile {
  deploymentModel?: string;
  edition: string;
  profile: string;
  version: string;
  providers: { auth: string; memory: string; secrets: string };
  modules: string[];
  services: string[];
}

export interface ReleaseBuildStatus {
  /** null when the images were already there. */
  id: string | null;
  edition: string;
  state: 'queued' | 'running' | 'ready' | 'failed';
  phase?: string;
  startedAt?: string | null;
  finishedAt?: string | null;
  logTail?: string[];
  error?: string | null;
}
