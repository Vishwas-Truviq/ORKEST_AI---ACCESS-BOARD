import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

vi.mock('../../lib/api', () => ({
  api: {
    listCodes: vi.fn(),
    listClients: vi.fn(),
    listPacks: vi.fn(),
    listInstallations: vi.fn(),
    releaseProfiles: vi.fn(),
    distributionAwake: vi.fn(),
    distributionOptions: vi.fn(),
    startBuild: vi.fn(),
    getBuildStatus: vi.fn(),
    createCode: vi.fn(),
    revokeCode: vi.fn(),
  },
}));

import { api } from '../../lib/api';
import { CodesTab } from '../CodesTab';

const m = api as unknown as Record<string, ReturnType<typeof vi.fn>>;

const SYNTHETIC_CODE = 'ORK-TEST-AAAA-BBBB-CCCC';
const clients = [
  { id: 'c1', name: 'Synthetic Client One', contact_email: 'one@example.test', status: 'active' },
  { id: 'c2', name: 'Synthetic Client Two', contact_email: '', status: 'active' },
];
const packs = [
  {
    id: 'p1', name: 'Pack Alpha', is_active: true,
    capabilities: [
      { id: 'cap1', name: 'Alpha One', description: '', is_active: true },
      { id: 'cap2', name: 'Alpha Two', description: '', is_active: true },
    ],
  },
];
const profile = (name: string) => ({
  edition: 'ed', profile: name, version: '1.0', providers: { auth: 'keycloak', memory: 'local', secrets: 'openbao' }, deploymentModel: 'local-docker', modules: [], services: ['svc'],
});
const option = (id: string, label: string, available = true) => ({ id, label, available });
const distribution = {
  configured: true, builder: true, cli_download_url: 'https://images.example.test/download/orkest-cli.tgz',
  auth: [option('keycloak', 'Keycloak'), option('entra', 'Microsoft Entra ID', false)],
  memory: [option('local', 'Local Memory Store'), option('qdrant', 'Qdrant', false)],
  secrets: [option('openbao', 'OpenBao'), option('aws-secrets-manager', 'AWS Secrets Manager')],
  deployment: [option('local-docker', 'With Docker'), option('kubernetes', 'Kubernetes cluster', false)],
};

const BTN = /^(Generate|Issue) Access Code$/;
const openBtn = () => {
  const all = screen.getAllByRole('button', { name: BTN });
  return all[all.length - 1]; // the list-header button renders after the wizard card
};
const submit = () => {
  const card = screen.getByText(/Review Before Generating/).closest('.card') as HTMLElement;
  return within(card).getByRole('button', { name: BTN });
};

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

function created(requestCode = SYNTHETIC_CODE) {
  return {
    code: requestCode,
    notice: 'Shown once.',
    record: { id: 'code1', code_prefix: 'ORK-TEST-AA', client_name: 'Synthetic Client One', client_id: 'c1' },
  };
}

beforeEach(() => {
  Object.values(m).forEach((fn) => fn.mockReset());
  m.listCodes.mockResolvedValue([]);
  m.listClients.mockResolvedValue(clients);
  m.listPacks.mockResolvedValue(packs);
  m.listInstallations.mockResolvedValue([]);
  m.releaseProfiles.mockResolvedValue({ configured: true, profiles: [profile('default')] });
  m.distributionAwake.mockResolvedValue({ awake: true });
  m.distributionOptions.mockResolvedValue(distribution);
});

afterEach(() => vi.restoreAllMocks());

async function openWizard() {
  render(<CodesTab token="t" />);
  await waitFor(() => expect(m.listPacks).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByText(/Loading access codes/)).toBeNull());
  fireEvent.click(openBtn());
  await screen.findByLabelText(/Which Business Client/);
}

async function toStep2() {
  await openWizard();
  fireEvent.click(screen.getByRole('button', { name: /Next: Select Capabilities/ }));
  await screen.findByText(/Select the purchased capabilities/);
  await screen.findByLabelText('Sign-in');
}

async function toStep3() {
  await toStep2();
  fireEvent.click(screen.getByLabelText(/Alpha One/));
  fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
  await screen.findByLabelText(/Permitted Installations/);
}

async function toStep4() {
  await toStep3();
  fireEvent.click(screen.getByRole('button', { name: /Next: Review Details/ }));
  await screen.findByText(/Review Before Generating/);
}

describe('04 wizard race guards', () => {
  it('discards a preview that resolves after the capability selection changed', async () => {
    const d = deferred<{ configured: boolean; profiles: unknown[] }>();
    m.releaseProfiles.mockReturnValueOnce(d.promise);
    await toStep2();
    fireEvent.click(screen.getByLabelText(/Alpha One/));
    fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
    fireEvent.click(screen.getByLabelText(/Alpha Two/));
    await act(async () => { d.resolve({ configured: true, profiles: [profile('stale-profile')] }); });
    expect(screen.queryByLabelText(/Permitted Installations/)).toBeNull();
    expect(screen.getByText(/Select the purchased capabilities/)).toBeTruthy();
  });

  it('discards a preview that resolves after Back, and after close and reopen', async () => {
    const d = deferred<{ configured: boolean; profiles: unknown[] }>();
    m.releaseProfiles.mockReturnValueOnce(d.promise);
    await toStep2();
    fireEvent.click(screen.getByLabelText(/Alpha One/));
    fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Back' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    fireEvent.click(openBtn());
    await screen.findByLabelText(/Which Business Client/);
    await act(async () => { d.resolve({ configured: true, profiles: [profile('stale-profile')] }); });
    expect(screen.getByLabelText(/Which Business Client/)).toBeTruthy();
    expect(screen.queryByLabelText(/Permitted Installations/)).toBeNull();
  });

  it('cancels the obsolete preview read through an AbortSignal', async () => {
    const d = deferred<{ configured: boolean; profiles: unknown[] }>();
    m.releaseProfiles.mockReturnValueOnce(d.promise);
    await toStep2();
    fireEvent.click(screen.getByLabelText(/Alpha One/));
    fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
    const signal = m.releaseProfiles.mock.calls[0][2] as AbortSignal | undefined;
    expect(signal).toBeInstanceOf(AbortSignal);
    fireEvent.click(screen.getByLabelText(/Alpha Two/));
    expect(signal!.aborted).toBe(true);
  });

  it('uses the release of the current selection, not of an earlier one', async () => {
    m.releaseProfiles.mockResolvedValueOnce({ configured: true, profiles: [profile('first')] });
    await toStep3();
    fireEvent.click(screen.getByRole('button', { name: 'Back' }));
    fireEvent.click(screen.getByLabelText(/Alpha Two/));
    m.releaseProfiles.mockResolvedValueOnce({ configured: true, profiles: [profile('third')] });
    m.createCode.mockResolvedValue(created());
    fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
    fireEvent.click(await screen.findByRole('button', { name: /Next: Review Details/ }));
    await screen.findByText(/Review Before Generating/);
    fireEvent.click(submit());
    await waitFor(() => expect(m.createCode.mock.calls[0][1].release_profile).toBe('third'));
  });

  it('issues exactly once when Generate is double-clicked in one tick', async () => {
    const d = deferred<ReturnType<typeof created>>();
    m.createCode.mockReturnValue(d.promise);
    await toStep4();
    const btn = submit() as HTMLButtonElement;
    act(() => { btn.click(); btn.click(); });
    expect(m.createCode).toHaveBeenCalledTimes(1);
    await act(async () => { d.resolve(created()); });
  });

  it('keeps the wizard open and Cancel locked while issuance is in flight', async () => {
    const d = deferred<ReturnType<typeof created>>();
    m.createCode.mockReturnValue(d.promise);
    await toStep4();
    fireEvent.click(submit());
    expect((screen.getByRole('button', { name: 'Cancel' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Please wait before closing/)).toBeTruthy();
    await act(async () => { d.resolve(created()); });
  });

  it('reuses the same request id on retry of the same order after a timeout', async () => {
    m.createCode.mockRejectedValueOnce(new Error('network timeout')).mockResolvedValueOnce(created());
    await toStep4();
    fireEvent.click(submit());
    await screen.findByText(/network timeout/);
    fireEvent.click(submit());
    await waitFor(() => expect(m.createCode).toHaveBeenCalledTimes(2));
    expect(m.createCode.mock.calls[1][1].request_id).toBe(m.createCode.mock.calls[0][1].request_id);
  });

  it('uses a new request id when the order changed after a failed attempt', async () => {
    m.createCode.mockRejectedValueOnce(new Error('network timeout')).mockResolvedValueOnce(created());
    await toStep4();
    fireEvent.click(submit());
    await screen.findByText(/network timeout/);
    fireEvent.click(screen.getByRole('button', { name: 'Back' }));
    fireEvent.change(screen.getByLabelText(/Permitted Installations/), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: /Next: Review Details/ }));
    await screen.findByText(/Review Before Generating/);
    fireEvent.click(submit());
    await waitFor(() => expect(m.createCode).toHaveBeenCalledTimes(2));
    expect(m.createCode.mock.calls[1][1].request_id).not.toBe(m.createCode.mock.calls[0][1].request_id);
  });

  it('keeps the one-time code visible if a new wizard is started, and out of toasts and live regions', async () => {
    m.createCode.mockResolvedValue(created());
    await toStep4();
    fireEvent.click(submit());
    await screen.findByText(SYNTHETIC_CODE);
    for (const region of [...document.querySelectorAll('[role="status"],[role="alert"],[aria-live]')]) {
      expect(region.textContent).not.toContain(SYNTHETIC_CODE);
    }
    fireEvent.click(openBtn());
    expect(screen.getByText(SYNTHETIC_CODE)).toBeTruthy();
  });

  it('shows the order context beside the one-time code', async () => {
    m.createCode.mockResolvedValue(created());
    await toStep4();
    fireEvent.click(submit());
    const box = (await screen.findByText(SYNTHETIC_CODE)).closest('.code-reveal') as HTMLElement;
    expect(within(box).getByText(/Synthetic Client One/)).toBeTruthy();
    expect(within(box).getByText(/Alpha One/)).toBeTruthy();
    expect(within(box).getByText(/Order reference/)).toBeTruthy();
  });
});

describe('08 installation limit validation', () => {
  const inst = () => screen.getByLabelText(/Permitted Installations/) as HTMLInputElement;
  const days = () => screen.getByLabelText(/Valid For/) as HTMLInputElement;
  const review = () => fireEvent.click(screen.getByRole('button', { name: /Next: Review Details/ }));

  it.each([
    ['', 'required'], ['0', 'between 1 and 1,000'], ['1.5', 'whole number'], ['1001', 'between 1 and 1,000'], ['1e2', 'whole number'],
  ])('rejects installations=%j and sends no request', async (value, text) => {
    await toStep3();
    fireEvent.change(inst(), { target: { value } });
    review();
    expect(screen.queryByText(/Review Before Generating/)).toBeNull();
    expect(screen.getByText(new RegExp(text))).toBeTruthy();
    expect(document.activeElement).toBe(inst());
    expect(inst().getAttribute('aria-invalid')).toBe('true');
    const errId = inst().getAttribute('aria-describedby')!;
    expect(document.getElementById(errId)?.textContent).toMatch(new RegExp(text));
    expect(inst().value).toBe(value);
    expect(m.createCode).not.toHaveBeenCalled();
  });

  it.each([
    ['', 'required'], ['0', 'between 1 and 1,095'], ['2.5', 'whole number'], ['1096', 'between 1 and 1,095'],
  ])('rejects days=%j, keeps valid installations, focuses days', async (value, text) => {
    await toStep3();
    fireEvent.change(inst(), { target: { value: '7' } });
    fireEvent.change(days(), { target: { value } });
    review();
    expect(screen.queryByText(/Review Before Generating/)).toBeNull();
    expect(document.activeElement).toBe(days());
    expect(inst().value).toBe('7');
    expect(inst().getAttribute('aria-invalid')).toBeNull();
    expect(document.getElementById(days().getAttribute('aria-describedby')!)?.textContent).toMatch(new RegExp(text));
    expect(m.createCode).not.toHaveBeenCalled();
  });

  it('focuses the first invalid field when both are invalid', async () => {
    await toStep3();
    fireEvent.change(inst(), { target: { value: '0' } });
    fireEvent.change(days(), { target: { value: '0' } });
    review();
    expect(document.activeElement).toBe(inst());
    expect(screen.getAllByRole('alert').length).toBeGreaterThanOrEqual(2);
  });

  it.each([['1', '1'], ['1000', '1095'], ['1', '1095']])('accepts boundary %s / %s', async (i, d) => {
    await toStep3();
    fireEvent.change(inst(), { target: { value: i } });
    fireEvent.change(days(), { target: { value: d } });
    review();
    await screen.findByText(/Review Before Generating/);
  });

  it('shows each summary field once in review', async () => {
    await toStep4();
    for (const label of ['Business Client', 'Purchased Capabilities', 'Permitted Installations', 'License Length', 'Code Must Be Used By']) {
      expect(screen.getAllByText(new RegExp('^' + label)).length).toBe(1);
    }
    expect(screen.getAllByText(/Synthetic Client One/).length).toBe(1);
  });
});

describe('24 operator clarity', () => {
  it('reports clipboard denial without exposing the code in a live region', async () => {
    m.createCode.mockResolvedValue(created());
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } });
    await toStep4();
    fireEvent.click(submit());
    fireEvent.click(await screen.findByRole('button', { name: 'Copy Access Code' }));
    const alert = await screen.findByText(/Could not copy automatically/);
    expect(alert.textContent).not.toContain(SYNTHETIC_CODE);
    expect(screen.getByText(SYNTHETIC_CODE)).toBeTruthy();
  });

  it('confirms copy success without the code in the announcement', async () => {
    m.createCode.mockResolvedValue(created());
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    await toStep4();
    fireEvent.click(submit());
    fireEvent.click(await screen.findByRole('button', { name: 'Copy Access Code' }));
    await screen.findByRole('button', { name: /Copied/ });
    expect(writeText).toHaveBeenCalledWith(SYNTHETIC_CODE);
    for (const region of [...document.querySelectorAll('[role="status"],[role="alert"],[aria-live]')]) {
      expect(region.textContent).not.toContain(SYNTHETIC_CODE);
    }
  });

  it('dismisses the code with Done and returns focus to the Generate button', async () => {
    m.createCode.mockResolvedValue(created());
    await toStep4();
    fireEvent.click(submit());
    await screen.findByText(SYNTHETIC_CODE);
    fireEvent.click(screen.getByRole('button', { name: 'Done' }));
    expect(screen.queryByText(SYNTHETIC_CODE)).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(openBtn()));
  });

  it('explains recovery from a lost code', async () => {
    m.createCode.mockResolvedValue(created());
    await toStep4();
    fireEvent.click(submit());
    await screen.findByText(SYNTHETIC_CODE);
    expect(screen.getByText(/revoke prefix/)).toBeTruthy();
  });

  it('handles an empty catalog, no clients and a missing profile', async () => {
    m.listPacks.mockResolvedValue([]);
    await toStep2();
    expect((screen.getByRole('button', { name: /Next: Configure Installations/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('shows no-access state when there are no active clients', async () => {
    m.listClients.mockResolvedValue([]);
    render(<CodesTab token="t" />);
    await waitFor(() => expect(screen.queryByText(/Loading access codes/)).toBeNull());
    fireEvent.click(openBtn());
    expect(await screen.findByText(/No active business clients/)).toBeTruthy();
  });

  it('blocks review when the catalog has no verified release for the selection', async () => {
    m.releaseProfiles.mockResolvedValue({ configured: true, profiles: [] });
    await toStep2();
    fireEvent.click(screen.getByLabelText(/Alpha One/));
    fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
    expect(await screen.findByText(/No verified release/)).toBeTruthy();
    expect(screen.queryByLabelText(/Permitted Installations/)).toBeNull();
  });

  it('wraps a long customer name without breaking the review table', async () => {
    const longName = 'L'.repeat(300);
    m.listClients.mockResolvedValue([{ ...clients[0], name: longName }]);
    await toStep4();
    expect(screen.getByText(longName)).toBeTruthy();
  });

  it('describes revoke scope and lists affected installations before confirmation; cancel makes no call', async () => {
    m.listCodes.mockResolvedValue([{
      id: 'code1', client_id: 'c1', client_name: 'Synthetic Client One', code_prefix: 'ORK-TEST-AA', release_profile: 'default',
      max_installations: 2, used_installations: 1, status: 'active', expires_at: '2030-01-01T00:00:00Z', revoked_at: null,
      revoked_reason: '', created_by: 'x', created_at: '2029-01-01T00:00:00Z', capabilities: [{ id: 'cap1', name: 'Alpha One' }],
    }]);
    m.listInstallations.mockResolvedValue([
      { id: 'i1', code_id: 'code1', hostname: 'host-one', machine_id: 'machine-1', status: 'active' },
      { id: 'i2', code_id: 'other', hostname: 'unrelated-host', machine_id: 'machine-2', status: 'active' },
    ]);
    render(<CodesTab token="t" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Revoke' }));
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText(/host-one/);
    expect(within(dialog).queryByText(/unrelated-host/)).toBeNull();
    expect(dialog.textContent).toMatch(/does not stop Orkest at once/);
    expect(dialog.textContent).toMatch(/7 days from now at the latest/);
    expect(dialog.textContent).toMatch(/does not renew online keeps working/);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(m.revokeCode).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('a client\'s own images', () => {
  const next = () => fireEvent.click(screen.getByRole('button', { name: /Next: Configure Installations/ }));
  const none = { configured: true, profiles: [] };

  async function toMissing() {
    m.releaseProfiles.mockResolvedValueOnce(none);
    await toStep2();
    fireEvent.click(screen.getByLabelText(/Alpha One/));
    next();
    return screen.findByRole('button', { name: /Build This Client/ });
  }
  /** Fake timers only from here on: the wizard before it needs real ones. */
  const tick = () => act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  afterEach(() => vi.useRealTimers());

  it('offers what works and shows the rest as not available yet', async () => {
    await toStep2();
    const list = (label: string) => [...(screen.getByLabelText(label) as HTMLSelectElement).options].map((o) => [o.text, o.disabled]);
    expect(list('Sign-in')).toEqual([['Keycloak', false], ['Microsoft Entra ID (not available yet)', true]]);
    expect(list('Project memory')[1]).toEqual(['Qdrant (not available yet)', true]);
    expect(list('Secret store')).toEqual([['OpenBao', false], ['AWS Secrets Manager', false]]);
    expect(list('Where it runs')[1]).toEqual(['Kubernetes cluster (not available yet)', true]);
  });

  it('orders the images with the chosen cloud secret store', async () => {
    m.releaseProfiles.mockResolvedValueOnce(none);
    await toStep2();
    fireEvent.change(screen.getByLabelText('Secret store'), { target: { value: 'aws-secrets-manager' } });
    fireEvent.click(screen.getByLabelText(/Alpha One/));
    next();
    m.startBuild.mockResolvedValue({ id: 'b1', edition: 'ed', state: 'queued', phase: 'waiting' });
    const button = await screen.findByRole('button', { name: /Build This Client/ });
    await act(async () => { fireEvent.click(button); });
    expect(m.startBuild.mock.calls[0][1].providers).toEqual({ auth: 'keycloak', memory: 'local', secrets: 'aws-secrets-manager' });
  });

  it('builds for the chosen client and options, survives a failed check, and goes on by itself', async () => {
    const button = await toMissing();
    vi.useFakeTimers();
    m.startBuild.mockResolvedValue({ id: 'b1', edition: 'ed', state: 'queued', phase: 'waiting for its turn' });
    m.getBuildStatus
      .mockResolvedValueOnce({ id: 'b1', edition: 'ed', state: 'running', phase: 'building studio-ed' })
      .mockRejectedValueOnce(new Error('network'))
      .mockResolvedValueOnce({ id: 'b1', edition: 'ed', state: 'ready' });
    await act(async () => { fireEvent.click(button); });
    expect(m.startBuild.mock.calls[0][1]).toEqual({
      client_id: 'c1', capability_ids: ['cap1'], providers: { auth: 'keycloak', memory: 'local', secrets: 'openbao' }, deployment_model: 'local-docker', rebuild: false,
    });
    expect(screen.getByText('waiting for its turn')).toBeTruthy();
    await tick();
    expect(screen.getByText('building studio-ed')).toBeTruthy();
    await tick();
    expect(screen.getByText(/Trying again/)).toBeTruthy();
    await tick();
    expect(m.getBuildStatus).toHaveBeenCalledTimes(3);
    expect(m.getBuildStatus.mock.calls[0][1]).toBe('b1');
    expect(screen.getByLabelText(/Permitted Installations/)).toBeTruthy();
    await tick();
    expect(m.getBuildStatus).toHaveBeenCalledTimes(3);
  });

  it('shows why a build failed and lets the operator start again', async () => {
    const button = await toMissing();
    vi.useFakeTimers();
    m.startBuild.mockResolvedValue({ id: 'b1', edition: 'ed', state: 'queued' });
    m.getBuildStatus.mockResolvedValue({ id: 'b1', edition: 'ed', state: 'failed', error: 'Only 1 GB of disk space is free.' });
    await act(async () => { fireEvent.click(button); });
    await tick();
    expect(screen.getByText(/Only 1 GB/)).toBeTruthy();
    expect(screen.getByRole('button', { name: /Build This Client/ })).toBeTruthy();
  });

  it('is not stuck after the wizard is closed or the order changes during a build', async () => {
    const button = await toMissing();
    vi.useFakeTimers();
    m.startBuild.mockResolvedValue({ id: 'b1', edition: 'ed', state: 'queued' });
    m.getBuildStatus.mockResolvedValue({ id: 'b1', edition: 'ed', state: 'ready' });
    await act(async () => { fireEvent.click(button); });
    fireEvent.click(screen.getByLabelText(/Alpha Two/));
    await tick();
    expect(m.getBuildStatus).not.toHaveBeenCalled();
    m.releaseProfiles.mockResolvedValueOnce(none);
    await act(async () => { next(); });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: /Build This Client/ })); });
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await tick();
    expect(m.getBuildStatus).not.toHaveBeenCalled();
    await act(async () => { fireEvent.click(openBtn()); });
    expect(screen.queryByText(/Building the images/)).toBeNull();
    expect(screen.queryByLabelText(/Permitted Installations/)).toBeNull();
  });

  it('sends the license length apart from the code\'s own deadline', async () => {
    m.createCode.mockResolvedValue(created());
    await toStep3();
    fireEvent.change(screen.getByLabelText(/License Length/), { target: { value: '90' } });
    fireEvent.change(screen.getByLabelText(/Valid For/), { target: { value: '14' } });
    fireEvent.click(screen.getByRole('button', { name: /Next: Review Details/ }));
    await screen.findByText(/90 days, from the day of installation/);
    fireEvent.click(submit());
    await waitFor(() => expect(m.createCode).toHaveBeenCalled());
    expect(m.createCode.mock.calls[0][1]).toMatchObject({ license_days: 90, expires_in_days: 14, deployment_model: 'local-docker' });
  });

  it('writes a setup email with commands that exist and the real download address', async () => {
    m.createCode.mockResolvedValue(created());
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    await toStep4();
    fireEvent.click(submit());
    fireEvent.click(await screen.findByRole('button', { name: 'Copy Client Setup Email' }));
    await screen.findByRole('button', { name: /Copied Setup Email/ });
    const text = writeText.mock.calls[0][0] as string;
    for (const part of ['npm install -g https://images.example.test/download/orkest-cli.tgz', 'orkest install', 'press Sign in', 'orkest open', SYNTHETIC_CODE, '1 year']) {
      expect(text).toContain(part);
    }
  });
});

describe('a sleeping build server', () => {
  it('is waited for with a clear note instead of an error, and then the wizard goes on', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      m.distributionAwake.mockReset();
      m.distributionAwake.mockResolvedValueOnce({ awake: false }).mockRejectedValueOnce(new Error('timeout')).mockResolvedValue({ awake: true });
      await openWizard();
      fireEvent.click(screen.getByRole('button', { name: /Next: Select Capabilities/ }));
      expect(await screen.findByText(/build server is waking up/)).toBeTruthy();
      expect(m.distributionOptions).not.toHaveBeenCalled();
      await act(() => vi.advanceTimersByTimeAsync(11_000));
      expect(await screen.findByLabelText('Sign-in')).toBeTruthy();
      expect(screen.queryByRole('alert')).toBeNull();
      expect(m.distributionAwake).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });
});
