'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { Installation } from '../lib/types';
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
          <p>Loading installations...</p>
        ) : items.length === 0 ? (
          <p style={{ color: 'var(--ink-secondary)', margin: 0 }}>
            No installations have been activated yet.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Business Client</th>
                  <th>Machine / Host</th>
                  <th>Environment</th>
                  <th>Code Prefix</th>
                  <th>Status</th>
                  <th>Activated</th>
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
                    <td>{new Date(inst.activated_at).toLocaleString()}</td>
                    <td>
                      {inst.status === 'active' ? (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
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
        message={`Revoke installation on "${revokeTarget?.hostname || revokeTarget?.machine_id}" for "${revokeTarget?.client_name}"?`}
        confirmLabel="Revoke Installation"
        requireReason
        onConfirm={(reason) => (revokeTarget ? handleRevoke(revokeTarget, reason) : undefined)}
        onCancel={() => setRevokeTarget(null)}
      />
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
