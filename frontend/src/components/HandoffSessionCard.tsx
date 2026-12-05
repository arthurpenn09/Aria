import React, { useState, useEffect, useRef } from 'react';
import { Check, AlertCircle, Clock, Sparkles, Maximize2, X, ExternalLink, ChevronDown } from 'lucide-react';
import { createPortal } from 'react-dom';
import { useDialog } from './useDialog';
import type { HandoffSession, HandoffStep } from '../types';
import { approveHandoff, cancelHandoff, fetchHandoffSession } from '../api';

interface HandoffSessionCardProps {
  initialSession: HandoffSession;
  onUpdate?: () => void;
  onProgress?: (update: Partial<HandoffSession>) => void;
}

export const HandoffSessionCard: React.FC<HandoffSessionCardProps> = ({ 
  initialSession, 
  onUpdate, onProgress
}) => {
  const [session, setSession] = useState<HandoffSession>(initialSession);
  const [steps, setSteps] = useState<HandoffStep[]>(initialSession.steps || []);
  const [isExpanded, setIsExpanded] = useState(false);
  const progressRef = useDialog(isExpanded, () => setIsExpanded(false));
  const [isZoomed, setIsZoomed] = useState(false);
  const zoomRef = useDialog(isZoomed, () => setIsZoomed(false));
  const [isApproving, setIsApproving] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [error, setError] = useState('');
  const updateRef = useRef(onUpdate);
  const progressCallback = useRef(onProgress);
  useEffect(() => { progressCallback.current = onProgress; }, [onProgress]);
  useEffect(() => { updateRef.current = onUpdate; }, [onUpdate]);
  useEffect(() => {
    setSession(initialSession);
    if (initialSession.steps) setSteps(initialSession.steps);
  }, [initialSession]);

  // Load complete steps if not provided in initial session
  useEffect(() => {
    if (session.id) {
      fetchHandoffSession(session.id).then(full => {
        if (full && full.steps && full.steps.length > 0) {
          setSteps(full.steps);
        }
      }).catch(() => {});
    }
  }, [session.id]);

  // Parse domain from target URL
  const domain = React.useMemo(() => {
    try {
      const u = new URL(session.target_url);
      return u.hostname.replace('www.', '');
    } catch {
      return session.target_url;
    }
  }, [session.target_url]);

  // Connect SSE stream for live sessions
  useEffect(() => {
    if (session.state === 'completed' || session.state === 'cancelled' || session.state === 'failed') {
      return;
    }

    const sse = new EventSource(`/api/handoff/sessions/${session.id}/stream`);

    sse.onmessage = (e) => {
      try {
        const data = JSON.parse(e.data);
        if (data.event === 'initial_state' && data.session) {
          setSession(prev => ({ ...prev, ...data.session }));
          if (data.session.steps) setSteps(data.session.steps);
          progressCallback.current?.({ state: data.session.state, current_action: data.session.current_action });
          if (['completed', 'cancelled', 'failed'].includes(data.session.state)) sse.close();
        } else if (data.event === 'screenshot') {
          setSession(prev => ({ ...prev, current_screenshot_url: data.screenshot_url }));
        } else if (data.event === 'step_update') {
          const newStep: HandoffStep = data.step;
          progressCallback.current?.({ current_action: newStep.description, current_step: newStep.step_number });
          setSteps(prev => {
            const exists = prev.some(s => s.id === newStep.id);
            if (exists) return prev.map(s => s.id === newStep.id ? newStep : s);
            return [...prev, newStep];
          });
          setSession(prev => ({
            ...prev,
            current_step: newStep.step_number,
            current_action: newStep.description,
            current_screenshot_url: newStep.screenshot_url || prev.current_screenshot_url,
            cursor_x: newStep.cursor_x ?? prev.cursor_x,
            cursor_y: newStep.cursor_y ?? prev.cursor_y,
          }));
        } else if (data.event === 'waiting_approval') {
          setSession(prev => ({ ...prev, state: 'waiting_approval' }));
        } else if (data.event === 'session_complete') {
          setSession(prev => ({
            ...prev,
            state: 'completed',
            result_summary: data.summary,
            result_data: data.results,
            current_screenshot_url: data.final_screenshot || prev.current_screenshot_url,
          }));
          sse.close();
          updateRef.current?.();
        } else if (data.event === 'session_cancelled') {
          setSession(prev => ({ ...prev, state: 'cancelled' }));
          sse.close();
          updateRef.current?.();
        } else if (data.event === 'session_failed') {
          setSession(prev => ({ ...prev, state: 'failed', result_summary: data.error }));
          sse.close();
          updateRef.current?.();
        }
      } catch (err) {
        console.error('SSE parse error:', err);
      }
    };

    // EventSource reconnects automatically after temporary network interruptions.

    return () => {
      sse.close();
    };
  }, [session.id, session.state]);

  const handleApprove = async () => {
    setIsApproving(true);
    setError('');
    try {
      const result = await approveHandoff(session.id);
      if (result.status !== 'approved') throw new Error('Diese Aufgabe wartet nicht mehr auf eine Freigabe.');
      setSession(prev => ({ ...prev, state: 'running' }));
      updateRef.current?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Aktion fehlgeschlagen.');
    } finally {
      setIsApproving(false);
    }
  };

  const handleCancel = async () => {
    setIsCancelling(true);
    setError('');
    try {
      const result = await cancelHandoff(session.id);
      if (result.status !== 'cancelled') throw new Error('Diese Aufgabe ist nicht mehr aktiv.');
      setSession(prev => ({ ...prev, state: 'cancelled' }));
      updateRef.current?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Aktion fehlgeschlagen.');
    } finally {
      setIsCancelling(false);
    }
  };

  const isRunning = session.state === 'running' || session.state === 'queued';
  const isWaitingApproval = session.state === 'waiting_approval';
  const isCompleted = session.state === 'completed';
  const label = session.state === 'cancelled' ? 'Gestoppt' : session.state === 'failed' ? 'Aufgabe fehlgeschlagen' : isCompleted ? 'Abgeschlossen' : session.current_action || session.title;
  return (
    <section className="handoff-entry" aria-label={session.title}>
      <div className="handoff-preview">
        {session.current_screenshot_url ? <img className="handoff-screenshot" src={session.current_screenshot_url} alt={`Browser-Vorschau: ${domain}`} /> : <div className="handoff-placeholder"><Sparkles size={28} /><span>{isRunning ? 'Browser wird geöffnet…' : domain || 'Browser-Aufgabe'}</span></div>}
        <div className="handoff-controls">
          <button className="handoff-status" onClick={() => setIsExpanded(true)} aria-haspopup="dialog" aria-expanded={isExpanded} aria-label={`Details: ${session.title}`}>
            {isCompleted ? <Check size={18} className="success-icon" /> : isWaitingApproval || session.state === 'failed' ? <AlertCircle size={17} /> : isRunning ? <Sparkles size={17} className="working-icon" /> : <Clock size={17} />}
            <span>{label}</span>
          </button>
          <button className="handoff-control" aria-label="Browser-Vorschau vergrößern" disabled={!session.current_screenshot_url} onClick={() => setIsZoomed(true)}><Maximize2 size={20} strokeWidth={1.5} /></button>
          {(isRunning || isWaitingApproval) && <button className="handoff-control" aria-label="Aufgabe abbrechen" disabled={isCancelling} onClick={handleCancel}><X size={20} strokeWidth={1.5} /></button>}
        </div>
      </div>
      {error && <p role="alert" className="error-notice">{error}</p>}
      {isWaitingApproval && <div className="handoff-approval"><p>Deine Freigabe ist erforderlich.</p><button className="primary-button" disabled={isApproving} onClick={handleApprove}>{isApproving ? 'Wird freigegeben…' : 'Fortfahren'}</button></div>}
      {session.result_data && session.result_data.length > 0 && <div className="browser-results" aria-label="Browser-Ergebnisse">{session.result_data.map((item, index) => <a key={index} className="browser-product" href={item.url || session.target_url} target="_blank" rel="noreferrer">
        {item.image_url && <img src={item.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={e => { e.currentTarget.hidden = true; }} />}
        <span><strong>{item.title}</strong><small>{item.source}</small></span>{item.price && <b>{item.price}</b>}
      </a>)}</div>}
      {session.result_summary && <p className={`browser-outcome ${session.state === 'failed' ? 'browser-failed' : ''}`} role="status">{session.result_summary}</p>}
      {isExpanded && createPortal(<div className="sheet-overlay" data-dialog-overlay="progress" onClick={() => setIsExpanded(false)}>
        <div ref={progressRef} role="dialog" aria-modal="true" aria-label="Aufgabenfortschritt" tabIndex={-1} className="aria-sheet" onClick={e => e.stopPropagation()}>
        <div className="sheet-handle" /><div className="sheet-heading"><h2>Aufgabenfortschritt</h2><button className="sheet-close" onClick={() => setIsExpanded(false)} aria-label="Fortschritt schließen"><X size={20} /></button></div>
        <div className="sheet-body handoff-details">
        <div className="details-heading"><strong>{session.title}</strong><a href={session.target_url} target="_blank" rel="noreferrer" aria-label="Website öffnen"><ExternalLink size={17} /></a></div>
        <p>{session.result_summary || session.goal}</p>
        {steps.length === 0 && <p className="secondary">{isRunning ? 'Browser wird vorbereitet…' : 'Keine weiteren Schritte.'}</p>}
        {steps.length > 0 && <details open className="handoff-timeline"><summary>Aktionsprotokoll ({steps.length} Schritte)<ChevronDown size={16} /></summary><ol>{steps.map(step => <li key={step.id}>{step.description}</li>)}</ol></details>}
        </div></div>
      </div>, document.body)}
      {isZoomed && session.current_screenshot_url && createPortal(
        <div className="zoom-overlay" data-dialog-overlay="zoom" onClick={() => setIsZoomed(false)}>
          <div ref={zoomRef} role="dialog" aria-modal="true" aria-label="Browser-Vorschau" tabIndex={-1} className="zoom-dialog" onClick={e => e.stopPropagation()}>
            <button className="handoff-control" aria-label="Vorschau schließen" onClick={() => setIsZoomed(false)}><X size={23} /></button>
            <img src={session.current_screenshot_url} alt={`Vergrößerte Browser-Vorschau: ${domain}`} />
            <div className="zoom-status" role="status">{label}{(isRunning || isWaitingApproval) && <button className="handoff-control" aria-label="Aufgabe abbrechen" disabled={isCancelling} onClick={handleCancel}><X size={20} /></button>}</div>
          </div>
        </div>, document.body
      )}
    </section>
  );
};
