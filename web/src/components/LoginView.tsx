'use client';

import React, { useState } from 'react';
import { markActive } from '../lib/idle';
import { getSupabaseClient } from '../lib/supabase';

interface LoginViewProps {
  /** Why the operator is here again, for example after five minutes without activity. */
  notice?: string;
  onSignedIn: () => void;
}

export function LoginView({ notice = '', onSignedIn }: LoginViewProps) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      const supabase = getSupabaseClient();
      markActive(); // before the sign-in: the new session must not be taken for an old one
      const { error: signInError } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
      if (signInError) {
        setError(signInError.message);
        return;
      }
      onSignedIn();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <main style={{ maxWidth: 460, margin: '64px auto', padding: '0 16px' }}>
      <div className="card">
        <h1 className="topbar-title" style={{ marginBottom: 6 }}>
          Orkest AI Enterprise Access Board
        </h1>
        <p style={{ marginTop: 0, marginBottom: 20, color: 'var(--ink-secondary)' }}>
          Sign in with your administrator account to manage business clients, technology packs, and access codes.
        </p>

        {notice && !error && <p role="status">{notice}</p>}
        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label htmlFor="login-email" className="field-label">
              Administrator Email
            </label>
            <input
              id="login-email"
              className="input"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="login-password" className="field-label">
              Password
            </label>
            <input
              id="login-password"
              className="input"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <button type="submit" className="btn btn-primary" style={{ width: '100%' }} disabled={busy}>
            {busy ? 'Signing in...' : 'Sign In'}
          </button>
        </form>
      </div>
    </main>
  );
}
