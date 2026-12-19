'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { AuditListResponse } from '../lib/types';

interface AuditLogsTabProps {
  token: string;
}

export function AuditLogsTab({ token }: AuditLogsTabProps) {
  const [data, setData] = useState<AuditListResponse | null>(null);
  const [search, setSearch] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setData(await api.listAudit(token, search, actionFilter));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load audit logs.');
    } finally {
      setLoading(false);
    }
  }, [token, search, actionFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Audit Logs</h3>
          {data && (
            <span className={`status-pill ${data.chain.ok ? 'status-active' : 'status-revoked'}`}>
              {data.chain.ok
                ? `Log Integrity Verified (${data.chain.checked} entries)`
                : `Integrity Warning at Entry #${data.chain.broken_at}`}
            </span>
          )}
        </div>

        <div className="toolbar">
          <div className="toolbar-search">
            <label htmlFor="audit-search" className="skip-link">
              Search audit logs
            </label>
            <input
              id="audit-search"
              className="input"
              type="search"
              placeholder="Search by actor, event, or details..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            aria-label="Filter by event type"
            className="select"
            style={{ width: 220 }}
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
          >
            <option value="">All Events</option>
            <option value="client.created">Client Created</option>
            <option value="client.updated">Client Updated</option>
            <option value="code.generated">Code Generated</option>
            <option value="code.revoked">Code Revoked</option>
            <option value="code.activated">Code Activated</option>
            <option value="code.activation_denied">Activation Denied</option>
            <option value="installation.revoked">Installation Revoked</option>
          </select>
        </div>

        {loading ? (
          <p role="status">Loading audit logs...</p>
        ) : !data || data.entries.length === 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
            <p style={{ color: 'var(--ink-secondary)', margin: 0 }}>
              {search || actionFilter ? 'No audit entries match your filter.' : 'No audit entries recorded yet.'}
            </p>
            {(search || actionFilter) && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setSearch('');
                  setActionFilter('');
                }}
              >
                Clear Filters
              </button>
            )}
          </div>
        ) : (
          <div className="table-wrap" role="region" aria-label="Audit log entries">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Timestamp</th>
                  <th>Actor</th>
                  <th>Event</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {data.entries.map((entry) => (
                  <tr key={entry.id}>
                    <td>{entry.seq}</td>
                    <td title={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</td>
                    <td>
                      {entry.actor_label || entry.actor_id}
                      <div className="field-help">{entry.actor_type}</div>
                    </td>
                    <td>
                      <code>{entry.action}</code>
                    </td>
                    <td>
                      <code>{JSON.stringify(entry.details)}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
