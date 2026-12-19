'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { DashboardData, TabId } from '../lib/types';

interface DashboardTabProps {
  token: string;
  onNavigate: (tab: TabId) => void;
}

export function DashboardTab({ token, onNavigate }: DashboardTabProps) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setData(await api.getDashboard(token));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load dashboard.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <p role="status">Loading overview...</p>;
  if (error) {
    return (
      <div className="alert alert-error" role="alert" style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
        <span>{error}</span>
        <button type="button" className="btn btn-sm" onClick={() => void load()}>
          Try Again
        </button>
      </div>
    );
  }
  if (!data) return null;

  return (
    <div>
      <div className="stats-grid" aria-label="License overview">
        <div className="stat-box">
          <div className="stat-label">Active Business Clients</div>
          <div className="stat-value">{data.active_clients}</div>
        </div>
        <div className="stat-box">
          <div className="stat-label">Active Technology Packs</div>
          <div className="stat-value">{data.active_packs}</div>
        </div>
        <div className="stat-box">
          <div className="stat-label">Active Access Codes</div>
          <div className="stat-value">{data.active_codes}</div>
        </div>
        <div className="stat-box">
          <div className="stat-label">Active Installations</div>
          <div className="stat-value">{data.active_installations}</div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Quick Actions</h3>
        </div>
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <button type="button" className="btn btn-primary" onClick={() => onNavigate('codes')}>
            Generate Access Code
          </button>
          <button type="button" className="btn" onClick={() => onNavigate('clients')}>
            Manage Business Clients
          </button>
          <button type="button" className="btn" onClick={() => onNavigate('installations')}>
            Review Installations
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Recent Activity</h3>
          <button type="button" className="btn btn-sm" onClick={() => onNavigate('audit')}>
            View Full Audit Logs
          </button>
        </div>

        {data.recent_audit.length === 0 ? (
          <p style={{ color: 'var(--ink-secondary)', margin: 0 }}>No activity recorded yet.</p>
        ) : (
          <div className="table-wrap" role="region" aria-label="Recent audit activity">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Actor</th>
                  <th>Event</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_audit.map((entry) => (
                  <tr key={entry.id}>
                    <td title={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</td>
                    <td>{entry.actor_label || entry.actor_type}</td>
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
