'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { Installation } from '../lib/types';
import { formatUtcDate } from '../lib/issuance';
import { ConfirmDialog } from './ConfirmDialog';
import { Toast, type ToastMessage } from './Toast';

interface InstallationsTabProps {
  token: string;
}

export function InstallationsTab({ token }: InstallationsTabProps) {
  const [items, setItems] = useState<Installation[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const notify = (kind: 'success' | 'error', text: string) => setToast({ id: Date.now(), kind, text });
  const [revokeTarget, setRevokeTarget] = useState<Installation | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setItems(await api.listInstallations(token, search, statusFilter));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load installations.');
    } finally {
      setLoading(false);
    }
  }, [token, search, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRevoke = async (inst: Installation, reason: string) => {
    await api.revokeInstallation(token, inst.id, reason);
    notify('success', `Installation on "${inst.hostname || inst.machine_id}" has been revoked.`);
    setRevokeTarget(null);
    await load();
  };

  return (
    <div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Installations</h3>
        </div>

        <div className="toolbar">
          <div className="toolbar-search">
            <label htmlFor="inst-search" className="skip-link">
              Search installations
            </label>
            <input
              id="inst-search"
              className="input"
              type="search"
              placeholder="Search by client, machine ID, or hostname..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            aria-label="Filter by installation status"
            className="select"
            style={{ width: 180 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="active">Active</option>
            <option value="revoked">Revoked</option>
          </select>
        </div>

        {loading ? (
          <p role="status">Loading installations...</p>
        ) : items.length === 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
            <p style={{ color: 'var(--ink-secondary)', margin: 0 }}>
              {search || statusFilter
                ? 'No installations match the current filter.'
                : 'No installations have been activated yet.'}
            </p>
            {(search || statusFilter) && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setSearch('');
                  setStatusFilter('');
                }}
              >
                Clear Filters
              </button>
            )}
          </div>
        ) : (
          <div className="table-wrap" role="region" aria-label="Installations list">
            <table>
              <thead>
                <tr>
                  <th>Business Client</th>
                  <th>Machine / Host</th>
                  <th>Environment</th>
                  <th>Code Prefix</th>
                  <th>Status</th>
                  <th>Activated</th>
                  <th>License ends (UTC)</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((inst) => (
                  <tr key={inst.id}>
                    <td>{inst.client_name}</td>
                    <td>
                      <strong>{inst.hostname || 'Unnamed host'}</strong>
                      <div className="field-help">
                        <code>{inst.machine_id}</code>
                      </div>
                    </td>
                    <td>
                      <div>{inst.os_info || '—'}</div>
                      <div className="field-help">{inst.cli_version ? `CLI ${inst.cli_version}` : ''}</div>
                    </td>
                    <td>
                      <code>{inst.code_prefix}…</code>
                    </td>
                    <td>
                      <span className={`status-pill status-${inst.status}`}>{inst.status}</span>
                    </td>
                    <td title={inst.activated_at}>{new Date(inst.activated_at).toLocaleString()}</td>
                    <td>{inst.license_expires_at ? formatUtcDate(inst.license_expires_at) : 'With the code'}</td>
                    <td>
                      {inst.status === 'active' ? (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          aria-label={`Revoke installation on ${inst.hostname || inst.machine_id} for ${inst.client_name}`}
                          onClick={() => setRevokeTarget(inst)}
                        >
                          Revoke
                        </button>
                      ) : (
                        <span className="field-help">Revoked</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={revokeTarget !== null}
        title="Revoke Installation"
        message={`Revoking the installation on "${revokeTarget?.hostname || revokeTarget?.machine_id}" for "${revokeTarget?.client_name}" blocks new image downloads for this computer now. Orkest there is not stopped at once: it stops when its license can no longer be renewed, 7 days from now at the latest. An installation that does not renew online keeps working until its license end date.`}
        confirmLabel="Revoke Installation"
        requireReason
        onConfirm={(reason) => (revokeTarget ? handleRevoke(revokeTarget, reason) : undefined)}
        onCancel={() => setRevokeTarget(null)}
      />
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
