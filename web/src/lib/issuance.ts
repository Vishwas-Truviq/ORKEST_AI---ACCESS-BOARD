export const MIN_INSTALLATIONS = 1;
export const MAX_INSTALLATIONS = 1000;
export const MIN_DAYS = 1;
export const MAX_DAYS = 1095;

export type ParsedWhole = { value: number; error: null } | { value: null; error: string };

/** Whole-number validation for draft strings. Returns a message suitable for inline display. */
export function parseWholeInRange(raw: string, min: number, max: number, label: string): ParsedWhole {
  const trimmed = raw.trim();
  if (!trimmed) return { value: null, error: `${label} is required.` };
  if (!/^\d+$/.test(trimmed)) return { value: null, error: `${label} must be a whole number.` };
  const n = Number(trimmed);
  if (!Number.isSafeInteger(n) || n < min || n > max) {
    return { value: null, error: `${label} must be between ${min.toLocaleString('en-US')} and ${max.toLocaleString('en-US')}.` };
  }
  return { value: n, error: null };
}

export const parseInstallations = (raw: string) =>
  parseWholeInRange(raw, MIN_INSTALLATIONS, MAX_INSTALLATIONS, 'Permitted installations');
export const parseDays = (raw: string) => parseWholeInRange(raw, MIN_DAYS, MAX_DAYS, 'Validity period (days)');

/** Identity of an order: a retry may reuse a request id only while this stays identical. */
export function orderFingerprint(o: {
  clientId: string;
  capabilityIds: string[];
  profile: string;
  installations: number;
  days: number;
  licenseDays: number;
  deployment: string;
}): string {
  return JSON.stringify([o.clientId, [...o.capabilityIds].sort(), o.profile, o.installations, o.days, o.licenseDays, o.deployment]);
}

export const LICENSE_LENGTHS = [
  { days: 30, label: '30 days (trial)' },
  { days: 90, label: '90 days' },
  { days: 180, label: '180 days' },
  { days: 365, label: '1 year' },
  { days: 730, label: '2 years' },
  { days: 1095, label: '3 years' },
];
export const licenseLabel = (days: number | null | undefined) =>
  days ? LICENSE_LENGTHS.find((l) => l.days === days)?.label ?? `${days} days` : 'ends with the code';

/** The message the operator sends to the customer. Every command in it exists in the Orkest command line program. */
export function setupEmail(o: { client: string; capabilities: string[]; code: string; useBy: string; license: string; cliUrl: string | null }): string {
  return [
    `Hi ${o.client},`,
    '',
    `Your Orkest-AI workspace is ready (${o.capabilities.join(', ')}).`,
    '',
    'You need Docker Desktop (running) and Node.js 22 or newer. The installation downloads several gigabytes.',
    '',
    '1. Install the Orkest command:',
    o.cliUrl ? `   npm install -g ${o.cliUrl}` : '   npm install -g <the orkest-cli.tgz file you received from Truviq>',
    '2. Install Orkest. It asks for the access code below and a few questions:',
    '   orkest install',
    '   It shows unseal keys once. Save them: you need them after every restart of the computer or of Docker.',
    '3. Connect your coding agent, in one of two ways:',
    '   - sign in with your own account, for example for Claude Code:  orkest connect claude',
    '   - or give your API key when the installer asks for it',
    '4. Open Orkest-AI Studio:',
    '   orkest open',
    '',
    'Access code (keep it private):',
    o.code,
    '',
    `Use the code by ${o.useBy}. The license (${o.license}) starts when you install.`,
    'Please install soon: the download is removed from our server one day after your installation.',
  ].join('\n');
}

/** Calendar date in UTC, the single timezone used by preview, review, confirmation and list views. */
export function formatUtcDate(value: string | number | Date): string {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return `${d.toISOString().slice(0, 10)} UTC`;
}

export function expiryFromDays(days: number, now: number = Date.now()): string {
  return formatUtcDate(now + days * 86_400_000);
}

/** Short, non-secret reference suitable for a support request. */
export function supportReference(requestId: string): string {
  return requestId ? `${requestId.slice(0, 8)}…` : '—';
}
