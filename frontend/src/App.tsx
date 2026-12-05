import { useState, useEffect, useRef, useCallback } from 'react';
import type { FormEvent, ChangeEvent } from 'react';
import { 
  Search, 
  Plus, 
  Mic, 
  ArrowUp, 
  X, 
  Paperclip,
  Sparkles,
  MessageSquarePlus,
  FolderOpen
} from 'lucide-react';
import type { Message, HandoffSession } from './types';
import { 
  fetchConversations, 
  fetchConversation, 
  createConversation,
  transcribeAudio, 
  uploadAttachment,
  fetchHandoffSession,
  readChatEvents
} from './api';
import { SkyCanvas } from './components/SkyCanvas';
import { SearchModal } from './components/SearchModal';
import { SettingsModal } from './components/SettingsModal';
import { HomeView } from './components/HomeView';
import { HandoffSessionCard } from './components/HandoffSessionCard';
import { HandoffModal } from './components/HandoffModal';

export function App() {
  const [activeTab, setActiveTab] = useState<'home' | 'chat' | 'projekte'>('chat');
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [streamingReply, setStreamingReply] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const streamingRef = useRef(false);
  const streamControllerRef = useRef<AbortController | null>(null);
  const conversationRef = useRef<string | null>(null);
  const loadVersionRef = useRef(0);
  const pinnedToBottomRef = useRef(true);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [today] = useState(() => new Date().toISOString());

  // Modals state
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [isHandoffOpen, setIsHandoffOpen] = useState(false);
  const [isAttachMenuOpen, setIsAttachMenuOpen] = useState(false);
  const [activeHandoffSessions, setActiveHandoffSessions] = useState<HandoffSession[]>([]);

  // Voice recording state
  const [isRecording, setIsRecording] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);

  // Attachments state
  const [attachedFiles, setAttachedFiles] = useState<{ id: string; filename: string; url: string }[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Tab capsule indicator refs
  const homeTabRef = useRef<HTMLButtonElement>(null);
  const chatTabRef = useRef<HTMLButtonElement>(null);
  const projTabRef = useRef<HTMLButtonElement>(null);
  const [indicatorStyle, setIndicatorStyle] = useState<{ left: number; width: number }>({ left: 74, width: 68 });

  const mainScrollRef = useRef<HTMLElement>(null);

  const scrollToBottom = (smooth = true) => {
    if (mainScrollRef.current) {
      mainScrollRef.current.scrollTo({
        top: mainScrollRef.current.scrollHeight,
        behavior: smooth ? 'smooth' : 'auto',
      });
    }
  };

  useEffect(() => {
    if (pinnedToBottomRef.current && activeTab === 'chat') scrollToBottom(false);
  }, [messages, streamingReply, activeHandoffSessions, activeTab]);

  useEffect(() => {
    const textarea = inputRef.current;
    if (!textarea) return;
    textarea.style.height = '19px';
    textarea.style.height = `${Math.min(textarea.scrollHeight, 120)}px`;
  }, [input]);

  useEffect(() => {
    pinnedToBottomRef.current = true;
    const frame = requestAnimationFrame(() => {
      if (activeTab === 'chat') scrollToBottom(false);
      else mainScrollRef.current?.scrollTo({ top: 0, behavior: 'instant' });
    });
    document.title = `${activeTab === 'home' ? 'Startseite' : activeTab === 'chat' ? 'Chat' : 'Projekte'} · Aria`;
    return () => cancelAnimationFrame(frame);
  }, [activeTab]);

  // Follow the visual viewport so the composer remains above mobile keyboards.
  useEffect(() => {
    const viewport = window.visualViewport;
    const resize = () => {
      const height = viewport?.height ?? window.innerHeight;
      document.documentElement.style.setProperty('--app-height', `${height}px`);
      document.documentElement.classList.toggle('keyboard-open', window.innerHeight - height > 120);
      document.documentElement.style.setProperty('--app-top', `${viewport?.offsetTop ?? 0}px`);
      requestAnimationFrame(() => {
        if (pinnedToBottomRef.current && mainScrollRef.current?.querySelector('.chat-content')) scrollToBottom(false);
      });
    };
    resize();
    viewport?.addEventListener('resize', resize);
    viewport?.addEventListener('scroll', resize);
    window.addEventListener('resize', resize);
    return () => {
      viewport?.removeEventListener('resize', resize);
      viewport?.removeEventListener('scroll', resize);
      window.removeEventListener('resize', resize);
    };
  }, []);

  useEffect(() => () => {
    streamControllerRef.current?.abort();
    if (mediaRecorderRef.current?.state !== 'inactive') mediaRecorderRef.current?.stop();
    mediaRecorderRef.current?.stream.getTracks().forEach(track => track.stop());
  }, []);

  // Recalculate indicator position on tab change or window resize
  const updateIndicator = useCallback(() => {
    let targetRef: HTMLButtonElement | null = null;
    if (activeTab === 'home') targetRef = homeTabRef.current;
    else if (activeTab === 'chat') targetRef = chatTabRef.current;
    else if (activeTab === 'projekte') targetRef = projTabRef.current;

    if (targetRef && targetRef.offsetWidth > 0) {
      setIndicatorStyle({
        left: targetRef.offsetLeft,
        width: targetRef.offsetWidth,
      });
    }
  }, [activeTab]);

  useEffect(() => {
    updateIndicator();
    const timer = setTimeout(updateIndicator, 50);
    window.addEventListener('resize', updateIndicator);
    const observer = new ResizeObserver(updateIndicator);
    if (homeTabRef.current?.parentElement) observer.observe(homeTabRef.current.parentElement);
    document.fonts.ready.then(updateIndicator);
    return () => {
      clearTimeout(timer);
      window.removeEventListener('resize', updateIndicator);
      observer.disconnect();
    };
  }, [updateIndicator]);

  const refreshConversations = async () => {
    const convs = await fetchConversations();
    return convs;
  };

  const selectConversation = (id: string) => {
    if (id === conversationRef.current && !streamingRef.current) {
      setActiveTab('chat');
      setError('');
      return;
    }
    streamControllerRef.current?.abort();
    streamingRef.current = false;
    setIsStreaming(false);
    setStreamingReply('');
    setMessages([]);
    setActiveHandoffSessions([]);
    setError('');
    conversationRef.current = id;
    setActiveConvId(id);
    setActiveTab('chat');
    pinnedToBottomRef.current = true;
  };

  useEffect(() => {
    let cancelled = false;
    refreshConversations().then(convs => {
      if (!cancelled && !conversationRef.current && !streamingRef.current && convs.length) {
        conversationRef.current = convs[0].id;
        setActiveConvId(convs[0].id);
      }
    }).catch(err => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!activeConvId || streamingRef.current) return;
    const version = ++loadVersionRef.current;
    let cancelled = false;
    fetchConversation(activeConvId).then(conv => {
      if (cancelled || version !== loadVersionRef.current || streamingRef.current) return;
      setMessages(conv.messages || []);
      setActiveHandoffSessions(conv.handoff_sessions || []);
    }).catch(err => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, [activeConvId]);

  const handleLaunchHandoff = async (sessionId: string) => {
    try {
      const ho = await fetchHandoffSession(sessionId);
      if (ho.conversation_id && ho.conversation_id !== conversationRef.current) {
        selectConversation(ho.conversation_id);
      }
      setActiveHandoffSessions(prev => [ho, ...prev.filter(x => x.id !== ho.id)]);
      setActiveTab('chat');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Browser-Aufgabe konnte nicht geladen werden.');
    }
  };

  const handleNewChat = async () => {
    try {
      const res = await createConversation('Neuer Chat');
      selectConversation(res.id);
      setInput('');
      setAttachedFiles([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Chat konnte nicht erstellt werden.');
    }
  };

  // Keyboard shortcut Cmd/Ctrl + K for search
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        setIsSearchOpen(prev => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const toggleRecording = async () => {
    if (isRecording) {
      if (mediaRecorderRef.current?.state !== 'inactive') mediaRecorderRef.current?.stop();
      setIsRecording(false);
      return;
    }
    let stream: MediaStream | undefined;
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
        throw new Error('Diktat benötigt einen unterstützten Browser und eine HTTPS-Verbindung.');
      }
      setError('');
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      audioChunksRef.current = [];
      const recorder = new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      recorder.ondataavailable = e => {
        if (e.data.size) audioChunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stream?.getTracks().forEach(t => t.stop());
        setIsRecording(false);
        setIsTranscribing(true);
        try {
          const result = await transcribeAudio(new Blob(audioChunksRef.current, { type: recorder.mimeType }));
          if (result.text) setInput(prev => prev ? `${prev} ${result.text}` : result.text);
          else setError('Keine Sprache erkannt. Bitte erneut versuchen.');
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Diktat fehlgeschlagen.');
        } finally {
          setIsTranscribing(false);
        }
      };
      recorder.start();
      setIsRecording(true);
    } catch (err) {
      stream?.getTracks().forEach(t => t.stop());
      setError(err instanceof Error ? err.message : 'Mikrofon konnte nicht gestartet werden.');
    }
  };

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    if (!files.length) return;
    setError('');
    setIsUploading(true);
    try {
      for (const file of files) {
        const res = await uploadAttachment(file);
        setAttachedFiles(prev => [...prev, { id: res.id, filename: res.filename, url: res.url }]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload fehlgeschlagen.');
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleSendMessage = async (e?: FormEvent) => {
    e?.preventDefault();
    const draft = input.trim();
    if ((!draft && !attachedFiles.length) || streamingRef.current || isUploading || isRecording || isTranscribing) return;
    const text = draft || 'Bitte sieh dir die angehängten Dateien an.';
    const files = [...attachedFiles];
    const requestConversation = conversationRef.current;
    const controller = new AbortController();
    streamControllerRef.current = controller;
    streamingRef.current = true;
    ++loadVersionRef.current;
    setActiveTab('chat');
    setError('');
    setInput('');
    setIsStreaming(true);
    setStreamingReply('');
    setAttachedFiles([]);
    pinnedToBottomRef.current = true;
    const tempId = `temp_${Date.now()}`;
    setMessages(prev => [...prev, {
      id: tempId,
      conversation_id: requestConversation || '',
      role: 'user', content: text,
      attachments: files,
      created_at: new Date().toISOString(),
    }]);
    let accepted = false;
    let assignedConvId = requestConversation;
    let currentReply = '';
    let complete = false;
    const seenHandoffs = new Set<string>();
    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({ conversation_id: requestConversation, message: text, attachment_ids: files.map(f => f.id) }),
      });
      for await (const ev of readChatEvents(response)) {
        if (controller.signal.aborted) return;
        if (ev.type === 'init' && ev.conversation_id) {
          accepted = true;
          assignedConvId = ev.conversation_id;
          conversationRef.current = assignedConvId;
          setActiveConvId(assignedConvId);
        }
        if (ev.handoff_id && !seenHandoffs.has(ev.handoff_id)) {
          seenHandoffs.add(ev.handoff_id);
          fetchHandoffSession(ev.handoff_id).then(ho => {
            if (!controller.signal.aborted) setActiveHandoffSessions(prev => [ho, ...prev.filter(x => x.id !== ho.id)]);
          }).catch(err => { if (!controller.signal.aborted) setError(err.message); });
        }
        if (ev.type === 'token') {
          currentReply += ev.token || '';
          setStreamingReply(currentReply);
        }
        if (ev.type === 'error') throw new Error(ev.error || 'Antwort fehlgeschlagen.');
        if (ev.type === 'done') complete = true;
      }
      if (!complete) throw new Error('Die Verbindung wurde unterbrochen. Bitte erneut versuchen.');
      if (assignedConvId) {
        const conv = await fetchConversation(assignedConvId);
        if (!controller.signal.aborted) {
          setMessages(conv.messages || []);
          setActiveHandoffSessions(conv.handoff_sessions || []);
          setStreamingReply('');
        }
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(err instanceof Error ? err.message : 'Verbindungsfehler.');
      if (!accepted) {
        setMessages(prev => prev.filter(m => m.id !== tempId));
        setInput(draft);
        setAttachedFiles(files);
      } else if (currentReply) {
        setMessages(prev => [...prev, {
          id: `partial_${Date.now()}`, conversation_id: assignedConvId || '',
          role: 'assistant', content: currentReply, created_at: new Date().toISOString(),
        }]);
      }
      setStreamingReply('');
    } finally {
      if (streamControllerRef.current === controller) {
        streamingRef.current = false;
        setIsStreaming(false);
        streamControllerRef.current = null;
      }
    }
  };

  const timeline = [
    ...messages.map(message => ({ kind: 'message' as const, item: message, time: message.created_at })),
    ...activeHandoffSessions.map(session => ({ kind: 'handoff' as const, item: session, time: session.created_at })),
  ].sort((a, b) => new Date(a.time).getTime() - new Date(b.time).getTime());

  return (
    <div className={`app-shell${isSearchOpen ? ' search-open' : ''}`}>
      <SkyCanvas />
      <header className="app-header">
        <button type="button" className="nav-action glass-circle"
          onClick={() => activeTab === 'home' ? setIsHandoffOpen(true) : setIsSearchOpen(true)}
          aria-label={activeTab === 'home' ? 'Neues Panel erstellen' : 'Chats und Erinnerungen durchsuchen'}>
          {activeTab === 'home' ? <Plus size={22} /> : <Search size={19} strokeWidth={2.4} />}
        </button>
        <nav aria-label="Hauptnavigation" className="nav-capsule">
          <span className="nav-indicator" style={{ left: indicatorStyle.left, width: indicatorStyle.width }} />
          <button ref={homeTabRef} aria-current={activeTab === 'home' ? 'page' : undefined} onClick={() => setActiveTab('home')}>Startseite</button>
          <button ref={chatTabRef} aria-current={activeTab === 'chat' ? 'page' : undefined} onClick={() => setActiveTab('chat')}>Chat</button>
          <button ref={projTabRef} aria-current={activeTab === 'projekte' ? 'page' : undefined} onClick={() => setActiveTab('projekte')}>Projekte</button>
        </nav>
        <button type="button" className="avatar-button" aria-label="Einstellungen" onClick={() => setIsSettingsOpen(true)}>U</button>
      </header>

      <main ref={mainScrollRef} className={`app-main view-${activeTab}`} onScroll={() => {
        const el = mainScrollRef.current;
        if (el) pinnedToBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      }}>
        {activeTab === 'chat' && (
          <div className="chat-content">
            {messages.length === 0 && <div className="message-row assistant-row"><div className="assistant-bubble">Was kann ich für dich tun?</div></div>}
            {timeline.map((entry, index) => (
              <div className="timeline-entry" key={`${entry.kind}-${entry.item.id}`}>
                {(index === 0 || new Date(entry.time).toDateString() !== new Date(timeline[index - 1].time).toDateString()) && (
                  <div className="chat-date">{new Intl.DateTimeFormat('de-CH', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date(entry.time || today))}</div>
                )}
                {entry.kind === 'message' ? (
                  <div className={`message-row ${entry.item.role === 'user' ? 'user-row' : 'assistant-row'}`}>
                    <div className={entry.item.role === 'user' ? 'user-bubble' : 'assistant-bubble'}>{entry.item.content}</div>
                    {entry.item.attachments?.map(file => (
                      <a key={file.id} href={file.url} target="_blank" rel="noreferrer" className="attachment-link"><Paperclip size={15} /><span>{file.filename}</span></a>
                    ))}
                  </div>
                ) : (
                  <HandoffSessionCard initialSession={entry.item} onProgress={update => setActiveHandoffSessions(prev => prev.map(item => item.id === entry.item.id ? { ...item, ...update } : item))} onUpdate={() => {
                    fetchHandoffSession(entry.item.id).then(updated => {
                      setActiveHandoffSessions(prev => prev.map(x => x.id === updated.id ? updated : x));
                    }).catch(err => setError(err.message));
                  }} />
                )}
              </div>
            ))}
            {activeHandoffSessions.some(session => ['running', 'queued'].includes(session.state)) && <div className="handoff-caption" role="status">{activeHandoffSessions.find(session => ['running', 'queued'].includes(session.state))?.current_action || 'Aria arbeitet im Browser…'}</div>}
            {isStreaming && !streamingReply && <div className="typing-indicator" role="status" aria-label="Aria antwortet"><i /><i /><i /></div>}
            {streamingReply && <div className="message-row assistant-row"><div className="assistant-bubble">{streamingReply}<span className="stream-caret" /></div></div>}
          </div>
        )}
        {activeTab === 'home' && <HomeView onQuickPrompt={prompt => { setInput(prompt); setActiveTab('chat'); }} onOpenHandoff={() => setIsHandoffOpen(true)} onSelectHandoff={handleLaunchHandoff} />}
        {activeTab === 'projekte' && (
          <div className="projects-view">
            <div className="section-heading"><h1>Projekte</h1><button className="glass-circle" aria-label="Neues Projekt" onClick={() => { setInput('Hilf mir, ein neues Projekt zu planen.'); setActiveTab('chat'); }}><Plus size={22} /></button></div>
            <p className="example-note">Beispielkarten. Projekte lassen sich noch nicht anlegen oder speichern.</p>
            {[
              ['Life Operating System', 'Beispiel. Noch nicht gespeichert.'],
              ['Example Project', 'Beispiel. Noch nicht gespeichert.'],
              ['Aria', 'Beispiel. Noch nicht gespeichert.'],
            ].map(([title, description]) => <button className="project-card" key={title} onClick={() => { setInput(`Lass uns an meinem Projekt „${title}“ weiterarbeiten.`); setActiveTab('chat'); }}><FolderOpen size={22} /><span><strong>{title}</strong><small>{description}</small></span></button>)}
          </div>
        )}
      </main>

      <footer className="composer-dock">
        {error && <div role="alert" className="error-notice"><span>{error}</span><button type="button" onClick={() => setError('')} aria-label="Fehlermeldung schließen"><X size={16} /></button></div>}
        {(isUploading || isTranscribing) && <p role="status" className="composer-status">{isUploading ? 'Datei wird hochgeladen…' : 'Diktat wird transkribiert…'}</p>}
        {attachedFiles.length > 0 && <div className="attachment-previews">{attachedFiles.map(file => <div className="attachment-link" key={file.id}><Paperclip size={14} /><span>{file.filename}</span><button type="button" aria-label={`Anhang ${file.filename} entfernen`} onClick={() => setAttachedFiles(prev => prev.filter(f => f.id !== file.id))}><X size={14} /></button></div>)}</div>}
        {isAttachMenuOpen && <>
          <button type="button" className="menu-dismiss" aria-label="Menü schließen" onClick={() => setIsAttachMenuOpen(false)} />
          <div className="attachment-menu" role="menu">
            <button type="button" role="menuitem" onClick={() => { fileInputRef.current?.click(); setIsAttachMenuOpen(false); }}><Paperclip size={19} />Datei anhängen</button>
            <button type="button" role="menuitem" onClick={() => { setIsHandoffOpen(true); setIsAttachMenuOpen(false); }}><Sparkles size={19} />Handoff Browser-Agent</button>
            <button type="button" role="menuitem" onClick={() => { handleNewChat(); setIsAttachMenuOpen(false); }}><MessageSquarePlus size={19} />Neuer Chat</button>
          </div>
        </>}
        <form onSubmit={handleSendMessage} className="aria-composer">
          <input type="file" multiple ref={fileInputRef} onChange={handleFileChange} className="hidden" aria-label="Dateien anhängen" />
          <textarea ref={inputRef} rows={1} aria-label="Nachricht an Aria" value={input} onChange={e => setInput(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && window.matchMedia('(pointer: fine)').matches) { e.preventDefault(); handleSendMessage(); }
            }}
            placeholder={isRecording ? 'Sprachaufnahme läuft…' : 'Aria eine Nachricht senden'} readOnly={isStreaming} className="composer-input" />
          <div className="composer-actions">
            <button type="button" className="composer-icon" aria-label="Anhang hinzufügen" aria-expanded={isAttachMenuOpen} disabled={isUploading || isStreaming} onClick={() => setIsAttachMenuOpen(v => !v)}><Plus size={22} strokeWidth={1.5} /></button>
            {!isRecording && (input.trim() || attachedFiles.length > 0) ? (
              <button type="submit" className="send-button" disabled={isStreaming || isUploading || isTranscribing} onPointerDown={e => e.preventDefault()} aria-label="Senden"><ArrowUp size={22} strokeWidth={1.8} /></button>
            ) : (
              <button type="button" className={`composer-icon ${isRecording ? 'recording' : ''}`} onClick={toggleRecording} disabled={isStreaming || isTranscribing} aria-pressed={isRecording} aria-label={isRecording ? 'Aufnahme stoppen' : 'Diktat starten'}><Mic size={19} strokeWidth={1.7} /></button>
            )}
          </div>
        </form>
        <div className="composer-disclaimer">Aria ist eine KI und kann Fehler machen.</div>
      </footer>

      <SearchModal isOpen={isSearchOpen} onClose={() => setIsSearchOpen(false)} onSelectConversation={selectConversation} />
      <SettingsModal isOpen={isSettingsOpen} onClose={() => setIsSettingsOpen(false)} onNewChat={handleNewChat} />
      <HandoffModal isOpen={isHandoffOpen} onClose={() => setIsHandoffOpen(false)} conversationId={activeConvId} onSessionLaunched={handleLaunchHandoff} />
    </div>
  );
}

export default App;
