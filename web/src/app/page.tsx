'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { AppShell } from '../components/AppShell';
import { AuditLogsTab } from '../components/AuditLogsTab';
import { ClientsTab } from '../components/ClientsTab';
import { CodesTab } from '../components/CodesTab';
import { DashboardTab } from '../components/DashboardTab';
import { InstallationsTab } from '../components/InstallationsTab';
import { LoginView } from '../components/LoginView';
import { PacksTab } from '../components/PacksTab';
import { markActive, sessionIsStale, useIdleSignOut } from '../lib/idle';
import { getSupabaseClient } from '../lib/supabase';
import type { TabId } from '../lib/types';

export default function HomePage() {
  const [ready, setReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [email, setEmail] = useState('');
  const [configError, setConfigError] = useState('');
  const [activeTab, setActiveTab] = useState<TabId>('dashboard');
  const [notice, setNotice] = useState('');

  /** Ends the session on this computer. The page is locked first, so it also works when the sign-in service cannot be reached. */
  const endSession = useCallback(async (why = '') => {
    setToken(null);
    setEmail('');
    setNotice(why);
    await getSupabaseClient().auth.signOut({ scope: 'local' }).catch(() => undefined);
  }, []);

  const syncSession = useCallback(async () => {
    try {
      const supabase = getSupabaseClient();
      const { data } = await supabase.auth.getSession();
      if (data.session && sessionIsStale()) {
        await endSession();
        return;
      }
      setToken(data.session?.access_token || null);
      setEmail(data.session?.user?.email || '');
    } catch (err) {
      setConfigError(err instanceof Error ? err.message : 'Unable to initialize authentication.');
    } finally {
      setReady(true);
    }
  }, [endSession]);

  useEffect(() => {
    void syncSession();
    try {
      const supabase = getSupabaseClient();
      const { data } = supabase.auth.onAuthStateChange((_event, session) => {
        if (session && sessionIsStale()) return; // a remembered session that was left alone too long: syncSession ends it
        setToken(session?.access_token || null);
        setEmail(session?.user?.email || '');
      });
      return () => data.subscription.unsubscribe();
    } catch {
      return undefined;
    }
  }, [syncSession]);

  const secondsLeft = useIdleSignOut(token !== null, () => void endSession('You were signed out because nothing happened for 5 minutes. Please sign in again.'));

  if (!ready) {
    return (
      <main style={{ padding: 32 }}>
        <p>Loading Orkest AI Enterprise Access Board...</p>
      </main>
    );
  }

  if (configError) {
    return (
      <main style={{ maxWidth: 600, margin: '48px auto', padding: '0 16px' }}>
        <div className="alert alert-error" role="alert">
          <strong>Configuration Required:</strong> {configError}
        </div>
      </main>
    );
  }

  if (!token) {
    return <LoginView notice={notice} onSignedIn={() => void syncSession()} />;
  }

  return (
    <AppShell activeTab={activeTab} onSelectTab={setActiveTab} adminEmail={email} onSignOut={() => void endSession()}>
      {secondsLeft !== null && (
        <div className="alert alert-error" role="alert">
          You will be signed out in {secondsLeft} seconds because nothing is happening.{' '}
          <button type="button" className="btn btn-sm" onClick={() => markActive()}>
            Stay signed in
          </button>
        </div>
      )}
      {activeTab === 'dashboard' && <DashboardTab token={token} onNavigate={setActiveTab} />}
      {activeTab === 'clients' && <ClientsTab token={token} />}
      {activeTab === 'packs' && <PacksTab token={token} />}
      {activeTab === 'codes' && <CodesTab token={token} />}
      {activeTab === 'installations' && <InstallationsTab token={token} />}
      {activeTab === 'audit' && <AuditLogsTab token={token} />}
    </AppShell>
  );
}
