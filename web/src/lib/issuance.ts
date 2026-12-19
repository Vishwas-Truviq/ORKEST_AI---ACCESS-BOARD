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
}): string {
  return JSON.stringify([o.clientId, [...o.capabilityIds].sort(), o.profile, o.installations, o.days]);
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
