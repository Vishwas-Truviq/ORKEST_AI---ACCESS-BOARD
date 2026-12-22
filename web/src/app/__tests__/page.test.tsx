import { act, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

type Listener = (event: string, session: unknown) => void;
const auth = vi.hoisted(() => ({ getSession: vi.fn(), signOut: vi.fn(), onAuthStateChange: vi.fn(), signInWithPassword: vi.fn() }));
vi.mock('../../lib/supabase', () => ({ getSupabaseClient: () => ({ auth }) }));
vi.mock('../../components/DashboardTab', () => ({ DashboardTab: () => <p>The dashboard</p> }));

import { markActive } from '../../lib/idle';
import HomePage from '../page';

const session = { access_token: 't', user: { email: 'admin@example.test' } };
let listener: Listener;
beforeEach(() => {
  localStorage.clear();
  Object.values(auth).forEach((f) => f.mockReset());
  auth.getSession.mockResolvedValue({ data: { session } });
  auth.signOut.mockResolvedValue({});
  auth.onAuthStateChange.mockImplementation((l: Listener) => {
    listener = l;
    return { data: { subscription: { unsubscribe: () => undefined } } };
  });
});

it('opens for a session that was used a moment ago', async () => {
  markActive();
  render(<HomePage />);
  expect(await screen.findByText('The dashboard')).toBeTruthy();
  expect(auth.signOut).not.toHaveBeenCalled();
});

it('asks to sign in again when the browser is opened later, however the old session is reported', async () => {
  markActive(Date.now() - 6 * 60_000);
  render(<HomePage />);
  act(() => listener('INITIAL_SESSION', session));
  await waitFor(() => expect(auth.signOut).toHaveBeenCalledWith({ scope: 'local' }));
  expect(await screen.findByLabelText(/Administrator Email/)).toBeTruthy();
  expect(screen.queryByText('The dashboard')).toBeNull();
});
