'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';
import type { AccessCode, AccessCodeCreated, BusinessClient, TechnologyPack } from '../lib/types';
import { ConfirmDialog } from './ConfirmDialog';
import { Toast, type ToastMessage } from './Toast';

interface CodesTabProps {
  token: string;
}

export function CodesTab({ token }: CodesTabProps) {
  const [codes, setCodes] = useState<AccessCode[]>([]);
  const [clients, setClients] = useState<BusinessClient[]>([]);
  const [packs, setPacks] = useState<TechnologyPack[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const notify = (kind: 'success' | 'error', text: string) => setToast({ id: Date.now(), kind, text });

  // Guided 4-step generator state
  const [showWizard, setShowWizard] = useState(false);
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [selectedClientId, setSelectedClientId] = useState('');
  const [selectedCapIds, setSelectedCapIds] = useState<string[]>([]);
  const [maxInstallations, setMaxInstallations] = useState(1);
  const [expiresInDays, setExpiresInDays] = useState(30);
  const [generating, setGenerating] = useState(false);
  const [createdCode, setCreatedCode] = useState<AccessCodeCreated | null>(null);
  const [copied, setCopied] = useState(false);

  const [revokeTarget, setRevokeTarget] = useState<AccessCode | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [codeList, clientList, packList] = await Promise.all([
        api.listCodes(token, search, statusFilter),
        api.listClients(token, '', 'active'),
        api.listPacks(token),
      ]);
      setCodes(codeList);
      setClients(clientList);
      setPacks(packList);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load access codes.');
    } finally {
      setLoading(false);
    }
  }, [token, search, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (clients.length > 0 && !clients.some((c) => c.id === selectedClientId)) {
      setSelectedClientId(clients[0].id);
    }
  }, [clients, selectedClientId]);

  const startWizard = () => {
    setShowWizard(true);
    setStep(1);
    setSelectedClientId(clients[0]?.id || '');
    setSelectedCapIds([]);
    setMaxInstallations(1);
    setExpiresInDays(30);
    setCreatedCode(null);
    setCopied(false);
    setError('');
    setToast(null);
  };

  const toggleCapability = (capId: string) => {
    setSelectedCapIds((prev) =>
      prev.includes(capId) ? prev.filter((id) => id !== capId) : [...prev, capId],
    );
  };

  const handleGenerate = async () => {
    setGenerating(true);
    setError('');
    try {
      const result = await api.createCode(token, {
        client_id: selectedClientId,
        capability_ids: selectedCapIds,
        max_installations: maxInstallations,
        expires_in_days: expiresInDays,
      });
      setCreatedCode(result);
      setShowWizard(false);
      notify('success', `Access code ${result.record.code_prefix}… generated.`);
      await load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to generate access code.';
      setError(msg);
      notify('error', msg);
    } finally {
      setGenerating(false);
    }
  };

  const copyCode = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      notify('success', 'Access code copied to clipboard.');
    } catch {
      setError('Could not copy automatically. Please select and copy the code manually.');
    }
  };

  const handleRevoke = async (code: AccessCode, reason: string) => {
    await api.revokeCode(token, code.id, reason);
    notify('success', `Access code ${code.code_prefix}… has been revoked.`);
    setRevokeTarget(null);
    await load();
  };

  const selectedClient = clients.find((c) => c.id === selectedClientId);
  const allActiveCaps = packs
    .filter((p) => p.is_active)
    .flatMap((p) => p.capabilities.filter((c) => c.is_active).map((c) => ({ ...c, packName: p.name })));
  const selectedCaps = allActiveCaps.filter((c) => selectedCapIds.includes(c.id));

  return (
    <div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      {createdCode && (
        <div className="code-reveal" role="status" aria-live="polite">
          <h3 className="card-title">New Access Code Generated</h3>
          <p style={{ margin: '6px 0', color: 'var(--ink-secondary)' }}>{createdCode.notice}</p>
          <div className="code-mono">{createdCode.code}</div>
          <div className="toolbar" style={{ marginBottom: 0 }}>
            <button type="button" className="btn btn-primary" onClick={() => copyCode(createdCode.code)}>
              {copied ? 'Copied to Clipboard' : 'Copy Access Code'}
            </button>
            <button type="button" className="btn" onClick={() => setCreatedCode(null)}>
              Done
            </button>
          </div>
        </div>
      )}

      {showWizard && (
        <div className="card" style={{ marginTop: createdCode ? 20 : 0 }}>
          <div className="card-header">
            <h3 className="card-title">Generate Access Code</h3>
            <button type="button" className="btn btn-sm" onClick={() => setShowWizard(false)}>
              Cancel
            </button>
          </div>

          <div className="stepper" aria-label="Code generation steps">
            <div className="step-item" data-active={step === 1}>1. Select Client</div>
            <div className="step-item" data-active={step === 2}>2. Select Capabilities</div>
            <div className="step-item" data-active={step === 3}>3. Installations &amp; Expiry</div>
            <div className="step-item" data-active={step === 4}>4. Review &amp; Generate</div>
          </div>

          {step === 1 && (
            <div>
              <div className="field-group">
                <label htmlFor="wizard-client" className="field-label">
                  Which Business Client is this code for?
                </label>
                {clients.length === 0 ? (
                  <p className="alert alert-error">
                    No active business clients exist. Please add a business client first.
                  </p>
                ) : (
                  <select
                    id="wizard-client"
                    className="select"
                    value={selectedClientId}
                    onChange={(e) => setSelectedClientId(e.target.value)}
                  >
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name} {c.contact_email ? `(${c.contact_email})` : ''}
                      </option>
                    ))}
                  </select>
                )}
              </div>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!selectedClientId}
                onClick={() => setStep(2)}
              >
                Next: Select Capabilities
              </button>
            </div>
          )}

          {step === 2 && (
            <div>
              <p className="field-label" style={{ marginTop: 0 }}>
                Select the purchased capabilities this client may activate:
              </p>
              {packs
                .filter((p) => p.is_active)
                .map((pack) => (
                  <fieldset
                    key={pack.id}
                    style={{
                      border: '1px solid var(--border)',
                      borderRadius: 6,
                      padding: 16,
                      marginBottom: 16,
                    }}
                  >
                    <legend style={{ fontWeight: 700, padding: '0 6px' }}>{pack.name}</legend>
                    {pack.capabilities
                      .filter((c) => c.is_active)
                      .map((cap) => (
                        <label
                          key={cap.id}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 12,
                            minHeight: 44,
                            cursor: 'pointer',
                          }}
                        >
                          <input
                            type="checkbox"
                            style={{ width: 20, height: 20 }}
                            checked={selectedCapIds.includes(cap.id)}
                            onChange={() => toggleCapability(cap.id)}
                          />
                          <span>
                            <strong>{cap.name}</strong>
                            {cap.description ? ` — ${cap.description}` : ''}
                          </span>
                        </label>
                      ))}
                  </fieldset>
                ))}
              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button type="button" className="btn" onClick={() => setStep(1)}>
                  Back
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={selectedCapIds.length === 0}
                  onClick={() => setStep(3)}
                >
                  Next: Configure Installations
                </button>
              </div>
            </div>
          )}

          {step === 3 && (
            <div>
              <div className="field-group">
                <label htmlFor="wizard-max-inst" className="field-label">
                  Permitted Installations (Machines)
                </label>
                <input
                  id="wizard-max-inst"
                  className="input"
                  type="number"
                  min={1}
                  max={1000}
                  value={maxInstallations}
                  onChange={(e) => setMaxInstallations(Math.max(1, Number(e.target.value) || 1))}
                />
                <span className="field-help">
                  Set to 1 for a strict single-use activation code, or higher for multiple servers.
                </span>
              </div>

              <div className="field-group">
                <label htmlFor="wizard-days" className="field-label">
                  Valid For (Days)
                </label>
                <input
                  id="wizard-days"
                  className="input"
                  type="number"
                  min={1}
                  max={1095}
                  value={expiresInDays}
                  onChange={(e) => setExpiresInDays(Math.max(1, Number(e.target.value) || 30))}
                />
              </div>

              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button type="button" className="btn" onClick={() => setStep(2)}>
                  Back
                </button>
                <button type="button" className="btn btn-primary" onClick={() => setStep(4)}>
                  Next: Review Details
                </button>
              </div>
            </div>
          )}

          {step === 4 && (
            <div>
              <h4 className="card-title" style={{ marginBottom: 12 }}>
                Review Before Generating
              </h4>
              <div className="table-wrap" style={{ marginBottom: 16 }}>
                <table>
                  <tbody>
                    <tr>
                      <th>Business Client</th>
                      <td>{selectedClient?.name || '—'}</td>
                    </tr>
                    <tr>
                      <th>Purchased Capabilities</th>
                      <td>
                        {selectedCaps.map((c) => `${c.packName}: ${c.name}`).join(', ')}
                      </td>
                    </tr>
                    <tr>
                      <th>Permitted Installations</th>
                      <td>{maxInstallations}</td>
                    </tr>
                    <tr>
                      <th>Validity Period</th>
                      <td>{expiresInDays} days from today</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button type="button" className="btn" onClick={() => setStep(3)} disabled={generating}>
                  Back
                </button>
                <button type="button" className="btn btn-primary" onClick={handleGenerate} disabled={generating}>
                  {generating ? 'Generating...' : 'Generate Access Code'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-header">
          <h3 className="card-title">Access Codes</h3>
          <button type="button" className="btn btn-primary" onClick={startWizard}>
            Generate Access Code
          </button>
        </div>

        <div className="toolbar">
          <div className="toolbar-search">
            <label htmlFor="codes-search" className="skip-link">
              Search access codes
            </label>
            <input
              id="codes-search"
              className="input"
              type="search"
              placeholder="Search by client name or code prefix..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            aria-label="Filter by code status"
            className="select"
            style={{ width: 180 }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All Statuses</option>
            <option value="active">Active</option>
            <option value="exhausted">Exhausted</option>
            <option value="expired">Expired</option>
            <option value="revoked">Revoked</option>
          </select>
        </div>

        {loading ? (
          <p>Loading access codes...</p>
        ) : codes.length === 0 ? (
          <p style={{ color: 'var(--ink-secondary)', margin: 0 }}>
            No access codes found. Click &quot;Generate Access Code&quot; to issue one.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code Prefix</th>
                  <th>Business Client</th>
                  <th>Capabilities</th>
                  <th>Installations</th>
                  <th>Status</th>
                  <th>Expires</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {codes.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <code>{c.code_prefix}…</code>
                    </td>
                    <td>{c.client_name}</td>
                    <td>{c.capabilities.map((cap) => cap.name).join(', ')}</td>
                    <td>
                      {c.used_installations} / {c.max_installations}
                    </td>
                    <td>
                      <span className={`status-pill status-${c.status}`}>{c.status}</span>
                    </td>
                    <td>{new Date(c.expires_at).toLocaleDateString()}</td>
                    <td>
                      {c.status !== 'revoked' ? (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={() => setRevokeTarget(c)}
                        >
                          Revoke
                        </button>
                      ) : (
                        <span className="field-help">{c.revoked_reason || 'Revoked'}</span>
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
        title="Revoke Access Code"
        message={`Revoking code ${revokeTarget?.code_prefix}… for "${revokeTarget?.client_name}" immediately prevents any new activations with this code.`}
        confirmLabel="Revoke Access Code"
        requireReason
        onConfirm={(reason) => (revokeTarget ? handleRevoke(revokeTarget, reason) : undefined)}
        onCancel={() => setRevokeTarget(null)}
      />
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
