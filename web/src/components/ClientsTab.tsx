'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { BusinessClient } from '../lib/types';
import { ConfirmDialog } from './ConfirmDialog';
import { Toast, type ToastMessage } from './Toast';

interface ClientsTabProps {
  token: string;
}

export function ClientsTab({ token }: ClientsTabProps) {
  const [clients, setClients] = useState<BusinessClient[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const notify = (kind: 'success' | 'error', text: string) => setToast({ id: Date.now(), kind, text });

  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<BusinessClient | null>(null);
  const [name, setName] = useState('');
  const [contactName, setContactName] = useState('');
  const [contactEmail, setContactEmail] = useState('');
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const [confirmClient, setConfirmClient] = useState<BusinessClient | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setClients(await api.listClients(token, search, statusFilter));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load business clients.');
    } finally {
      setLoading(false);
    }
  }, [token, search, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const openNew = () => {
    setEditing(null);
    setName('');
    setContactName('');
    setContactEmail('');
    setNotes('');
    setShowForm(true);
    setToast(null);
    setError('');
  };

  const openEdit = (c: BusinessClient) => {
    setEditing(c);
    setName(c.name);
    setContactName(c.contact_name);
    setContactEmail(c.contact_email);
    setNotes(c.notes);
    setShowForm(true);
    setToast(null);
    setError('');
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Organization name is required.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      if (editing) {
        await api.updateClient(token, editing.id, {
          name: name.trim(),
          contact_name: contactName.trim(),
          contact_email: contactEmail.trim(),
          notes: notes.trim(),
        });
        notify('success', `Updated "${name.trim()}".`);
      } else {
        await api.createClient(token, {
          name: name.trim(),
          contact_name: contactName.trim(),
          contact_email: contactEmail.trim(),
          notes: notes.trim(),
        });
        notify('success', `Added "${name.trim()}".`);
      }
      setShowForm(false);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to save business client.';
      setError(msg);
      notify('error', msg);
    } finally {
      setSaving(false);
    }
  };

  const toggleStatus = async (c: BusinessClient) => {
    const next = c.status === 'active' ? 'suspended' : 'active';
    await api.updateClient(token, c.id, { status: next });
    notify('success', `${c.name} is now ${next}.`);
    setConfirmClient(null);
    await load();
  };

  return (
    <div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      {showForm && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">{editing ? `Edit ${editing.name}` : 'Add Business Client'}</h3>
          </div>
          <form onSubmit={handleSave}>
            <div className="field-group">
              <label htmlFor="client-name" className="field-label">
                Organization Name (Required)
              </label>
              <input
                id="client-name"
                className="input"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label htmlFor="client-contact-name" className="field-label">
                Primary Contact Name
              </label>
              <input
                id="client-contact-name"
                className="input"
                type="text"
                value={contactName}
                onChange={(e) => setContactName(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label htmlFor="client-contact-email" className="field-label">
                Primary Contact Email
              </label>
              <input
                id="client-contact-email"
                className="input"
                type="email"
                value={contactEmail}
                onChange={(e) => setContactEmail(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label htmlFor="client-notes" className="field-label">
                Notes
              </label>
              <textarea
                id="client-notes"
                className="textarea"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>

            <div className="toolbar" style={{ marginBottom: 0 }}>
              <button type="submit" className="btn btn-primary" disabled={saving}>
                {saving ? 'Saving...' : editing ? 'Save Changes' : 'Create Client'}
              </button>
              <button type="button" className="btn" onClick={() => setShowForm(false)} disabled={saving}>
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Business Clients</h3>
          <button type="button" className="btn btn-primary" onClick={openNew}>
            Add Business Client
          </button>
        </div>

        <div className="toolbar">
          <div className="toolbar-search">
            <label htmlFor="clients-search" className="skip-link">
              Search business clients
            </label>
            <input
              id="clients-search"
              className="input"
              type="search"
              placeholder="Search by organization or contact..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            aria-label="Filter by client status"
            className="select"
            style={{ width: 180 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="active">Active</option>
            <option value="suspended">Suspended</option>
          </select>
        </div>

        {loading ? (
          <p role="status">Loading business clients...</p>
        ) : clients.length === 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
            <p style={{ color: 'var(--ink-secondary)', margin: 0 }}>
              {search || statusFilter
                ? 'No business clients match the current filter.'
                : 'No business clients exist yet. Click "Add Business Client" to create one.'}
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
          <div className="table-wrap" role="region" aria-label="Business clients list">
            <table>
              <thead>
                <tr>
                  <th>Organization</th>
                  <th>Contact</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {clients.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <strong>{c.name}</strong>
                      {c.notes && <div className="field-help">{c.notes}</div>}
                    </td>
                    <td>
                      <div>{c.contact_name || '—'}</div>
                      <div className="field-help">{c.contact_email || ''}</div>
                    </td>
                    <td>
                      <span className={`status-pill status-${c.status}`}>{c.status}</span>
                    </td>
                    <td title={c.created_at}>{new Date(c.created_at).toLocaleDateString()}</td>
                    <td>
                      <div className="toolbar" style={{ marginBottom: 0 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          aria-label={`Edit client ${c.name}`}
                          onClick={() => openEdit(c)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className={`btn btn-sm ${c.status === 'active' ? 'btn-danger' : ''}`}
                          aria-label={`${c.status === 'active' ? 'Suspend' : 'Reactivate'} client ${c.name}`}
                          onClick={() => setConfirmClient(c)}
                        >
                          {c.status === 'active' ? 'Suspend' : 'Reactivate'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmClient !== null}
        title={confirmClient?.status === 'active' ? 'Suspend Business Client' : 'Reactivate Business Client'}
        message={
          confirmClient?.status === 'active'
            ? `Suspending "${confirmClient.name}" prevents new access codes and blocks unused activations for this client.`
            : `Reactivating "${confirmClient?.name}" allows issuing and activating codes for this client again.`
        }
        confirmLabel={confirmClient?.status === 'active' ? 'Suspend Client' : 'Reactivate Client'}
        onConfirm={() => (confirmClient ? toggleStatus(confirmClient) : undefined)}
        onCancel={() => setConfirmClient(null)}
      />
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
