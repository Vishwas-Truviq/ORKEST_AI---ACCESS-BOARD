import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { IDLE_LIMIT_MS, markActive, sessionIsStale, useHoldSession, useIdleSignOut } from '../idle';

const onIdle = vi.fn();
function Page({ hold = false }: { hold?: boolean }) {
  useHoldSession(hold);
  const left = useIdleSignOut(true, onIdle);
  return <p>{left === null ? 'working' : `${left} seconds left`}</p>;
}
const pass = (ms: number) => act(() => vi.advanceTimersByTime(ms));

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
  onIdle.mockReset();
  markActive();
});
afterEach(() => vi.useRealTimers());

it('warns in the last minute and signs out once after five minutes without activity', () => {
  render(<Page />);
  pass(IDLE_LIMIT_MS - 61_000);
  expect(screen.getByText('working')).toBeTruthy();
  pass(31_000);
  expect(screen.getByText('30 seconds left')).toBeTruthy();
  expect(onIdle).not.toHaveBeenCalled();
  pass(60_000);
  expect(onIdle).toHaveBeenCalledOnce();
});

it('starts the five minutes again at every activity, also one in another tab', () => {
  render(<Page />);
  pass(280_000);
  fireEvent.keyDown(window);
  expect(screen.getByText('working')).toBeTruthy();
  pass(280_000);
  markActive(); // another tab
  pass(280_000);
  expect(onIdle).not.toHaveBeenCalled();
  pass(21_000);
  expect(onIdle).toHaveBeenCalledOnce();
});

it('waits for a build or a code on the screen, and counts five minutes from its end', () => {
  const page = render(<Page hold />);
  pass(IDLE_LIMIT_MS * 4);
  expect(onIdle).not.toHaveBeenCalled();
  page.rerender(<Page />);
  pass(IDLE_LIMIT_MS - 5000);
  expect(onIdle).not.toHaveBeenCalled();
  pass(6000);
  expect(onIdle).toHaveBeenCalledOnce();
});

it('does not bring an old session back when a sleeping computer is touched again', () => {
  render(<Page />);
  vi.setSystemTime(Date.now() + 60 * 60_000);
  fireEvent.pointerDown(window);
  expect(onIdle).toHaveBeenCalledOnce();
});

it('treats a remembered session as too old after five minutes, or when nothing is known about it', () => {
  expect(sessionIsStale()).toBe(false);
  expect(sessionIsStale(Date.now() + IDLE_LIMIT_MS)).toBe(true);
  localStorage.clear();
  expect(sessionIsStale()).toBe(true);
});
