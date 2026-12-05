import React, { useState, useEffect } from 'react';
import { X, Sparkles, ShoppingBag, Search, Plane, UtensilsCrossed } from 'lucide-react';
import type { HandoffSession } from '../types';
import { fetchHandoffSessions, createHandoffSession } from '../api';
import { useDialog } from './useDialog';

interface HandoffModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSessionLaunched: (sessionId: string) => void;
  conversationId?: string | null;
}

export const HandoffModal: React.FC<HandoffModalProps> = ({
  isOpen,
  onClose,
  onSessionLaunched,
  conversationId
}) => {
  const [activeTab, setActiveTab] = useState<'create' | 'history'>('create');
  const [preset, setPreset] = useState<'shopping' | 'research' | 'travel' | 'reservation' | 'custom'>('shopping');
  const [goal, setGoal] = useState('Beispiel: Suche auf example.com nach Example Product und vergleiche die Preise.');
  const [targetUrl, setTargetUrl] = useState('https://example.com');
  const [sessions, setSessions] = useState<HandoffSession[]>([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const dialogRef = useDialog(isOpen, onClose);

  const loadSessions = async () => {
    setLoading(true);
    try {
      const data = await fetchHandoffSessions();
      setSessions(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Verlauf konnte nicht geladen werden.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!isOpen) return;
    loadSessions();
  }, [isOpen]);

  const selectPreset = (p: 'shopping' | 'research' | 'travel' | 'reservation' | 'custom') => {
    setPreset(p);
    if (p === 'shopping') {
      setGoal('Beispiel: Suche auf example.com nach Example Product und vergleiche die Preise.');
      setTargetUrl('https://example.com');
    } else if (p === 'research') {
      setGoal('Beispiel: Lies öffentliche Beispielartikel auf example.com.');
      setTargetUrl('https://example.com');
    } else if (p === 'travel') {
      setGoal('Beispiel: Beispielroute von Example City nach Example Town.');
      setTargetUrl('https://example.com');
    } else if (p === 'reservation') {
      setGoal('Beispiel: Beispieltisch für Example User in Example City.');
      setTargetUrl('https://example.com');
    } else {
      setGoal('');
      setTargetUrl('');
    }
  };

  const handleLaunch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!goal.trim() || submitting) return;

    setSubmitting(true);
    setError('');
    try {
      const res = await createHandoffSession({
        goal: goal.trim(),
        target_url: targetUrl.trim() || undefined,
        preset,
        conversation_id: conversationId || undefined,
        title: `Handoff: ${goal.trim().slice(0, 35)}`
      });
      onSessionLaunched(res.id);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Browser-Aufgabe konnte nicht gestartet werden.');
    } finally {
      setSubmitting(false);
    }
  };

  if (!isOpen) return null;

  return <div data-dialog-overlay="handoff" className="sheet-overlay" onClick={onClose}>
    <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="Aria Handoff" tabIndex={-1} className="aria-sheet" onClick={e => e.stopPropagation()}>
      <div className="sheet-handle" />
      <div className="sheet-heading"><Sparkles size={25} /><div><h2>Handoff</h2><p>Aria erledigt es im Browser.</p></div><button className="sheet-close" onClick={onClose} aria-label="Modal schließen"><X size={22} /></button></div>
      <div className="sheet-tabs"><button aria-pressed={activeTab === 'create'} onClick={() => setActiveTab('create')}>Neue Aufgabe</button><button aria-pressed={activeTab === 'history'} onClick={() => setActiveTab('history')}>Verlauf ({sessions.length})</button></div>
      <div className="sheet-body">
        {error && <p className="error-notice" role="alert">{error}</p>}
        {activeTab === 'create' ? <form onSubmit={handleLaunch} className="handoff-form">
          <div className="preset-grid">{([
            ['shopping', 'Shopping', ShoppingBag], ['research', 'Recherche', Search], ['travel', 'Reisen', Plane], ['reservation', 'Reservieren', UtensilsCrossed],
          ] as const).map(([id, label, Icon]) => <button key={id} type="button" aria-pressed={preset === id} onClick={() => selectPreset(id)}><Icon size={20} />{label}</button>)}</div>
          <label htmlFor="handoff-goal">Was soll Aria für dich erledigen?</label>
          <textarea id="handoff-goal" value={goal} onChange={e => setGoal(e.target.value)} rows={4} required placeholder="Beschreibe deine Aufgabe…" />
          <label htmlFor="handoff-url">Website <span>(optional)</span></label><input id="handoff-url" type="url" value={targetUrl} onChange={e => setTargetUrl(e.target.value)} placeholder="https://…" />
          <button className="primary-button" type="submit" disabled={submitting || !goal.trim()}>{submitting ? 'Browser wird gestartet…' : 'Handoff starten'}</button>
        </form> : <div className="handoff-history">{loading ? <p className="secondary">Verlauf wird geladen…</p> : sessions.length === 0 ? <p className="secondary">Noch keine Browser-Aufgaben.</p> : sessions.map(session => <button className="history-item" key={session.id} onClick={() => { onSessionLaunched(session.id); onClose(); }}><strong>{session.title}</strong><span>{session.result_summary || session.goal}</span><small>{session.state === 'completed' ? 'Abgeschlossen' : session.state === 'running' ? 'Aktiv' : session.state === 'waiting_approval' ? 'Freigabe nötig' : session.state}</small></button>)}</div>}
      </div>
    </div>
  </div>;
};
