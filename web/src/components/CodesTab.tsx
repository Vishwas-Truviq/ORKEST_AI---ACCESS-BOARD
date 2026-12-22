'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../lib/api';
import type { AccessCode, AccessCodeCreated, BusinessClient, DistributionOption, DistributionOptions, Installation, TechnologyPack, ReleaseBuildStatus, ReleaseProfile } from '../lib/types';
import {
  LICENSE_LENGTHS, expiryFromDays, formatUtcDate, licenseLabel, orderFingerprint, parseDays, parseInstallations, setupEmail, supportReference,
} from '../lib/issuance';
import { useHoldSession } from '../lib/idle';
import { ConfirmDialog } from './ConfirmDialog';
import { Toast, type ToastMessage } from './Toast';

const BUILD_POLL_MS = 5000;
/** A build goes on when the console cannot ask about it for a moment, so one failed check does not end the wait. */
const BUILD_POLL_MAX_FAILURES = 12;
/** The build server sleeps when nobody uses it. Waking up takes a minute or, at worst, about twenty. */
const WAKE_RETRY_MS = 5000;
const WAKE_LIMIT_MS = 25 * 60_000;
type Choices = { auth: string; memory: string; secrets: string; deployment: string };
const firstAvailable = (list?: DistributionOption[]) => list?.find((o) => o.available)?.id ?? '';
const labelOf = (list: DistributionOption[] | undefined, id: string) => list?.find((o) => o.id === id)?.label ?? id;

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
  const [maxInstallationsDraft, setMaxInstallationsDraft] = useState('1');
  const [expiresInDaysDraft, setExpiresInDaysDraft] = useState('30');
  const [maxInstallationsError, setMaxInstallationsError] = useState<string | null>(null);
  const [expiresInDaysError, setExpiresInDaysError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [checkingRelease, setCheckingRelease] = useState(false);
  const [catalogConfigured, setCatalogConfigured] = useState(false);
  const [releaseProfiles, setReleaseProfiles] = useState<ReleaseProfile[]>([]);
  const [releaseProfile, setReleaseProfile] = useState('default');
  const [missingRelease, setMissingRelease] = useState(false);
  const [buildingRelease, setBuildingRelease] = useState(false);
  const [buildStatus, setBuildStatus] = useState<ReleaseBuildStatus | null>(null);
  const [buildNote, setBuildNote] = useState('');
  const [options, setOptions] = useState<DistributionOptions | null>(null);
  const [waking, setWaking] = useState(false);
  const [choices, setChoices] = useState<Choices>({ auth: '', memory: '', secrets: '', deployment: '' });
  const [licenseDays, setLicenseDays] = useState(365);
  const [requestId, setRequestId] = useState('');
  const [createdCode, setCreatedCode] = useState<AccessCodeCreated | null>(null);
  const [copied, setCopied] = useState(false);
  const [emailCopied, setEmailCopied] = useState(false);
  useHoldSession(buildingRelease || generating || createdCode !== null || (showWizard && waking));
  const buildPollRef = useRef<number | null>(null);
  // Snapshot of the order the one-time code belongs to, so it stays correct while a new wizard is edited.
  const [createdContext, setCreatedContext] = useState<{
    clientName: string; capabilities: string[]; setup: string; license: string; cliUrl: string | null; seats: number; expires: string; requestId: string;
  } | null>(null);
  const [affected, setAffected] = useState<{ loading: boolean; items: Installation[]; error: string }>({
    loading: false, items: [], error: '',
  });

  const [revokeTarget, setRevokeTarget] = useState<AccessCode | null>(null);

  // Generation counter + abort guard to discard stale async preview/issuance updates.
  const wizardGenRef = useRef(0);
  const previewSeqRef = useRef(0);
  const previewAbortRef = useRef<AbortController | null>(null);
  const maxInstInputRef = useRef<HTMLInputElement | null>(null);
  const daysInputRef = useRef<HTMLInputElement | null>(null);
  const openBtnRef = useRef<HTMLButtonElement | null>(null);
  const revealRef = useRef<HTMLDivElement | null>(null);
  const inflightRef = useRef(false);
  const requestFingerprintRef = useRef('');
  const selectionRef = useRef({ client: '', caps: '' });

  const cancelPendingPreview = useCallback(() => {
    previewSeqRef.current += 1;
    if (previewAbortRef.current) {
      previewAbortRef.current.abort();
      previewAbortRef.current = null;
    }
    setCheckingRelease(false);
  }, []);

  const stopBuildPoll = useCallback(() => {
    if (buildPollRef.current !== null) {
      window.clearTimeout(buildPollRef.current);
      buildPollRef.current = null;
    }
  }, []);

  const resetReleaseSelection = useCallback(() => {
    cancelPendingPreview();
    stopBuildPoll();
    setCatalogConfigured(false);
    setReleaseProfiles([]);
    setReleaseProfile('default');
    setMissingRelease(false);
    setBuildingRelease(false);
    setBuildStatus(null);
    setBuildNote('');
  }, [cancelPendingPreview, stopBuildPoll]);

  const loadOptions = useCallback(async () => {
    const gen = wizardGenRef.current;
    const started = Date.now();
    setOptions(null);
    setWaking(true);
    try {
      while (!(await api.distributionAwake(token).then((r) => r.awake, () => false))) {
        if (wizardGenRef.current !== gen) return;
        if (Date.now() - started > WAKE_LIMIT_MS) throw new Error('The build server did not wake up. Check InstaBox, then press "Load again".');
        await new Promise((resolve) => window.setTimeout(resolve, WAKE_RETRY_MS));
        if (wizardGenRef.current !== gen) return;
      }
      const next = await api.distributionOptions(token);
      if (wizardGenRef.current !== gen) return;
      setOptions(next);
      setChoices({
        auth: firstAvailable(next.auth), memory: firstAvailable(next.memory),
        secrets: firstAvailable(next.secrets), deployment: firstAvailable(next.deployment),
      });
    } catch (err) {
      if (wizardGenRef.current !== gen) return;
      setError(err instanceof Error ? err.message : 'Unable to load the installation options.');
    } finally {
      if (wizardGenRef.current === gen) setWaking(false);
    }
  }, [token]);

  useEffect(() => {
    return () => {
      wizardGenRef.current += 1;
      previewAbortRef.current?.abort();
      stopBuildPoll();
    };
  }, [stopBuildPoll]);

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

  useEffect(() => {
    selectionRef.current = { client: selectedClientId, caps: [...selectedCapIds].sort().join(',') };
  }, [selectedClientId, selectedCapIds]);


  useEffect(() => {
    if (!revokeTarget) {
      setAffected({ loading: false, items: [], error: '' });
      return;
    }
    let cancelled = false;
    setAffected({ loading: true, items: [], error: '' });
    api
      .listInstallations(token, '', '', revokeTarget.client_id)
      .then((list) => {
        if (cancelled) return;
        setAffected({
          loading: false,
          items: list.filter((i) => i.code_id === revokeTarget.id && i.status === 'active'),
          error: '',
        });
      })
      .catch((err) => {
        if (cancelled) return;
        setAffected({
          loading: false,
          items: [],
          error: err instanceof Error ? err.message : 'Unable to load affected installations.',
        });
      });
    return () => {
      cancelled = true;
    };
  }, [revokeTarget, token]);

  const closeWizard = () => {
    if (generating) return;
    wizardGenRef.current += 1;
    resetReleaseSelection();
    setShowWizard(false);
    setError('');
    window.setTimeout(() => openBtnRef.current?.focus(), 0);
  };

  const startWizard = () => {
    if (generating) return;
    wizardGenRef.current += 1;
    resetReleaseSelection();
    void loadOptions();
    setLicenseDays(365);
    setRequestId(crypto.randomUUID());
    requestFingerprintRef.current = '';
    setShowWizard(true);
    setStep(1);
    setSelectedClientId(clients[0]?.id || '');
    setSelectedCapIds([]);
    setMaxInstallationsDraft('1');
    setExpiresInDaysDraft('30');
    setMaxInstallationsError(null);
    setExpiresInDaysError(null);
    setError('');
    setToast(null);
  };

  const handleClientChange = (nextClientId: string) => {
    setSelectedClientId(nextClientId);
    resetReleaseSelection();
    setError('');
  };

  const changeChoice = (kind: keyof Choices, value: string) => {
    resetReleaseSelection();
    setError('');
    setChoices((prev) => ({ ...prev, [kind]: value }));
  };

  const toggleCapability = (capId: string) => {
    resetReleaseSelection();
    setError('');
    setSelectedCapIds((prev) =>
      prev.includes(capId) ? prev.filter((id) => id !== capId) : [...prev, capId],
    );
  };

  const checkRelease = async () => {
    if (selectedCapIds.length === 0) return;
    cancelPendingPreview();
    const gen = wizardGenRef.current;
    const seq = previewSeqRef.current;
    const clientSnapshot = selectedClientId;
    const capsSnapshot = [...selectedCapIds].sort();
    const capsKey = capsSnapshot.join(',');
    const controller = new AbortController();
    previewAbortRef.current = controller;
    setCheckingRelease(true);
    setError('');
    try {
      const catalog = await api.releaseProfiles(
        token,
        { client_id: clientSnapshot, capability_ids: capsSnapshot },
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        wizardGenRef.current !== gen ||
        previewSeqRef.current !== seq ||
        clientSnapshot !== selectionRef.current.client ||
        capsKey !== selectionRef.current.caps
      ) {
        return;
      }
      setCatalogConfigured(catalog.configured);
      setReleaseProfiles(catalog.profiles);
      const match = catalog.profiles.find((r) =>
        r.providers.auth === choices.auth && r.providers.memory === choices.memory && r.providers.secrets === choices.secrets &&
        (r.deploymentModel ?? 'local-docker') === choices.deployment);
      setReleaseProfile(match?.profile ?? 'default');
      if (catalog.configured && !match) {
        setMissingRelease(true);
        setError('');
        return;
      }
      setMissingRelease(false);
      setStep(3);
    } catch (err) {
      if (controller.signal.aborted || wizardGenRef.current !== gen || previewSeqRef.current !== seq) {
        return;
      }
      setError(err instanceof Error ? err.message : 'Unable to check release availability.');
    } finally {
      if (wizardGenRef.current === gen && previewSeqRef.current === seq) {
        previewAbortRef.current = null;
        setCheckingRelease(false);
      }
    }
  };

  const validateLimits = (): { maxInstallations: number; expiresInDays: number } | null => {
    const instResult = parseInstallations(maxInstallationsDraft);
    const daysResult = parseDays(expiresInDaysDraft);
    setMaxInstallationsError(instResult.error);
    setExpiresInDaysError(daysResult.error);
    if (instResult.value === null) {
      maxInstInputRef.current?.focus();
      return null;
    }
    if (daysResult.value === null) {
      daysInputRef.current?.focus();
      return null;
    }
    return { maxInstallations: instResult.value, expiresInDays: daysResult.value };
  };

  const requestIdFor = (valid: { maxInstallations: number; expiresInDays: number }): string => {
    const fingerprint = orderFingerprint({
      clientId: selectedClientId,
      capabilityIds: selectedCapIds,
      profile: releaseProfile,
      installations: valid.maxInstallations,
      days: valid.expiresInDays,
      licenseDays,
      deployment: choices.deployment,
    });
    if (requestFingerprintRef.current === fingerprint && requestId) return requestId;
    const fresh = crypto.randomUUID();
    requestFingerprintRef.current = fingerprint;
    setRequestId(fresh);
    return fresh;
  };

  const handleProceedToReview = () => {
    setError('');
    if (catalogConfigured && !releaseProfiles.some((r) => r.profile === releaseProfile)) {
      setError('The images for this client are not ready. Go back and build them first.');
      return;
    }
    const valid = validateLimits();
    if (!valid) return;
    requestIdFor(valid);
    setStep(4);
  };

  const handleGenerate = async () => {
    if (inflightRef.current) return;
    const valid = validateLimits();
    if (!valid) {
      setStep(3);
      return;
    }
    inflightRef.current = true;
    const gen = wizardGenRef.current;
    const orderRequestId = requestIdFor(valid);
    const context = {
      clientName: selectedClient?.name || '—',
      capabilities: selectedCaps.map((c) => `${c.packName}: ${c.name}`),
      setup: options?.configured
        ? `${labelOf(options.auth, choices.auth)}, ${labelOf(options.memory, choices.memory)}, ${labelOf(options.secrets, choices.secrets)}, ${labelOf(options.deployment, choices.deployment)}`
        : 'not connected to the image server',
      license: licenseLabel(licenseDays),
      cliUrl: options?.cli_download_url ?? null,
      seats: valid.maxInstallations,
      expires: expiryFromDays(valid.expiresInDays),
      requestId: orderRequestId,
    };
    setGenerating(true);
    setError('');
    try {
      const result = await api.createCode(token, {
        client_id: selectedClientId,
        capability_ids: selectedCapIds,
        max_installations: valid.maxInstallations,
        expires_in_days: valid.expiresInDays,
        license_days: licenseDays,
        deployment_model: choices.deployment || 'local-docker',
        release_profile: releaseProfile,
        request_id: orderRequestId,
      });
      if (wizardGenRef.current !== gen) return;
      setCreatedCode(result);
      setCreatedContext({ ...context, expires: formatUtcDate(result.record.expires_at ?? context.expires) });
      setCopied(false);
      setShowWizard(false);
      notify('success', `Access code issued for ${context.clientName}. Copy it from the panel above the list; it is shown once.`);
      window.setTimeout(() => revealRef.current?.focus(), 0);
      await load();
    } catch (err) {
      if (wizardGenRef.current !== gen) return;
      const msg = err instanceof Error ? err.message : 'Unable to generate access code.';
      setError(
        `${msg} Your order is unchanged. Retrying is safe: order reference ${supportReference(orderRequestId)} prevents a duplicate code. Quote this reference to support if it keeps failing.`,
      );
    } finally {
      inflightRef.current = false;
      if (wizardGenRef.current === gen) {
        setGenerating(false);
      }
    }
  };

  const buildReady = async () => {
    stopBuildPoll();
    setBuildingRelease(false);
    setBuildNote('');
    setMissingRelease(false);
    notify('success', 'The images are ready. Continuing.');
    await checkRelease();
  };

  const buildFailed = (message: string) => {
    stopBuildPoll();
    setBuildingRelease(false);
    setBuildNote('');
    setError(message);
  };

  const pollBuild = (id: string, gen: number, failures = 0) => {
    stopBuildPoll();
    const timer = window.setTimeout(async () => {
      // Any change of the order, or closing the wizard, stops the poll; an answer that arrives after that is dropped.
      const current = () => wizardGenRef.current === gen && buildPollRef.current === timer;
      try {
        const next = await api.getBuildStatus(token, id);
        if (!current()) return;
        setBuildStatus(next);
        setBuildNote('');
        if (next.state === 'ready') await buildReady();
        else if (next.state === 'failed') buildFailed(next.error || 'The build failed.');
        else pollBuild(id, gen);
      } catch (err) {
        if (!current()) return;
        const message = err instanceof Error ? err.message : 'Unable to check the build.';
        if ((err as { status?: number }).status === 404) buildFailed(message);
        else if (failures + 1 >= BUILD_POLL_MAX_FAILURES) {
          buildFailed(`${message} The build may still be running. Press the build button to look again; it does not start a second one.`);
        } else {
          setBuildNote('The server did not answer just now. Trying again…');
          pollBuild(id, gen, failures + 1);
        }
      }
    }, BUILD_POLL_MS);
    buildPollRef.current = timer;
  };

  const handleBuildRelease = async (rebuild = false) => {
    if (selectedCapIds.length === 0 || buildingRelease) return;
    stopBuildPoll();
    const gen = wizardGenRef.current;
    const seq = previewSeqRef.current;
    setBuildingRelease(true);
    setBuildStatus(null);
    setError('');
    try {
      const { deployment, ...providers } = choices;
      const initial = await api.startBuild(token, {
        client_id: selectedClientId, capability_ids: [...selectedCapIds].sort(), providers, deployment_model: deployment, rebuild,
      });
      if (wizardGenRef.current !== gen || previewSeqRef.current !== seq) return;
      setBuildStatus(initial);
      if (initial.state === 'ready') await buildReady();
      else if (initial.state === 'failed' || !initial.id) buildFailed(initial.error || 'The build failed.');
      else pollBuild(initial.id, gen);
    } catch (err) {
      if (wizardGenRef.current !== gen || previewSeqRef.current !== seq) return;
      buildFailed(err instanceof Error ? err.message : 'Unable to start the build.');
    }
  };

  const copyClientEmail = async (code: string) => {
    if (!createdContext) return;
    const text = setupEmail({
      client: createdContext.clientName, capabilities: createdContext.capabilities, code,
      useBy: createdContext.expires, license: createdContext.license, cliUrl: createdContext.cliUrl,
    });
    try {
      await navigator.clipboard.writeText(text);
      setEmailCopied(true);
      setError('');
    } catch {
      setEmailCopied(false);
      setError('Could not copy setup email automatically.');
    }
  };

  const copyCode = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setError('');
    } catch {
      setCopied(false);
      setError('Could not copy automatically. Select the code above and copy it manually before pressing Done.');
    }
  };

  const handleRevoke = async (code: AccessCode, reason: string) => {
    await api.revokeCode(token, code.id, reason);
    notify('success', `Access code ${code.code_prefix}… was revoked. New activations are blocked.`);
    setRevokeTarget(null);
    await load();
  };

  const selectedClient = clients.find((c) => c.id === selectedClientId);
  const allActiveCaps = packs
    .filter((p) => p.is_active)
    .flatMap((p) => p.capabilities.filter((c) => c.is_active).map((c) => ({ ...c, packName: p.name })));
  const selectedCaps = allActiveCaps.filter((c) => selectedCapIds.includes(c.id));
  const selectedRelease = releaseProfiles.find((release) => release.profile === releaseProfile);
  const parsedMaxInst = parseInstallations(maxInstallationsDraft);
  const parsedDays = parseDays(expiresInDaysDraft);

  return (
    <div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      {createdCode && (
        <div className="code-reveal" ref={revealRef} tabIndex={-1}>
          <h3 className="card-title" role="status">New Access Code Generated</h3>
          <p style={{ margin: '6px 0', color: 'var(--ink-secondary)' }}>
            {createdCode.notice} If this code is lost before saving, revoke prefix{' '}
            <code>{createdCode.record.code_prefix}…</code> and issue a replacement.
          </p>
          {createdContext && (
            <ul className="field-help" style={{ margin: '6px 0', paddingLeft: 18 }}>
              <li>Client: {createdContext.clientName}</li>
              <li>Purchased: {createdContext.capabilities.join(', ')}</li>
              <li>Setup: {createdContext.setup}</li>
              <li>License: {createdContext.license}, from the day of installation</li>
              <li>Permitted installations: {createdContext.seats}</li>
              <li>Code must be used by: {createdContext.expires}</li>
              {!createdContext.cliUrl && (
                <li>The Orkest command package is not on the download server. Send the client the orkest-cli.tgz file with the setup email.</li>
              )}
              <li>Order reference: <code>{createdContext.requestId}</code></li>
            </ul>
          )}
          <div className="code-mono">{createdCode.code}</div>
          <div className="toolbar" style={{ marginBottom: 0 }}>
            <button type="button" className="btn btn-primary" onClick={() => copyCode(createdCode.code)}>
              {copied ? 'Copied to Clipboard' : 'Copy Access Code'}
            </button>
            <button type="button" className="btn" onClick={() => copyClientEmail(createdCode.code)}>
              {emailCopied ? 'Copied Setup Email' : 'Copy Client Setup Email'}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => {
                setCreatedCode(null);
                setCreatedContext(null);
                setCopied(false);
                setEmailCopied(false);
                window.setTimeout(() => openBtnRef.current?.focus(), 0);
              }}
            >
              Done
            </button>
          </div>
        </div>
      )}

      {showWizard && (
        <div className="card" style={{ marginTop: createdCode ? 20 : 0 }}>
          <div className="card-header">
            <h3 className="card-title">Generate Access Code</h3>
            <button type="button" className="btn btn-sm" onClick={closeWizard} disabled={generating}>
              Cancel
            </button>
          </div>

          {generating && (
            <p className="field-help" role="status" style={{ marginBottom: 12 }}>
              Issuing access code for order <code>{requestId.slice(0, 8)}…</code>. Please wait before closing this
              wizard.
            </p>
          )}

          <div className="stepper" aria-label="Code generation steps">
            <div className="step-item" data-active={step === 1}>1. Select Client</div>
            <div className="step-item" data-active={step === 2}>2. Select Capabilities</div>
            <div className="step-item" data-active={step === 3}>3. Installations &amp; License</div>
            <div className="step-item" data-active={step === 4}>4. Review &amp; Issue</div>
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
                    onChange={(e) => handleClientChange(e.target.value)}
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
              {!options && waking && <p role="status">The build server is waking up. This can take a few minutes; you can leave this page open.</p>}
              {!options && !waking && (
                <p role="status">
                  The installation options are not loaded.{' '}
                  <button type="button" className="btn btn-sm" onClick={() => { setError(''); void loadOptions(); }}>
                    Load again
                  </button>
                </p>
              )}
              {options?.configured && (
                <fieldset style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 16, marginBottom: 16 }}>
                  <legend style={{ fontWeight: 700, padding: '0 6px' }}>How it is installed</legend>
                  {([
                    ['auth', 'Sign-in', options.auth],
                    ['memory', 'Project memory', options.memory],
                    ['secrets', 'Secret store', options.secrets],
                    ['deployment', 'Where it runs', options.deployment],
                  ] as const).map(([kind, label, list]) => (
                    <div className="field-group" key={kind}>
                      <label className="field-label" htmlFor={`wizard-${kind}`}>
                        {label}
                      </label>
                      <select
                        id={`wizard-${kind}`}
                        className="select"
                        value={choices[kind]}
                        onChange={(e) => changeChoice(kind, e.target.value)}
                      >
                        {(list ?? []).map((o) => (
                          <option key={o.id} value={o.id} disabled={!o.available}>
                            {o.label}
                            {o.available ? '' : ' (not available yet)'}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </fieldset>
              )}
              {missingRelease && (
                <div
                  role="status"
                  style={{
                    border: '1px solid var(--border)',
                    borderRadius: 6,
                    padding: 16,
                    marginBottom: 16,
                  }}
                >
                  <p style={{ margin: '0 0 8px', fontWeight: 600 }}>
                    No verified release: this client&apos;s images are not built yet.
                  </p>
                  {buildingRelease ? (
                    <p className="field-help" style={{ margin: 0 }}>
                      Building the images for {selectedClient?.name}. Now: <strong>{buildStatus?.phase || 'starting'}</strong>.{' '}
                      You can close this window: the build goes on, and the same choices show it again.
                      {buildNote && (
                        <>
                          <br />
                          {buildNote}
                        </>
                      )}
                      {buildStatus?.logTail && buildStatus.logTail.length > 0 && (
                        <>
                          <br />
                          <code>{buildStatus.logTail[buildStatus.logTail.length - 1]}</code>
                        </>
                      )}
                    </p>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => void handleBuildRelease()}
                    >
                      Build This Client&apos;s Images
                    </button>
                  )}
                </div>
              )}

              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    resetReleaseSelection();
                    setStep(1);
                  }}
                >
                  Back
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={selectedCapIds.length === 0 || checkingRelease || buildingRelease || !options}
                  onClick={() => void checkRelease()}
                >
                  {checkingRelease ? 'Checking releases…' : 'Next: Configure Installations'}
                </button>
              </div>
            </div>
          )}

          {step === 3 && (
            <div>
              {catalogConfigured ? (
                <p className="field-help" role="status">
                  This client&apos;s images are ready: <code>{selectedRelease?.edition} {selectedRelease?.version}</code>.{' '}
                  {options?.builder && (
                    <button type="button" className="btn btn-sm" onClick={() => { setStep(2); setMissingRelease(true); void handleBuildRelease(true); }}>
                      Build again from the current source
                    </button>
                  )}
                </p>
              ) : (
                <p role="status">
                  Distribution is not connected. This code cannot install a signed customer release through the manager.
                </p>
              )}
              <div className="field-group">
                <label htmlFor="wizard-max-inst" className="field-label">
                  Permitted Installations (Machines)
                </label>
                <input
                  ref={maxInstInputRef}
                  id="wizard-max-inst"
                  className="input"
                  type="text"
                  inputMode="numeric"
                  value={maxInstallationsDraft}
                  aria-invalid={maxInstallationsError ? true : undefined}
                  aria-describedby={maxInstallationsError ? 'wizard-max-inst-error' : 'wizard-max-inst-help'}
                  onChange={(e) => {
                    setMaxInstallationsDraft(e.target.value);
                    if (maxInstallationsError) setMaxInstallationsError(null);
                  }}
                />
                {maxInstallationsError ? (
                  <p id="wizard-max-inst-error" className="alert alert-error" role="alert" style={{ marginTop: 6 }}>
                    {maxInstallationsError}
                  </p>
                ) : (
                  <span id="wizard-max-inst-help" className="field-help">
                    Whole number from 1 to 1,000. Use 1 for a single-machine activation code.
                  </span>
                )}
              </div>

              <div className="field-group">
                <label htmlFor="wizard-license" className="field-label">
                  License Length
                </label>
                <select
                  id="wizard-license"
                  className="select"
                  value={licenseDays}
                  onChange={(e) => setLicenseDays(Number(e.target.value))}
                >
                  {LICENSE_LENGTHS.map((l) => (
                    <option key={l.days} value={l.days}>
                      {l.label}
                    </option>
                  ))}
                </select>
                <span className="field-help">Counted for each computer from the day it is installed.</span>
              </div>

              <div className="field-group">
                <label htmlFor="wizard-days" className="field-label">
                  Access Code Valid For (Days)
                </label>
                <input
                  ref={daysInputRef}
                  id="wizard-days"
                  className="input"
                  type="text"
                  inputMode="numeric"
                  value={expiresInDaysDraft}
                  aria-invalid={expiresInDaysError ? true : undefined}
                  aria-describedby={expiresInDaysError ? 'wizard-days-error' : 'wizard-days-help'}
                  onChange={(e) => {
                    setExpiresInDaysDraft(e.target.value);
                    if (expiresInDaysError) setExpiresInDaysError(null);
                  }}
                />
                {expiresInDaysError ? (
                  <p id="wizard-days-error" className="alert alert-error" role="alert" style={{ marginTop: 6 }}>
                    {expiresInDaysError}
                  </p>
                ) : (
                  <span id="wizard-days-help" className="field-help">
                    How long the client has to install. Whole number from 1 to 1,095. This does not change the license length.
                  </span>
                )}
              </div>

              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    cancelPendingPreview();
                    setStep(2);
                  }}
                >
                  Back
                </button>
                <button type="button" className="btn btn-primary" onClick={handleProceedToReview}>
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
                      <td>{selectedCaps.map((c) => `${c.packName}: ${c.name}`).join(', ')}</td>
                    </tr>
                    {selectedRelease && (
                      <>
                        <tr>
                          <th>Release Profile</th>
                          <td>
                            {selectedRelease.edition} {selectedRelease.version} ({selectedRelease.profile})
                          </td>
                        </tr>
                        <tr>
                          <th>How it is installed</th>
                          <td>
                            Sign-in: {labelOf(options?.auth, choices.auth)}. Memory: {labelOf(options?.memory, choices.memory)}. Secret
                            store: {labelOf(options?.secrets, choices.secrets)}. Runs: {labelOf(options?.deployment, choices.deployment)}
                          </td>
                        </tr>
                        <tr>
                          <th>Included Dependencies</th>
                          <td>{selectedRelease.services.join(', ') || '—'}</td>
                        </tr>
                      </>
                    )}
                    <tr>
                      <th>Permitted Installations</th>
                      <td>{parsedMaxInst.value ?? '—'}</td>
                    </tr>
                    <tr>
                      <th>License Length</th>
                      <td>{licenseLabel(licenseDays)}, from the day of installation</td>
                    </tr>
                    <tr>
                      <th>Code Must Be Used By (UTC)</th>
                      <td>{parsedDays.value !== null ? `${expiryFromDays(parsedDays.value)} (${parsedDays.value} days from today)` : '—'}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {selectedRelease && (
                <details style={{ marginBottom: 16 }}>
                  <summary style={{ cursor: 'pointer', fontWeight: 600 }}>
                    Technical details (order reference)
                  </summary>
                  <p className="field-help" style={{ marginTop: 8 }}>
                    Order reference: <code>{requestId}</code>
                  </p>
                </details>
              )}

              <div className="toolbar" style={{ marginBottom: 0 }}>
                <button type="button" className="btn" onClick={() => setStep(3)} disabled={generating}>
                  Back
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => void handleGenerate()}
                  disabled={generating}
                >
                  {generating ? 'Generating...' : 'Issue Access Code'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="card" style={{ marginTop: 20 }}>
        <div className="card-header">
          <h3 className="card-title">Access Codes</h3>
          <button ref={openBtnRef} type="button" className="btn btn-primary" onClick={startWizard}>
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
                  <th>License</th>
                  <th>Use by (UTC)</th>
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
                    <td>{licenseLabel(c.license_days)}</td>
                    <td>{formatUtcDate(c.expires_at)}</td>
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
        message={
          revokeTarget
            ? `Revoking code ${revokeTarget.code_prefix}… for "${revokeTarget.client_name}" blocks new installations and image downloads now. It does not stop Orkest at once on the computers below: it stops there when the license can no longer be renewed, 7 days from now at the latest. An installation that does not renew online keeps working until its license end date.`
            : ''
        }
        confirmLabel="Revoke Access Code"
        requireReason
        onConfirm={(reason) => (revokeTarget ? handleRevoke(revokeTarget, reason) : undefined)}
        onCancel={() => setRevokeTarget(null)}
      >
        <div aria-live="polite" style={{ marginTop: 8 }}>
          <p className="field-label" style={{ margin: '0 0 4px' }}>
            Affected installations ({revokeTarget?.used_installations ?? 0} recorded)
          </p>
          {affected.loading ? (
            <p className="field-help">Loading installations…</p>
          ) : affected.error ? (
            <p className="field-help">Could not load the list ({affected.error}). Revoking still applies to this code.</p>
          ) : affected.items.length === 0 ? (
            <p className="field-help">No active installations use this code.</p>
          ) : (
            <ul className="field-help" style={{ margin: 0, paddingLeft: 18 }}>
              {affected.items.map((i) => (
                <li key={i.id}>
                  {i.hostname || 'Unnamed host'} ({i.machine_id})
                </li>
              ))}
            </ul>
          )}
        </div>
      </ConfirmDialog>
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
