import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Cloud, Plus, Sparkles, Check, Package, Newspaper, Search } from 'lucide-react';
import type { Task, HandoffSession } from '../types';
import { fetchHome, approveTask, fetchHandoffSessions, searchWeb, type SearchHit } from '../api';

interface HomeViewProps {
  onQuickPrompt: (prompt: string) => void;
  onOpenHandoff?: () => void;
  onSelectHandoff?: (sessionId: string) => void;
}
export function HomeView({ onQuickPrompt, onOpenHandoff, onSelectHandoff }: HomeViewProps) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [handoffs, setHandoffs] = useState<HandoffSession[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [searchHits, setSearchHits] = useState<SearchHit[] | null>(null);
  const [usedQuery, setUsedQuery] = useState('');
  const runSearch = async (event: FormEvent) => {
    event.preventDefault();
    const text = searchQuery.trim();
    if (!text || searching) return;
    setSearching(true);
    setSearchError('');
    try {
      const data = await searchWeb(text);
      setUsedQuery(data.query);
      setSearchHits(data.results);
    } catch (err) {
      setSearchHits(null);
      setSearchError(err instanceof Error ? err.message : 'Suche fehlgeschlagen.');
    } finally {
      setSearching(false);
    }
  };
  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchHome(), fetchHandoffSessions()]).then(([home, sessions]) => {
      if (!cancelled) { setTasks(home.action_cards || []); setHandoffs(sessions); }
    }).catch(err => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, []);
  const approve = async (id: string) => {
    setBusy(id);
    try { await approveTask(id); const home = await fetchHome(); setTasks(home.action_cards || []); }
    catch (err) { setError(err instanceof Error ? err.message : 'Aktion fehlgeschlagen.'); }
    finally { setBusy(null); }
  };
  const running = handoffs.filter(s => ['running', 'queued', 'waiting_approval'].includes(s.state));
  // WIP: weather, delivery, and news are hardcoded examples. No live source is connected.
  return <div className="home-panels">
    {error && <p className="error-notice" role="alert">{error}</p>}
    <section className="home-panel" aria-label="Websuche">
      <div className="panel-title"><Search size={19} /><span>Websuche</span></div>
      <form className="memory-form" onSubmit={runSearch}>
        <input value={searchQuery} onChange={event => setSearchQuery(event.target.value)} aria-label="Suchanfrage" placeholder="Wonach soll gesucht werden?" />
        <button className="primary-button" type="submit" disabled={searching || !searchQuery.trim()}>{searching ? 'Sucht…' : 'Suchen'}</button>
      </form>
      {searchError && <p className="error-notice" role="alert">{searchError}</p>}
      {searchHits && <p className="panel-note">{searchHits.length ? `${searchHits.length} Ergebnisse für „${usedQuery}“.` : `Keine Treffer für „${usedQuery}“.`}</p>}
      {searchHits && searchHits.length > 0 && <div className="browser-results" aria-label="Suchergebnisse">{searchHits.map(item => <a key={item.url} className="browser-product" href={item.url} target="_blank" rel="noreferrer"><span><strong>{item.title}</strong><small>{item.source}</small></span></a>)}</div>}
    </section>
    <section className="home-panel weather-panel" aria-label="Wetter, Beispiel">
      <div className="panel-title"><Cloud size={19} /><span>Example City</span><span className="demo-badge">Beispiel</span></div>
      <div className="weather-cells">
        <div className="panel-cell"><span className="secondary">Overcast Clouds</span><strong>15°C</strong></div>
        <div className="panel-cell feels-like"><span className="secondary">Fühlt sich an wie</span><strong>14°</strong></div>
        <div className="panel-cell"><span className="secondary">Sonnenuntergang</span><strong>6:23 PM</strong></div>
      </div>
      <p className="panel-note">Beispieldaten. Es ist kein Wetterdienst verbunden.</p>
      <button className="panel-text-button" onClick={() => onQuickPrompt('Ich möchte den Standort für mein Wetter ändern.')}>Standorteinstellungen öffnen</button>
    </section>
    <section className="home-panel order-panel" aria-label="Bestellung, Beispiel">
      <div className="panel-title"><Package size={19} /><span>Beispielbestellung</span><span className="demo-badge">Beispiel</span></div>
      <p className="order-summary">Beispieldaten, keine echte Sendung. <span className="secondary">Lieferverfolgung ist nicht angebunden.</span></p>
      <div className="order-detail"><div className="order-description"><p>Example Product</p><p className="secondary">Example Post •<br />EXAMPLE-TRACKING-0000</p></div></div>
      <div className="delivery-progress"><div /></div>
      <div className="delivery-labels"><span>Ordered</span><span>Shipped</span><span>Out for<br />delivery</span><span>Delivered</span></div>
    </section>
    <section className="home-panel news-panel" aria-label="Nachrichten, Beispiel">
      <div className="panel-title"><Newspaper size={19} /><span>USD News Today</span><span className="demo-badge">Beispiel</span></div>
      <p>Beispieldaten. Es ist kein Nachrichtendienst verbunden.</p>
      <div className="panel-cell"><div className="news-heading"><span>Prelim UoM Consumer Sentiment</span><small>Pending</small></div><p className="secondary">Today, 10:00 AM ET • Medium (orange) • USD</p><p className="secondary">Forecast 47.5 • Previous 47.8</p></div>
      <div className="panel-cell"><div className="news-heading"><span>Prelim UoM Inflation Expectations</span><small>Pending</small></div><p className="secondary">Today, 10:00 AM ET • Medium (orange) • USD</p><p className="secondary">Previous 4.6%</p></div>
    </section>
    {running.map(session => <button key={session.id} className="home-panel task-panel" onClick={() => onSelectHandoff?.(session.id)}><Sparkles size={19} /><span>{session.title}<small>{session.current_action || 'Handoff aktiv'}</small></span></button>)}
    {tasks.map(task => <section className="home-panel" key={task.id}><div className="panel-title"><Sparkles size={18} /><span>{task.title}</span></div><p>{task.goal}</p><button className="panel-text-button" disabled={busy === task.id} onClick={() => approve(task.id)}><Check size={16} />{busy === task.id ? 'Wird markiert…' : 'Als erledigt markieren'}</button><p className="panel-note">Platzhalter: das markiert die Karte nur als erledigt und führt die Aufgabe nicht aus.</p></section>)}
    <button className="new-panel-button" onClick={onOpenHandoff}><Plus size={20} />Neues Panel erstellen</button>
  </div>;
}
