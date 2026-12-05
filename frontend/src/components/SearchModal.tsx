import React, { useState, useEffect } from 'react';
import { Search, X, MessageSquare, Brain } from 'lucide-react';
import type { Memory, Conversation } from '../types';
import { fetchMemories, fetchConversations } from '../api';
import { useDialog } from './useDialog';

interface SearchModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectConversation: (id: string) => void;
}

export const SearchModal: React.FC<SearchModalProps> = ({
  isOpen,
  onClose,
  onSelectConversation,
}) => {
  const [query, setQuery] = useState('');
  const [memories, setMemories] = useState<Memory[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const dialogRef = useDialog(isOpen, onClose);

  useEffect(() => {
    let cancelled = false;
    setError('');
    if (!isOpen) {
      setQuery('');
      setMemories([]);
      setConversations([]);
      setLoading(false);
      return;
    }

    if (!query.trim()) {
      setMemories([]);
      setLoading(true);
      fetchConversations().then(convs => { if (!cancelled) setConversations(convs.slice(0, 4)); })
        .catch(err => { if (!cancelled) setError(err.message); })
        .finally(() => { if (!cancelled) setLoading(false); });
      return () => { cancelled = true; };
    }

    setLoading(true);
    const timeout = setTimeout(async () => {
      try {
        const [mems, convs] = await Promise.all([
          fetchMemories(query),
          fetchConversations(),
        ]);
        if (cancelled) return;
        setMemories(mems);
        const filteredConvs = convs.filter(c =>
          c.title.toLowerCase().includes(query.toLowerCase()) ||
          (c.last_message && c.last_message.toLowerCase().includes(query.toLowerCase()))
        );
        setConversations(filteredConvs);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Suche fehlgeschlagen.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 150);

    return () => { cancelled = true; clearTimeout(timeout); };
  }, [query, isOpen]);

  if (!isOpen) return null;

  return (
    <div data-dialog-overlay="search" className="search-overlay">
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-label="Chats und Erinnerungen durchsuchen" tabIndex={-1} className="search-screen">
        <div className="search-results">
          {error && <p role="alert" className="error-notice">{error}</p>}
          {query.trim() && conversations.map(c => <button className="search-result" key={c.id} onClick={() => { onSelectConversation(c.id); onClose(); }}><MessageSquare size={19} /><span><strong>{c.title}</strong>{c.last_message && <small>{c.last_message}</small>}</span></button>)}
          {query.trim() && memories.map(m => <div className="search-result" key={m.id}><Brain size={19} /><span>{m.value}</span></div>)}
          {query.trim() && !loading && !error && !conversations.length && !memories.length && <p className="search-hint">Keine Treffer für „{query}“.</p>}
          {!query.trim() && <>

            <p className="search-hint">Durchsuche deinen Chat und deine Projekte</p>
          </>}
        </div>
        <div className="search-dock">
          <div className="search-field"><Search size={21} /><input type="search" autoFocus aria-label="Suchbegriff" placeholder="Suchen" value={query} onChange={e => setQuery(e.target.value)} />{query && <button type="button" aria-label="Suche leeren" onClick={() => setQuery('')}><X size={13} /></button>}</div>
          <button className="glass-circle search-close" onClick={onClose} aria-label="Suche schließen"><X size={25} strokeWidth={1.7} /></button>
        </div>
      </div>
    </div>
  );
};
