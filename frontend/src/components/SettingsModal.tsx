import React, { useState, useEffect } from 'react';
import { X, Shield, Brain, Trash2, Plus } from 'lucide-react';
import type { Memory, HealthInfo } from '../types';
import { fetchMemories, deleteMemory, createMemory, fetchHealth } from '../api';
import { useDialog } from './useDialog';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  onNewChat: () => void;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  onNewChat,
}) => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [newMemoryText, setNewMemoryText] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const dialogRef = useDialog(isOpen, onClose);

  const loadData = async () => {
    try {
      const [h, m] = await Promise.all([fetchHealth(), fetchMemories()]);
      setHealth(h);
      setMemories(m);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Einstellungen konnten nicht geladen werden.');
    }
  };

  useEffect(() => {
    if (isOpen) {
      loadData();
    }
  }, [isOpen]);

  const handleDeleteMemory = async (id: string) => {
    try {
      await deleteMemory(id);
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Erinnerung konnte nicht gelöscht werden.');
    }
  };

  const handleAddMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newMemoryText.trim()) return;
    setLoading(true);
    setError('');
    try {
      await createMemory({ kind: 'preference', value: newMemoryText.trim(), scope: 'general' });
      setNewMemoryText('');
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Erinnerung konnte nicht gespeichert werden.');
    } finally {
      setLoading(false);
    }
  };

  if (!isOpen) return null;

  return <div data-dialog-overlay="settings" className="sheet-overlay" onClick={onClose}>
    <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="Einstellungen" tabIndex={-1} className="aria-sheet" onClick={e => e.stopPropagation()}>
      <div className="sheet-handle" />
      <div className="sheet-heading"><div className="avatar-button">U</div><div><h2>User</h2><p>Dein persönlicher Assistent</p></div><button className="sheet-close" onClick={onClose} aria-label="Einstellungen schließen"><X size={22} /></button></div>
      <div className="sheet-body">
        {error && <p className="error-notice" role="alert">{error}</p>}
        <button className="sheet-row" onClick={() => { onNewChat(); onClose(); }}><Plus size={21} /><span>Neuer Chat</span></button>
        <div className="settings-status"><span className={`connection-dot ${health?.status === 'healthy' ? 'connected' : ''}`} /><span>{health?.status === 'healthy' ? 'Server erreichbar' : 'Verbindung wird geprüft…'}</span><small>{health?.provider}</small></div>
        <section className="memory-section"><h3><Brain size={18} />Erinnerungen <span>{memories.length}</span></h3>
          <form onSubmit={handleAddMemory} className="memory-form"><input value={newMemoryText} onChange={e => setNewMemoryText(e.target.value)} aria-label="Neue Vorliebe" placeholder="Was soll Aria sich merken?" /><button className="primary-button" type="submit" disabled={loading || !newMemoryText.trim()}>Speichern</button></form>
          <div className="memory-list">{memories.map(m => <div className="memory-item" key={m.id}><p>{m.value}</p><button aria-label={`Erinnerung löschen: ${m.value}`} onClick={() => handleDeleteMemory(m.id)}><Trash2 size={17} /></button></div>)}</div>
        </section>
        <p className="privacy-note"><Shield size={18} /><span>Chats und Erinnerungen werden auf deinem Server gespeichert. Antworten verarbeitet der verbundene KI-Anbieter.</span></p>
      </div>
    </div>
  </div>;
};
