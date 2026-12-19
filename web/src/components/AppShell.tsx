'use client';

import React, { useEffect, useRef, useState } from 'react';
import type { TabId } from '../lib/types';

export const NAV_ITEMS: { id: TabId; label: string }[] = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'clients', label: 'Business Clients' },
  { id: 'packs', label: 'Technology Packs' },
  { id: 'codes', label: 'Access Codes' },
  { id: 'installations', label: 'Installations' },
  { id: 'audit', label: 'Audit Logs' },
];

interface AppShellProps {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  adminEmail: string;
  onSignOut: () => void;
  children: React.ReactNode;
}

export function AppShell({ activeTab, onSelectTab, adminEmail, onSignOut, children }: AppShellProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuBtnRef = useRef<HTMLButtonElement | null>(null);
  const currentTitle = NAV_ITEMS.find((i) => i.id === activeTab)?.label || 'Dashboard';

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMenuOpen(false);
        menuBtnRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [menuOpen]);

  const select = (id: TabId) => {
    onSelectTab(id);
    setMenuOpen(false);
  };

  return (
    <>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <div className="app-shell">
        <aside id="primary-sidebar-nav" className="sidebar" data-open={menuOpen ? 'true' : 'false'} aria-label="Primary navigation">
          <div className="sidebar-brand">
            <h1>Orkest AI</h1>
            <p>Enterprise Access Board</p>
          </div>
          <nav className="sidebar-nav" aria-label="Sections">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className="nav-button"
                aria-current={activeTab === item.id ? 'page' : undefined}
                onClick={() => select(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </aside>

        <div className="main-column">
          <header className="topbar">
            <div className="topbar-left">
              <button
                ref={menuBtnRef}
                type="button"
                className="btn mobile-menu-btn"
                aria-expanded={menuOpen}
                aria-controls="primary-sidebar-nav"
                onClick={() => setMenuOpen((v) => !v)}
              >
                {menuOpen ? 'Close Menu' : 'Menu'}
              </button>
              <h2 className="topbar-title">{currentTitle}</h2>
            </div>

            <div className="topbar-right">
              <span className="admin-email">Signed in as: {adminEmail}</span>
              <button type="button" className="btn btn-sm" onClick={onSignOut}>
                Sign Out
              </button>
            </div>
          </header>

          <main id="main-content" className="content" tabIndex={-1}>
            {children}
          </main>
        </div>
      </div>
    </>
  );
}
