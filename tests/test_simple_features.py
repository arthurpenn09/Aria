"""Home search and memory extraction, with the Grok client mocked."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import database
import llm
import main
import web_search
from fastapi.testclient import TestClient


class MemoryTests(unittest.TestCase):
    def test_extract_keeps_three_and_skips_a_missing_key(self):
        payload = {'memories': [
            {'kind': 'preference', 'value': 'User likes short answers.', 'scope': 'communication'},
            {'kind': 'fact', 'value': 'User lives in Example City.', 'scope': 'general'},
            {'kind': 'fact', 'value': '  extra   spaces  ', 'scope': ''},
            {'kind': 'fact', 'value': 'This fourth fact is dropped.', 'scope': 'general'},
        ]}
        with patch.dict(os.environ, {'XAI_API_KEY': 'test-key'}, clear=False), \
             patch.object(llm, 'complete_json', AsyncMock(return_value=payload)) as model:
            memories = asyncio.run(llm.extract_durable_memories('Please remember these facts about me.', 'Noted.'))
        model.assert_awaited_once()
        self.assertEqual(len(memories), 3)
        self.assertEqual(memories[2]['value'], 'extra spaces')
        self.assertEqual(memories[2]['scope'], 'general')
        with patch.dict(os.environ, {'XAI_API_KEY': ''}, clear=False), \
             patch.object(llm, 'complete_json', AsyncMock()) as model:
            self.assertEqual(asyncio.run(llm.extract_durable_memories('Please remember this.', 'Noted.')), [])
        model.assert_not_awaited()

    def test_near_duplicate_memories_are_skipped(self):
        existing = ['User likes short answers.']
        candidates = [
            {'kind': 'preference', 'value': 'user likes short answers.', 'scope': 'general'},
            {'kind': 'fact', 'value': 'User likes short answers and lists.', 'scope': 'general'},
            {'kind': 'fact', 'value': 'User drinks tea in the morning.', 'scope': 'general'},
        ]
        kept = llm.unseen_memories(existing, candidates)
        self.assertEqual([item['value'] for item in kept], ['User drinks tea in the morning.'])


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(database, 'DB_PATH', str(Path(self.temp.name) / 'test.db'))
        self.db_patch.start()
        self.client = TestClient(main.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.db_patch.stop()
        self.temp.cleanup()

    def test_plan_is_one_call_and_results_are_capped(self):
        with patch.dict(os.environ, {'XAI_API_KEY': 'test-key'}, clear=False), \
             patch.object(web_search, 'complete_json', AsyncMock(return_value={'query': '  green tea  '})) as model:
            query = asyncio.run(web_search.plan_search_query('find green tea'))
        model.assert_awaited_once()
        self.assertEqual(query, 'green tea')
        raw = [{'title': f'Result {i}', 'url': f'https://example.com/{i}'} for i in range(8)]
        raw.append({'title': 'Ad', 'url': 'https://duckduckgo.com/y.js'})
        raw.append({'title': 'Same', 'url': 'https://example.com/0'})
        titles = [item['title'] for item in web_search.normalize_results(raw)]
        self.assertEqual(titles, [f'Result {i}' for i in range(5)])

    def test_missing_key_does_not_open_a_browser(self):
        with patch.dict(os.environ, {'XAI_API_KEY': ''}, clear=False), \
             patch.object(web_search, 'open_search_page', AsyncMock()) as browser:
            response = self.client.post('/api/search', json={'query': 'green tea'})
        self.assertEqual(response.status_code, 503)
        self.assertIn('XAI_API_KEY', response.json()['detail'])
        browser.assert_not_awaited()

    def test_search_returns_mocked_page_results(self):
        payload = {
            'query': 'green tea',
            'url': 'https://html.duckduckgo.com/html/?q=green+tea',
            'results': [{'title': 'Tea', 'url': 'https://example.com/tea', 'source': 'example.com'}],
        }
        with patch.object(main, 'run_web_search', AsyncMock(return_value=payload)):
            response = self.client.post('/api/search', json={'query': 'find green tea'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'][0]['title'], 'Tea')

    def test_chat_stores_a_memory_only_once(self):
        async def provider(history, context='', model=None):
            yield 'Noted.'
        memories = [{'kind': 'preference', 'value': 'User likes short answers.', 'scope': 'communication'}]
        with patch.object(main, 'stream_chat_completion', provider), \
             patch.object(main, 'extract_durable_memories', AsyncMock(return_value=memories)), \
             patch.object(main, 'plan_browser_command', AsyncMock(return_value=None)):
            first = self.client.post('/api/chat', json={'message': 'Please keep answers short.'})
            second = self.client.post('/api/chat', json={'message': 'Please keep answers short.'})
        self.assertEqual(first.status_code, 200)
        self.assertIn('memory_added', first.text)
        self.assertNotIn('memory_added', second.text)
        conn = database.get_db_connection()
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM memories WHERE value = ?",
                ('User likes short answers.',),
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(count, 1)
