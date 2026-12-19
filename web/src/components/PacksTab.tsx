'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { TechnologyPack } from '../lib/types';
import { Toast, type ToastMessage } from './Toast';

interface PacksTabProps {
  token: string;
}

export function PacksTab({ token }: PacksTabProps) {
  const [packs, setPacks] = useState<TechnologyPack[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const notify = (kind: 'success' | 'error', text: string) => setToast({ id: Date.now(), kind, text });

  const [showPackForm, setShowPackForm] = useState(false);
  const [packSlug, setPackSlug] = useState('');
  const [packName, setPackName] = useState('');
  const [packDesc, setPackDesc] = useState('');

  const [addingCapFor, setAddingCapFor] = useState<string | null>(null);
  const [capSlug, setCapSlug] = useState('');
  const [capName, setCapName] = useState('');
  const [capDesc, setCapDesc] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setPacks(await api.listPacks(token));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load technology packs.');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreatePack = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      await api.createPack(token, {
        slug: packSlug.trim().toLowerCase(),
        name: packName.trim(),
        description: packDesc.trim(),
      });
      notify('success', `Added technology pack "${packName.trim()}".`);
      setPackSlug('');
      setPackName('');
      setPackDesc('');
      setShowPackForm(false);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to create pack.';
      setError(msg);
      notify('error', msg);
    }
  };

  const handleTogglePack = async (p: TechnologyPack) => {
    setError('');
    try {
      await api.updatePack(token, p.id, { is_active: !p.is_active });
      notify('success', `${p.name} is now ${!p.is_active ? 'active' : 'inactive'}.`);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to update pack.';
      setError(msg);
      notify('error', msg);
    }
  };

  const handleCreateCap = async (e: React.FormEvent, packId: string) => {
    e.preventDefault();
    setError('');
    try {
      await api.createCapability(token, packId, {
        slug: capSlug.trim().toLowerCase(),
        name: capName.trim(),
        description: capDesc.trim(),
      });
      notify('success', `Added capability "${capName.trim()}".`);
      setCapSlug('');
      setCapName('');
      setCapDesc('');
      setAddingCapFor(null);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to create capability.';
      setError(msg);
      notify('error', msg);
    }
  };

  const handleToggleCap = async (capId: string, name: string, current: boolean) => {
    setError('');
    try {
      await api.updateCapability(token, capId, { is_active: !current });
      notify('success', `${name} is now ${!current ? 'active' : 'inactive'}.`);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to update capability.';
      setError(msg);
      notify('error', msg);
    }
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
          <div>
            <h3 className="card-title">Technology Packs</h3>
            <p className="field-help" style={{ margin: '4px 0 0' }}>
              Configure which technology packs and capabilities are available when issuing access codes.
            </p>
          </div>
          <button type="button" className="btn btn-primary" onClick={() => setShowPackForm((v) => !v)}>
            {showPackForm ? 'Close Form' : 'Add Technology Pack'}
          </button>
        </div>

        {showPackForm && (
          <form onSubmit={handleCreatePack} style={{ borderTop: '1px solid var(--border)', paddingTop: 16 }}>
            <div className="field-group">
              <label htmlFor="pack-name" className="field-label">
                Pack Name (Required)
              </label>
              <input
                id="pack-name"
                className="input"
                required
                placeholder="e.g., Camunda"
                value={packName}
                onChange={(e) => setPackName(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label htmlFor="pack-slug" className="field-label">
                Pack Identifier (lowercase letters, numbers, hyphens)
              </label>
              <input
                id="pack-slug"
                className="input"
                required
                pattern="^[a-z0-9][a-z0-9-]{1,60}$"
                placeholder="e.g., camunda"
                value={packSlug}
                onChange={(e) => setPackSlug(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label htmlFor="pack-desc" className="field-label">
                Description
              </label>
              <input
                id="pack-desc"
                className="input"
                value={packDesc}
                onChange={(e) => setPackDesc(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary">
              Create Pack
            </button>
          </form>
        )}
      </div>

      {loading ? (
        <p role="status">Loading technology packs...</p>
      ) : packs.length === 0 ? (
        <div className="card">
          <p style={{ margin: 0, color: 'var(--ink-secondary)' }}>No technology packs configured yet.</p>
        </div>
      ) : (
        packs.map((pack) => (
          <div key={pack.id} className="card">
            <div className="card-header">
              <div>
                <h4 className="card-title">
                  {pack.name}{' '}
                  <span className={`status-pill ${pack.is_active ? 'status-active' : 'status-suspended'}`}>
                    {pack.is_active ? 'active' : 'inactive'}
                  </span>
                </h4>
                <div className="field-help">
                  Identifier: <code>{pack.slug}</code>
                  {pack.description ? ` — ${pack.description}` : ''}
                </div>
              </div>
              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label={`${addingCapFor === pack.id ? 'Cancel adding capability to' : 'Add capability to'} ${pack.name}`}
                  onClick={() => setAddingCapFor(addingCapFor === pack.id ? null : pack.id)}
                >
                  {addingCapFor === pack.id ? 'Cancel' : 'Add Capability'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label={`${pack.is_active ? 'Disable' : 'Enable'} pack ${pack.name}`}
                  onClick={() => handleTogglePack(pack)}
                >
                  {pack.is_active ? 'Disable Pack' : 'Enable Pack'}
                </button>
              </div>
            </div>

            {addingCapFor === pack.id && (
              <form
                onSubmit={(e) => handleCreateCap(e, pack.id)}
                style={{ background: 'var(--surface-muted)', padding: 16, borderRadius: 6, marginBottom: 16 }}
              >
                <div className="field-group">
                  <label htmlFor={`cap-name-${pack.id}`} className="field-label">
                    Capability Name (Required)
                  </label>
                  <input
                    id={`cap-name-${pack.id}`}
                    className="input"
                    required
                    placeholder="e.g., Camunda 8 Application Builder"
                    value={capName}
                    onChange={(e) => setCapName(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label htmlFor={`cap-slug-${pack.id}`} className="field-label">
                    Capability Identifier
                  </label>
                  <input
                    id={`cap-slug-${pack.id}`}
                    className="input"
                    required
                    pattern="^[a-z0-9][a-z0-9-]{1,80}$"
                    placeholder="e.g., camunda8-e2e"
                    value={capSlug}
                    onChange={(e) => setCapSlug(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label htmlFor={`cap-desc-${pack.id}`} className="field-label">
                    Description
                  </label>
                  <input
                    id={`cap-desc-${pack.id}`}
                    className="input"
                    value={capDesc}
                    onChange={(e) => setCapDesc(e.target.value)}
                  />
                </div>
                <button type="submit" className="btn btn-primary btn-sm">
                  Save Capability
                </button>
              </form>
            )}

            {pack.capabilities.length === 0 ? (
              <p className="field-help" style={{ margin: 0 }}>
                No capabilities added to this pack yet.
              </p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Capability</th>
                      <th>Identifier</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pack.capabilities.map((cap) => (
                      <tr key={cap.id}>
                        <td>
                          <strong>{cap.name}</strong>
                          {cap.description && <div className="field-help">{cap.description}</div>}
                        </td>
                        <td>
                          <code>{cap.slug}</code>
                        </td>
                        <td>
                          <span className={`status-pill ${cap.is_active ? 'status-active' : 'status-suspended'}`}>
                            {cap.is_active ? 'active' : 'inactive'}
                          </span>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={`${cap.is_active ? 'Disable' : 'Enable'} capability ${cap.name} in ${pack.name}`}
                            onClick={() => handleToggleCap(cap.id, cap.name, cap.is_active)}
                          >
                            {cap.is_active ? 'Disable' : 'Enable'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))
      )}
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
