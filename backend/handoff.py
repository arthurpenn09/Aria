"""Real, observable browser navigation and search tasks."""
import asyncio
import contextlib
import json
import os
import time
import uuid
from dataclasses import asdict, replace
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, urlencode
from playwright.async_api import async_playwright, TimeoutError as BrowserTimeout
from database import get_db_connection
from browser_intent import BrowserCommand, parse_browser_command, web_url
from browser_planner import plan_browser_command, relevant_results
from search_results import compare_prices

SCREENSHOTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data', 'handoff_screenshots'))
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
TERMINAL = ('completed', 'failed', 'cancelled')


def utcnow_str():
    return datetime.now(timezone.utc).isoformat()


def extract_clean_search_query(goal):
    command = parse_browser_command(goal, force=True)
    return command.query or goal


class HandoffEngine:
    def __init__(self):
        self._subscribers = {}
        self._active_tasks = {}
        self._playwright = None
        self._browser = None
        self._lock = asyncio.Lock()
        self._conversation_locks = {}
        self._contexts = {}
        self._idle_timers = {}

    async def init_browser(self):
        async with self._lock:
            if not self._playwright:
                self._playwright = await async_playwright().start()
            if not self._browser or not self._browser.is_connected():
                self._browser = await self._playwright.chromium.launch(headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])

    async def close(self):
        for session_id in list(self._active_tasks):
            await self.stop_session(session_id)
        for timer in self._idle_timers.values():
            timer.cancel()
        self._idle_timers.clear()
        for key in list(self._contexts):
            await self._close_context(key)
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None

    async def _close_context(self, key):
        entry = self._contexts.pop(key, None)
        if entry:
            with contextlib.suppress(Exception):
                await entry[0].close()

    def subscribe(self, session_id):
        queue = asyncio.Queue(maxsize=64)
        self._subscribers.setdefault(session_id, set()).add(queue)
        return queue

    def unsubscribe(self, session_id, queue):
        listeners = self._subscribers.get(session_id, set())
        listeners.discard(queue)
        if not listeners:
            self._subscribers.pop(session_id, None)

    async def broadcast_event(self, session_id, event):
        for queue in list(self._subscribers.get(session_id, ())):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    def approve_session(self, session_id):
        # Navigation/search do not create purchase or reservation checkpoints.
        return False

    def _update(self, session_id, **fields):
        fields['updated_at'] = utcnow_str()
        conn = get_db_connection()
        try:
            with conn:
                conn.execute('UPDATE handoff_sessions SET ' + ', '.join(f'{key} = ?' for key in fields) + ' WHERE id = ?', (*fields.values(), session_id))
        finally:
            conn.close()

    async def stop_session(self, session_id):
        task = self._active_tasks.get(session_id)
        if not task or task.done():
            return False
        # Persist before cancellation, including tasks cancelled before their first tick.
        self._update(session_id, state='cancelled', current_action='Gestoppt', result_summary='Browser-Aufgabe gestoppt.')
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        self._active_tasks.pop(session_id, None)
        await self.broadcast_event(session_id, {'event': 'session_cancelled', 'session_id': session_id, 'state': 'cancelled', 'current_action': 'Gestoppt'})
        return True

    async def stop_conversation(self, conversation_id):
        conn = get_db_connection()
        try:
            ids = [row[0] for row in conn.execute("SELECT id FROM handoff_sessions WHERE conversation_id = ? AND state IN ('running','queued','waiting_approval')", (conversation_id,))]
        finally:
            conn.close()
        count = 0
        for session_id in ids:
            if await self.stop_session(session_id):
                count += 1
            else:
                self._update(session_id, state='cancelled', current_action='Gestoppt')
        timer = self._idle_timers.pop(conversation_id, None)
        if timer:
            timer.cancel()
        await self._close_context(conversation_id)
        return count

    async def create_session(self, goal, target_url=None, preset='custom', conversation_id=None, title=None, command: Optional[BrowserCommand] = None):
        if command is None:
            conn = get_db_connection()
            try:
                history = [dict(row) for row in conn.execute('SELECT role,content FROM messages WHERE conversation_id=? ORDER BY created_at, rowid', (conversation_id,))] if conversation_id else []
                recent = [dict(row) for row in conn.execute('SELECT * FROM handoff_sessions WHERE conversation_id=? ORDER BY created_at DESC, rowid DESC LIMIT 8', (conversation_id,))] if conversation_id else []
            finally:
                conn.close()
            command = await plan_browser_command(history + [{'role': 'user', 'content': goal}], recent,
                                                 target_url or (recent[0]['target_url'] if recent else None), force=True)
        if command is None:
            raise ValueError('Please describe a website to open or a search to run.')
        if command.action in ('unsupported', 'stop', 'clarify'):
            raise ValueError(command.reply or 'Bitte eine Website öffnen oder eine Websuche beschreiben. Anmelden, Kaufen und Buchen sind hier noch nicht verfügbar.')
        url = web_url(target_url or command.url or 'https://duckduckgo.com')
        command = replace(command, url=url)
        # Serialize launches within a chat so a replacement task cannot race the old page.
        key = conversation_id or uuid.uuid4().hex
        lock = self._conversation_locks.setdefault(key, asyncio.Lock())
        async with lock:
            conn = get_db_connection()
            try:
                ids = [row[0] for row in conn.execute("SELECT id FROM handoff_sessions WHERE conversation_id = ? AND state IN ('running','queued','waiting_approval')", (conversation_id,))] if conversation_id else []
            finally:
                conn.close()
            for old in ids:
                await self.stop_session(old)
            timer = self._idle_timers.pop(key, None)
            if timer:
                timer.cancel()
            session_id = 'ho_' + uuid.uuid4().hex[:12]
            now = utcnow_str()
            host = urlparse(url).hostname
            default_title = f'Suche: {command.query[:65]}' if command.action == 'search' else f'Öffne {host}' if command.action == 'open' else f'Browser: {command.action}'
            conn = get_db_connection()
            try:
                with conn:
                    conn.execute("""INSERT INTO handoff_sessions
                        (id,conversation_id,title,goal,target_url,preset,state,current_step,total_steps,current_action,created_at,updated_at,command_data)
                        VALUES (?,?,?,?,?,?,'running',0,0,'Browser wird geöffnet…',?,?,?)""",
                        (session_id, conversation_id, title or default_title, goal, url, preset, now, now, json.dumps(asdict(command))))
            finally:
                conn.close()
            self._active_tasks[session_id] = asyncio.create_task(self.run_session(session_id, command, key))
            return session_id

    async def run_session(self, session_id, command, key):
        page = None
        preview_task = None
        screenshot_lock = asyncio.Lock()
        step_number = 0
        final_state = 'failed'

        async def screenshot(filename):
            async with screenshot_lock:
                await page.screenshot(path=os.path.join(SCREENSHOTS_DIR, filename), type='jpeg', quality=72, timeout=5000)
            return '/api/handoff/screenshots/' + filename

        async def preview():
            while True:
                try:
                    url = await screenshot(f'{session_id}_live.jpg')
                    url += f'?frame={time.time_ns()}'
                    self._update(session_id, current_screenshot_url=url)
                    await self.broadcast_event(session_id, {'event': 'screenshot', 'screenshot_url': url})
                except Exception:
                    pass
                await asyncio.sleep(1.5)

        async def record(action, description, target=None):
            nonlocal step_number
            step_number += 1
            image_url = None
            if page and not page.is_closed():
                with contextlib.suppress(Exception):
                    image_url = await screenshot(f'{session_id}_step_{step_number}.jpg')
            step = dict(id='st_' + uuid.uuid4().hex[:12], session_id=session_id, step_number=step_number,
                        action_type=action, description=description, target=target, screenshot_url=image_url,
                        status='success', created_at=utcnow_str())
            conn = get_db_connection()
            try:
                with conn:
                    conn.execute('INSERT INTO handoff_steps (' + ','.join(step) + ') VALUES (' + ','.join('?' for _ in step) + ')', tuple(step.values()))
            finally:
                conn.close()
            fields = dict(current_step=step_number, current_action=description)
            if image_url:
                fields['current_screenshot_url'] = image_url
            self._update(session_id, **fields)
            await self.broadcast_event(session_id, {'event': 'step_update', 'step': step})
            return image_url

        async def goto(url):
            response = await page.goto(url, wait_until='domcontentloaded', timeout=25000)
            if response and response.status >= 400:
                raise RuntimeError(f'Die Website antwortet mit HTTP {response.status}.')
            await page.wait_for_timeout(700)

        try:
            async with asyncio.timeout(150):
                await self.init_browser()
                cached = self._contexts.get(key)
                if cached and not cached[1].is_closed():
                    context, page = cached
                else:
                    context = await self._browser.new_context(viewport={'width': 1280, 'height': 960}, locale='de-CH', timezone_id='Europe/Zurich')
                    page = await context.new_page()
                    self._contexts[key] = (context, page)
                preview_task = asyncio.create_task(preview())
                # Known search URLs avoid typing into a cookie-blocked search box.
                search_url = self.search_url(command) if command.action == 'search' else None
                if command.action in ('open', 'search'):
                    await record('navigate', f'Öffne {urlparse(command.url).hostname}…', command.url)
                    await goto(search_url or command.url)
                    await record('navigate', 'Website geladen', page.url)
                elif page.url == 'about:blank':
                    await goto(command.url)

                # Report a challenge instead of claiming that a blocked site was opened successfully.
                async def check_page():
                    text = (await page.locator('body').inner_text(timeout=5000))[:12000].lower()
                    if any(marker in text for marker in ['enter the characters you see below', 'verify you are human', 'bestätigen sie, dass sie ein mensch', 'sorry, we just need to make sure you\'re not a robot', 'unusual traffic from your computer']):
                        raise RuntimeError('Die Website verlangt eine CAPTCHA-/Mensch-Prüfung. Die Aufgabe konnte nicht abgeschlossen werden.')
                await check_page()
                if command.action == 'search':
                    # Reject optional cookies when a site offers an explicit reject button.
                    for selector in ['#sp-cc-rejectall-link', '[aria-label="Dismiss"]']:
                        button = page.locator(selector).first
                        if await button.count() and await button.is_visible():
                            with contextlib.suppress(BrowserTimeout):
                                await button.click(timeout=2000)
                    for label in ['Reject all', 'Reject All', 'Alle ablehnen', 'Ablehnen', 'Nur notwendige Cookies', 'Decline']:
                        button = page.get_by_role('button', name=label, exact=True).first
                        if await button.count() and await button.is_visible():
                            await button.click(timeout=2000)
                            break
                    if not search_url:
                        search = None
                        for selector in ['#twotabsearchtextbox', 'input[type=search]', 'input[name=q]', 'textarea[name=q]', 'input[name=search]', 'input[placeholder*="Such" i]', 'input[placeholder*="Search" i]']:
                            candidates = page.locator(selector)
                            for index in range(min(await candidates.count(), 5)):
                                candidate = candidates.nth(index)
                                if await candidate.is_visible() and await candidate.is_editable():
                                    search = candidate
                                    break
                            if search:
                                break
                        if search is None:
                            raise RuntimeError('Auf dieser Seite wurde kein nutzbares Suchfeld gefunden.')
                        await search.fill(command.query, timeout=5000)
                        await record('type', f'Suche nach „{command.query[:100]}“', 'search')
                        await search.press('Enter', timeout=5000)
                    with contextlib.suppress(BrowserTimeout):
                        await page.wait_for_load_state('domcontentloaded', timeout=10000)
                    await page.wait_for_timeout(1800)
                    await check_page()
                elif command.action in ('scroll_down', 'scroll_up'):
                    await page.mouse.wheel(0, 650 if command.action == 'scroll_down' else -650)
                    await page.wait_for_timeout(400)
                    await record('scroll', 'Nach unten gescrollt' if command.action == 'scroll_down' else 'Nach oben gescrollt')
                elif command.action == 'back':
                    await page.go_back(wait_until='domcontentloaded', timeout=20000)
                    await record('navigate', 'Vorherige Seite geöffnet', page.url)
                elif command.action == 'forward':
                    await page.go_forward(wait_until='domcontentloaded', timeout=20000)
                    await record('navigate', 'Nächste Seite geöffnet', page.url)
                elif command.action == 'reload':
                    await page.reload(wait_until='domcontentloaded', timeout=20000)
                    await record('navigate', 'Seite neu geladen', page.url)
                results = await self.extract_results(page) if command.action == 'search' else []
                title = (await page.title())[:180] or urlparse(page.url).hostname
                if command.action == 'search':
                    await record('extract', 'Prüfe passende Ergebnisse und Preise…' if command.language == 'de' else 'Checking result relevance and prices…')
                    try:
                        results = await relevant_results(command.query, results)
                    except Exception as error:
                        raise RuntimeError('Die Ergebnisse konnten nicht zuverlässig geprüft werden.' if command.language == 'de' else 'The search results could not be reliably verified.') from error
                    if not results:
                        raise RuntimeError('Keine passenden Ergebnisse verifiziert. Bitte die Suche präzisieren oder eine andere Website versuchen.' if command.language == 'de' else 'No matching results could be verified. Try a more specific search or another website.')
                    if command.sort_by == 'price_asc':
                        results, summary = compare_prices(results, command.language)
                    else:
                        summary = f'{len(results)} passende Ergebnisse für „{command.query}“ auf {title} gefunden.' if command.language == 'de' else f'Found {len(results)} matching results for “{command.query}” on {title}.'
                else:
                    summary = f'{title} geöffnet.'
                preview_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await preview_task
                image_url = await record('finish', 'Suche abgeschlossen' if command.action == 'search' else f'{urlparse(page.url).hostname} geöffnet', page.url)
                self._update(session_id, state='completed', total_steps=step_number, result_summary=summary,
                             result_data=json.dumps(results), target_url=page.url, current_screenshot_url=image_url)
                final_state = 'completed'
                await self.broadcast_event(session_id, {'event': 'session_complete', 'summary': summary, 'results': results, 'final_screenshot': image_url})
        except asyncio.CancelledError:
            final_state = 'cancelled'
            raise
        except Exception as error:
            summary = 'Die Browser-Aufgabe hat zu lange gedauert.' if isinstance(error, TimeoutError) else str(error)[:500]
            if page and not page.is_closed():
                with contextlib.suppress(Exception):
                    await record('checkpoint', summary)
            self._update(session_id, state='failed', current_action='Aufgabe fehlgeschlagen', result_summary=summary)
            await self.broadcast_event(session_id, {'event': 'session_failed', 'error': summary})
        finally:
            if preview_task:
                preview_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await preview_task
            if final_state != 'completed':
                await self._close_context(key)
            else:
                # Reuse browser state for follow-up commands, then release idle resources.
                async def expire():
                    await asyncio.sleep(900)
                    await self._close_context(key)
                    self._idle_timers.pop(key, None)
                self._idle_timers[key] = asyncio.create_task(expire())
            self._active_tasks.pop(session_id, None)

    @staticmethod
    def search_url(command):
        host = urlparse(command.url).hostname or ''
        base = f'{urlparse(command.url).scheme}://{urlparse(command.url).netloc}'
        if host in ('amazon.de', 'www.amazon.de', 'amazon.com', 'www.amazon.com', 'amazon.co.uk', 'www.amazon.co.uk'):
            params = {'k': command.query}
            if command.sort_by == 'price_asc':
                params['s'] = 'price-asc-rank'
            return base + '/s?' + urlencode(params)
        if host in ('youtube.com', 'www.youtube.com'):
            return base + '/results?' + urlencode({'search_query': command.query})
        if host in ('duckduckgo.com', 'www.duckduckgo.com'):
            return base + '/?' + urlencode({'q': command.query})
        if host in ('google.com', 'www.google.com'):
            return base + '/search?' + urlencode({'q': command.query})
        return None

    async def extract_results(self, page):
        # Only page-visible titles, links, images and prices; no invented availability.
        return await page.evaluate('''() => {
          const groups = ['[data-component-type="s-search-result"]', 'ytd-video-renderer', '[data-testid*="product-card"]', '[data-testid*="card"]', 'article', '.listing-card', '.result', 'li.b_algo', 'div.g', 'a[href*="/vi/"]'];
          let cards = [];
          for (const selector of groups) { cards = [...document.querySelectorAll(selector)].filter(e => e.getClientRects().length); if (cards.length) break; }
          const found = [], seen = new Set();
          for (const card of cards.slice(0, 40)) {
            const heading = card.querySelector('h2,h3,#video-title,[data-testid*="title"],.title,.result__title');
            const link = heading?.closest('a[href]') || heading?.querySelector('a[href]') || card.querySelector('a[href]') || (card.matches('a[href]') ? card : null);
            const url = link?.href;
            const title = (heading?.innerText || link?.innerText || '').trim().replace(/\\s+/g,' ').slice(0,180);
            if (!url || !/^https?:/.test(url) || !title || seen.has(url)) continue;
            const text = card.innerText;
            const format = text.match(/\\b(Kindle|Taschenbuch|Paperback|Gebundenes Buch|Gebundene Ausgabe|Hardcover|Hörbuch|Audible|Audio-CD)\\b/i)?.[0];
            let price = card.querySelector('.a-price .a-offscreen,[data-testid*="price"],.price')?.textContent?.trim() || text.match(/(?:CHF|EUR|USD|€|£|\\$)\\s*\\d[\\d.,]*(?:\\s|$)|\\d[\\d.,]*\\s*(?:CHF|EUR|USD|€|£)/)?.[0]?.trim();
            // Amazon advertises 0.00 for memberships/trials before the actual
            // purchase price. Never rank that subscription teaser as a free book.
            if (price && /^[^\\d]*0(?:[.,]0+)?[^\\d]*$/.test(price) && /Kindle Unlimited|Audible|Probeabo|free trial|subscription|Mitgliedschaft/i.test(text)) {
              const purchase = text.match(/(?:oder für|or (?:buy|purchase) for)\\s*((?:CHF|EUR|USD|€|£|\\$)\\s*\\d[\\d.,]*|\\d[\\d.,]*\\s*(?:CHF|EUR|USD|€|£|\\$))/i);
              price = purchase?.[1]?.trim();
            }
            const image = card.querySelector('img');
            const imageUrl = image?.currentSrc || image?.src;
            found.push({title, url, description: text.trim().replace(/\\s+/g,' ').slice(0,700), ...(format ? {format} : {}), ...(price ? {price:price.slice(0,60)} : {}), source:location.hostname, ...(imageUrl && /^https?:/.test(imageUrl) ? {image_url:imageUrl} : {})});
            seen.add(url);
            if (found.length === 30) break;
          }
          return found;
        }''')

handoff_engine = HandoffEngine()
