'use client';

import React, { useEffect, useId, useRef, useState } from 'react';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: string;
  children?: React.ReactNode;
  confirmLabel: string;
  requireReason?: boolean;
  reasonLabel?: string;
  onConfirm: (reason: string) => Promise<void> | void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  message,
  children,
  confirmLabel,
  requireReason = false,
  reasonLabel = 'Reason (optional)',
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const titleId = useId();
  const reasonId = useId();
  const panelRef = useRef<HTMLDivElement | null>(null);
  const cancelBtnRef = useRef<HTMLButtonElement | null>(null);
  const reasonInputRef = useRef<HTMLInputElement | null>(null);
  const openerRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (open) {
      openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      setActionError('');
      const target = requireReason ? reasonInputRef.current : cancelBtnRef.current;
      target?.focus();
    } else {
      setReason('');
      setBusy(false);
      setActionError('');
      if (openerRef.current && openerRef.current.isConnected) {
        openerRef.current.focus();
      }
      openerRef.current = null;
    }
  }, [open, requireReason]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) {
        onCancel();
        return;
      }
      if (e.key === 'Tab' && panelRef.current) {
        const focusable = Array.from(
          panelRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;

  const handleConfirm = async () => {
    setBusy(true);
    setActionError('');
    try {
      await onConfirm(reason.trim());
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'The action could not be completed. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <div className="modal-panel" ref={panelRef}>
        <h2 id={titleId} className="card-title" style={{ marginBottom: 12 }}>
          {title}
        </h2>
        <p style={{ marginTop: 0, color: 'var(--ink-secondary)' }}>{message}</p>
        {children}

        {actionError && (
          <div className="alert alert-error" role="alert" style={{ marginBottom: 12 }}>
            {actionError}
          </div>
        )}

        {requireReason && (
          <div className="field-group" style={{ marginTop: 16 }}>
            <label htmlFor={reasonId} className="field-label">
              {reasonLabel}
            </label>
            <input
              ref={reasonInputRef}
              id={reasonId}
              className="input"
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Enter a short note for the audit log"
              maxLength={300}
            />
          </div>
        )}

        <div className="modal-actions">
          <button ref={cancelBtnRef} type="button" className="btn" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button type="button" className="btn btn-danger" onClick={() => void handleConfirm()} disabled={busy}>
            {busy ? 'Working...' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
