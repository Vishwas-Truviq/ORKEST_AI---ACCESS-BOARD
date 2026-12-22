import type {
  AccessCode,
  AccessCodeCreated,
  DistributionOptions,
  ReleaseBuildOrder,
  ReleaseBuildStatus,
  ReleaseProfile,
  AuditListResponse,
  BusinessClient,
  DashboardData,
  Installation,
  PackCapability,
  TechnologyPack,
} from './types';

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');

async function request<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === 'string' ? body.detail : `Request failed with status ${res.status}`;
    throw Object.assign(new Error(detail), { status: res.status });
  }
  return body as T;
}

export const api = {
  getDashboard: (token: string) => request<DashboardData>(token, '/api/v1/admin/dashboard'),

  listClients: (token: string, search = '', status = '') => {
    const qs = new URLSearchParams();
    if (search) qs.set('search', search);
    if (status) qs.set('status', status);
    return request<BusinessClient[]>(token, `/api/v1/admin/clients?${qs.toString()}`);
  },
  createClient: (
    token: string,
    payload: { name: string; contact_name: string; contact_email: string; notes: string },
  ) => request<BusinessClient>(token, '/api/v1/admin/clients', { method: 'POST', body: JSON.stringify(payload) }),
  updateClient: (
    token: string,
    id: string,
    payload: Partial<{ name: string; contact_name: string; contact_email: string; notes: string; status: 'active' | 'suspended' }>,
  ) => request<BusinessClient>(token, `/api/v1/admin/clients/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  listPacks: (token: string) => request<TechnologyPack[]>(token, '/api/v1/admin/packs'),
  createPack: (token: string, payload: { slug: string; name: string; description: string }) =>
    request<TechnologyPack>(token, '/api/v1/admin/packs', { method: 'POST', body: JSON.stringify(payload) }),
  updatePack: (token: string, id: string, payload: Partial<{ name: string; description: string; is_active: boolean }>) =>
    request<TechnologyPack>(token, `/api/v1/admin/packs/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  createCapability: (token: string, packId: string, payload: { slug: string; name: string; description: string }) =>
    request<PackCapability>(token, `/api/v1/admin/packs/${packId}/capabilities`, { method: 'POST', body: JSON.stringify(payload) }),
  updateCapability: (token: string, id: string, payload: Partial<{ name: string; description: string; is_active: boolean }>) =>
    request<PackCapability>(token, `/api/v1/admin/capabilities/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  listCodes: (token: string, search = '', status = '') => {
    const qs = new URLSearchParams();
    if (search) qs.set('search', search);
    if (status) qs.set('status', status);
    return request<AccessCode[]>(token, `/api/v1/admin/codes?${qs.toString()}`);
  },
  distributionAwake: (token: string) => request<{ awake: boolean }>(token, '/api/v1/admin/distribution/awake'),
  distributionOptions: (token: string) => request<DistributionOptions>(token, '/api/v1/admin/distribution/options'),
  releaseProfiles: (token: string, payload: { client_id: string; capability_ids: string[] }, signal?: AbortSignal) =>
    request<{ configured: boolean; profiles: ReleaseProfile[] }>(token, '/api/v1/admin/distribution/profiles',
      { method: 'POST', body: JSON.stringify(payload), signal }),
  startBuild: (token: string, order: ReleaseBuildOrder) =>
    request<ReleaseBuildStatus>(token, '/api/v1/admin/distribution/builds',
      { method: 'POST', body: JSON.stringify(order) }),
  getBuildStatus: (token: string, id: string) =>
    request<ReleaseBuildStatus>(token, `/api/v1/admin/distribution/builds/${encodeURIComponent(id)}`),
  createCode: (
    token: string,
    payload: { client_id: string; capability_ids: string[]; max_installations: number; expires_in_days: number; license_days: number; deployment_model: string; release_profile: string; request_id: string },
  ) => request<AccessCodeCreated>(token, '/api/v1/admin/codes', { method: 'POST', body: JSON.stringify(payload) }),
  revokeCode: (token: string, id: string, reason: string) =>
    request<AccessCode>(token, `/api/v1/admin/codes/${id}/revoke`, { method: 'POST', body: JSON.stringify({ reason }) }),

  listInstallations: (token: string, search = '', status = '', clientId = '') => {
    const qs = new URLSearchParams();
    if (search) qs.set('search', search);
    if (status) qs.set('status', status);
    if (clientId) qs.set('client_id', clientId);
    return request<Installation[]>(token, `/api/v1/admin/installations?${qs.toString()}`);
  },
  revokeInstallation: (token: string, id: string, reason: string) =>
    request<Installation>(token, `/api/v1/admin/installations/${id}/revoke`, { method: 'POST', body: JSON.stringify({ reason }) }),

  listAudit: (token: string, search = '', action = '') => {
    const qs = new URLSearchParams();
    if (search) qs.set('search', search);
    if (action) qs.set('action', action);
    return request<AuditListResponse>(token, `/api/v1/admin/audit?${qs.toString()}`);
  },
};
