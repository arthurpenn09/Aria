"""Browser chat routing and actual Chromium execution against a local fixture site."""
import asyncio
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch, AsyncMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import database
import handoff
from browser_intent import parse_browser_command, BrowserCommand, web_url

class IntentTests(unittest.TestCase):
    def test_video_commands(self):
        for text in ['open amazon in your browser please', 'can you open amazon', 'öffne Amazon bitte', 'open https://www.amazon.de in the browser', 'amazon.de öffnen']:
            with self.subTest(text=text):
                result = parse_browser_command(text)
                self.assertEqual(result.action, 'open')
                self.assertEqual(result.url, 'https://www.amazon.de' if 'https://' in text or 'amazon.de' not in text else 'https://amazon.de')
        for text in ['ok stop', 'stop', 'okay, stop please', 'bitte stopp', 'cancel the task', 'stop it']:
            self.assertEqual(parse_browser_command(text).action, 'stop', text)

    def test_search_query_and_followups(self):
        for text, query in [('search amazon for frying pans', 'frying pans'), ('search for frying pans on amazon.de', 'frying pans'), ('suche auf tutti.ch nach RTX 3090', 'RTX 3090'), ('search for frying pans on http://127.0.0.1:1234', 'frying pans')]:
            command = parse_browser_command(text)
            self.assertEqual(command.action, 'search')
            self.assertEqual(command.query, query)
        self.assertEqual(parse_browser_command('open it in your browser', 'https://example.com').url, 'https://example.com')
        self.assertEqual(parse_browser_command('open it in your browser').action, 'clarify')
        self.assertEqual(parse_browser_command('scroll down', 'https://example.com').action, 'scroll_down')
        self.assertEqual(parse_browser_command('go back', 'https://example.com').action, 'back')

    def test_mentions_and_negations_do_not_execute(self):
        for text in ['I like Amazon', 'how do I open amazon?', "don't open amazon", 'öffne amazon nicht', '"open amazon"', 'stop talking about amazon', 'can you explain web browsers?']:
            self.assertIsNone(parse_browser_command(text), text)
        self.assertEqual(parse_browser_command('open amazon and buy a pan').action, 'unsupported')
        for url in ['file:///etc/passwd', 'javascript://alert(1)', 'https://user:secret@example.com']:
            with self.assertRaises(ValueError): web_url(url)

class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_GET(self):
        if self.path.startswith('/slow'): time.sleep(6)
        status = 503 if self.path.startswith('/blocked') else 200
        body = '''<html><head><title>Test Shop</title></head><body>
        <form action="/results"><input type="search" name="q"><button>Search</button></form>
        <p>Fixture shop</p><div style="height:1000px;background:linear-gradient(white,skyblue)"></div></body></html>'''
        if self.path.startswith('/results'):
            body = '''<html><head><title>Pan results</title></head><body><h1>Search results</h1>
            <article><a href="/pan"><h2>Steel frying pan</h2></a><p class="price">€29.99</p><img src="/product.svg"></article>
            <article><a href="/no-price"><h2>Pan without listed price</h2></a></article></body></html>'''
        if 'subscription-books' in self.path:
            body = '''<html><head><title>Book results</title></head><body>
            <article><a href="/book"><h2>Meditations English edition</h2></a>Kindle
              <p class="price">0,00 CHF</p>Enthalten in einer Kindle Unlimited Mitgliedschaft
              oder für 8,18 CHF kaufen</article>
            <article><a href="/trial"><h2>Meditations audio</h2></a>Audible
              <p class="price">0,00 CHF</p>im Audible-Probeabo</article>
            <article><a href="/paid"><h2>Meditations paperback</h2></a>Paperback
              <p class="price">9,99 CHF</p>Also available with an Audible free trial for 0,00 CHF</article>
            </body></html>'''
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        try: self.wfile.write(body.encode())
        except BrokenPipeError: pass

class BrowserExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(database, 'DB_PATH', str(Path(self.temp.name)/'test.db'))
        self.images_patch = patch.object(handoff, 'SCREENSHOTS_DIR', self.temp.name)
        self.db_patch.start(); self.images_patch.start(); database.init_db()
        async def verified(query, results, goal=''):
            return results
        self.relevance_patch = patch.object(handoff, 'relevant_results', verified)
        self.relevance_patch.start()
        self.engine = handoff.HandoffEngine()
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), FixtureHandler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        db = database.get_db_connection()
        with db:
            for name in ['chat-a', 'chat-b']:
                db.execute("INSERT INTO conversations (id,title,created_at,updated_at) VALUES (?,?,'2026-10-09','2026-10-09')", (name,name))
        db.close()

    async def asyncTearDown(self):
        self.relevance_patch.stop()
        await self.engine.close()
        await asyncio.to_thread(self.server.shutdown)
        self.server.server_close()
        self.images_patch.stop(); self.db_patch.stop(); self.temp.cleanup()

    def session(self, sid):
        db = database.get_db_connection()
        try: return dict(db.execute('SELECT * FROM handoff_sessions WHERE id=?', (sid,)).fetchone())
        finally: db.close()

    async def run_command(self, command, chat='chat-a'):
        sid = await self.engine.create_session('Test command', conversation_id=chat, command=command)
        queue = self.engine.subscribe(sid)
        await self.engine._active_tasks[sid]
        events = []
        while not queue.empty(): events.append(queue.get_nowait())
        self.engine.unsubscribe(sid, queue)
        return sid, events

    async def test_open_live_preview_and_followup_search(self):
        sid, events = await self.run_command(BrowserCommand('open', self.url))
        session = self.session(sid)
        self.assertEqual(session['state'], 'completed')
        self.assertEqual(json.loads(session['result_data']), [])
        self.assertTrue(any(e['event']=='screenshot' for e in events))
        self.assertTrue(Path(self.temp.name, session['current_screenshot_url'].split('/')[-1]).exists())
        page = self.engine._contexts['chat-a'][1]
        self.assertEqual(await page.locator('input').input_value(), '')  # Opening never searches.
        sid, events = await self.run_command(BrowserCommand('search', self.url, 'frying pans'))
        self.assertIs(page, self.engine._contexts['chat-a'][1])
        results = json.loads(self.session(sid)['result_data'])
        self.assertEqual(results[0]['price'], '€29.99')
        self.assertEqual(results[0]['title'], 'Steel frying pan')
        self.assertTrue(results[0]['url'].endswith('/pan'))
        self.assertIn('image_url', results[0])
        self.assertNotIn('price', results[1])
        self.assertEqual(events[-1]['event'], 'session_complete')

    async def test_cancel_while_navigating_and_chat_isolation(self):
        await self.run_command(BrowserCommand('open', self.url), 'chat-b')
        sid = await self.engine.create_session('Slow page', conversation_id='chat-a', command=BrowserCommand('open', self.url+'/slow'))
        queue = self.engine.subscribe(sid)
        while not self.engine._contexts.get('chat-a'): await asyncio.sleep(.02)
        await asyncio.sleep(.2)
        self.assertEqual(await self.engine.stop_conversation('chat-a'), 1)
        self.assertEqual(self.session(sid)['state'], 'cancelled')
        self.assertNotIn('chat-a', self.engine._contexts)
        self.assertIn('chat-b', self.engine._contexts)
        self.assertNotIn(sid, self.engine._active_tasks)
        events = []
        while not queue.empty(): events.append(queue.get_nowait()['event'])
        self.assertIn('session_cancelled', events)
        self.assertNotIn('session_complete', events)

    async def test_http_failure_and_browser_start_failure(self):
        sid, events = await self.run_command(BrowserCommand('open', self.url+'/blocked'))
        self.assertEqual(self.session(sid)['state'], 'failed')
        self.assertIn('HTTP 503', self.session(sid)['result_summary'])
        self.assertEqual(events[-1]['event'], 'session_failed')
        with patch.object(self.engine, 'init_browser', AsyncMock(side_effect=RuntimeError('Browser unavailable'))):
            sid, events = await self.run_command(BrowserCommand('open', self.url))
        self.assertEqual(self.session(sid)['state'], 'failed')
        self.assertNotIn(sid, self.engine._active_tasks)

    async def test_immediate_cancellation(self):
        sid = await self.engine.create_session('Open', conversation_id='chat-a', command=BrowserCommand('open', self.url))
        self.assertTrue(await self.engine.stop_session(sid))
        self.assertEqual(self.session(sid)['state'], 'cancelled')
        self.assertNotIn(sid, self.engine._active_tasks)
