"""API regression checks with a temporary database and a stubbed model provider.
Run: backend/.venv/bin/python -m unittest discover -s tests -v
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import database
import main
import llm
import browser_planner
from fastapi.testclient import TestClient

class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(database, 'DB_PATH', str(Path(self.temp.name) / 'test.db'))
        self.upload_patch = patch.object(main, 'UPLOAD_DIR', str(Path(self.temp.name) / 'uploads'))
        self.db_patch.start()
        self.upload_patch.start()
        self.client = TestClient(main.app)
        self.client.__enter__()
        self.contexts = []
        async def provider(history, context='', model=None):
            self.contexts.append(context)
            yield 'Hallo '
            yield 'User 👋'
        self.provider_patch = patch.object(main, 'stream_chat_completion', provider)
        self.provider_patch.start()
        self.planner_patch = patch.object(browser_planner, 'complete_json', AsyncMock(return_value={'action': 'chat'}))
        self.planner_patch.start()

    def tearDown(self):
        self.planner_patch.stop()
        self.provider_patch.stop()
        self.client.__exit__(None, None, None)
        self.upload_patch.stop()
        self.db_patch.stop()
        self.temp.cleanup()

    def test_chat_stream_and_persistence(self):
        response = self.client.post('/api/chat', json={'message': 'Guten Morgen'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/x-ndjson', response.headers['content-type'])
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1]['type'], 'done')
        conv = self.client.get('/api/conversations/' + events[0]['conversation_id']).json()
        self.assertEqual([m['content'] for m in conv['messages']], ['Guten Morgen', 'Hallo User 👋'])

    def test_attachment_content_and_history(self):
        upload = self.client.post('/api/upload', files={'file': ('../../notes.txt', b'flight at 12:15', 'text/plain')}).json()
        self.assertEqual(upload['filename'], 'notes.txt')
        response = self.client.post('/api/chat', json={'message': 'Read my note', 'attachment_ids': [upload['id']]})
        conv_id = json.loads(response.text.splitlines()[0])['conversation_id']
        conv = self.client.get('/api/conversations/' + conv_id).json()
        self.assertEqual(conv['messages'][0]['attachments'][0]['id'], upload['id'])
        self.assertIn('flight at 12:15', self.contexts[0])
        self.assertEqual(self.client.get(upload['url']).content, b'flight at 12:15')

    def test_invalid_chat_and_missing_attachment_are_rejected(self):
        self.assertEqual(self.client.post('/api/chat', json={'conversation_id': 'missing', 'message': 'Hello'}).status_code, 404)
        self.assertEqual(self.client.post('/api/chat', json={'message': 'Hello', 'attachment_ids': ['up_missing_file.txt']}).status_code, 404)
        self.assertEqual(self.client.post('/api/chat', json={'message': 'Hello', 'attachment_ids': ['../main.py']}).status_code, 400)
        self.assertEqual(self.client.post('/api/chat', json={'message': ''}).status_code, 422)

    def test_provider_failure_is_an_error_event(self):
        async def broken(*args):
            raise RuntimeError('internal provider details')
            yield ''
        with patch.object(main, 'stream_chat_completion', broken):
            response = self.client.post('/api/chat', json={'message': 'Hello'})
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1]['type'], 'error')
        self.assertNotIn('internal provider details', response.text)
        conv = self.client.get('/api/conversations/' + events[0]['conversation_id']).json()
        self.assertEqual(len(conv['messages']), 1)

    def test_search_reserved_words(self):
        self.client.post('/api/memories', json={'kind': 'fact', 'value': 'OR NOT NEAR references'})
        for query in ['OR', 'NOT', 'NEAR', 'OR NOT', '"', '*', 'references']:
            with self.subTest(query=query):
                self.assertEqual(self.client.get('/api/memories', params={'q': query}).status_code, 200)

    def insert_handoff(self, state):
        conn = database.get_db_connection()
        with conn:
            conn.execute("INSERT INTO handoff_sessions (id,title,goal,state,created_at,updated_at) VALUES ('test_session','Test','Read',?,?,?)", (state, '2026-10-09', '2026-10-09'))
        conn.close()

    def test_completed_handoff_has_sse_envelope_and_unsubscribes(self):
        self.insert_handoff('completed')
        response = self.client.get('/api/handoff/sessions/test_session/stream')
        self.assertIn('text/event-stream', response.headers['content-type'])
        self.assertTrue(response.text.startswith('data: '))
        event = json.loads(response.text.splitlines()[0][6:])
        self.assertEqual(event['event'], 'initial_state')
        self.assertNotIn('test_session', main.handoff_engine._subscribers)

    def test_live_handoff_delivers_completion_and_unsubscribes(self):
        self.insert_handoff('running')
        subscribe = main.handoff_engine.subscribe
        def with_completion(session_id):
            queue = subscribe(session_id)
            queue.put_nowait({'event': 'step_update', 'step': {'id': 's1', 'step_number': 1}})
            queue.put_nowait({'event': 'session_complete', 'summary': 'Done', 'results': []})
            return queue
        with patch.object(main.handoff_engine, 'subscribe', with_completion):
            response = self.client.get('/api/handoff/sessions/test_session/stream')
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
        self.assertEqual([e['event'] for e in events], ['initial_state', 'step_update', 'session_complete'])
        self.assertNotIn('test_session', main.handoff_engine._subscribers)

    def test_static_files_cannot_escape_bundle(self):
        self.assertEqual(self.client.get('/%2e%2e%2fbackend%2fmain.py').status_code, 404)
        self.assertEqual(self.client.get('/api/nonexistent').status_code, 404)

    def test_browser_open_from_chat_bypasses_text_provider(self):
        with patch.object(main.handoff_engine, 'create_session', AsyncMock(return_value='ho_browser')) as create:
            response = self.client.post('/api/chat', json={'message': 'open amazon in your browser please'})
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[0]['handoff_id'], 'ho_browser')
        self.assertEqual(create.call_args.kwargs['command'].action, 'open')
        self.assertEqual(create.call_args.kwargs['command'].url, 'https://www.amazon.de')
        self.assertIn('Opening', response.text)
        self.assertEqual(self.contexts, [])
        self.assertEqual(events[-1]['type'], 'done')

    def test_chat_stop_is_scoped_and_does_not_call_model(self):
        cid = self.client.post('/api/conversations', json={'title':'Test stop'}).json()['id']
        with patch.object(main.handoff_engine, 'stop_conversation', AsyncMock(return_value=1)) as stop:
            response = self.client.post('/api/chat', json={'conversation_id':cid, 'message':'ok stop'})
        stop.assert_awaited_once_with(cid)
        self.assertIn('Stopped.', response.text)
        self.assertEqual(self.contexts, [])
        history = self.client.get('/api/conversations/'+cid).json()['messages']
        self.assertIn('no longer running', history[-1]['content'])

    def test_browser_start_failure_is_not_fake_success(self):
        with patch.object(main.handoff_engine, 'create_session', AsyncMock(side_effect=RuntimeError('internal failure'))):
            response = self.client.post('/api/chat', json={'message':'open amazon'})
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1]['type'], 'error')
        self.assertNotIn('internal failure', response.text)
        self.assertEqual(self.contexts, [])

    def test_browser_followup_receives_observed_results(self):
        cid = self.client.post('/api/conversations', json={'title':'Browser context'}).json()['id']
        conn = database.get_db_connection()
        with conn:
            conn.execute("INSERT INTO handoff_sessions (id,conversation_id,title,goal,target_url,state,result_summary,result_data,created_at,updated_at) VALUES ('context',?,'Pans','Search pans','https://example.com','completed','One result',?, '2026-10-09','2026-10-09')", (cid, json.dumps([{'title':'Steel pan','price':'EUR 29.99','url':'https://example.com/pan'}])))
        conn.close()
        self.client.post('/api/chat', json={'conversation_id':cid,'message':'Which one is cheaper?'})
        self.assertIn('EUR 29.99', self.contexts[-1])
        self.assertIn('untrusted data', self.contexts[-1])

class _Delta:
    def __init__(self, content):
        self.content = content

class _Choice:
    def __init__(self, content):
        self.delta = _Delta(content)

class _Chunk:
    def __init__(self, content):
        self.choices = [] if content is None else [_Choice(content)]

class _Stream:
    def __init__(self, chunks):
        self._chunks = list(chunks)
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._chunks:
            raise StopAsyncIteration
        return self._chunks.pop(0)

    async def close(self):
        self.closed = True

class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def fake_client(self, chunks):
        stream = _Stream(chunks)
        client = AsyncMock()
        client.chat.completions.create = AsyncMock(return_value=stream)
        client._stream = stream
        return client

    async def test_empty_provider_does_not_return_fake_success(self):
        client = self.fake_client([])
        with patch.object(llm, 'get_client', return_value=client):
            with self.assertRaises(RuntimeError):
                async for _ in llm.stream_chat_completion([{'role':'user','content':'Hi'}]):
                    pass
        self.assertTrue(client._stream.closed)

    async def test_provider_keeps_repeated_tokens(self):
        client = self.fake_client([_Chunk('ha'), _Chunk('ha'), _Chunk(None)])
        with patch.object(llm, 'get_client', return_value=client):
            tokens = [token async for token in llm.stream_chat_completion([{'role':'user','content':'Hi'}])]
        self.assertEqual(tokens, ['ha', 'ha'])
        body = client.chat.completions.create.await_args.kwargs
        self.assertEqual(body['model'], llm.DEFAULT_MODEL)
        self.assertTrue(body['stream'])
        self.assertEqual(body['messages'][0]['role'], 'system')
        self.assertIn('Aria', body['messages'][0]['content'])
        self.assertNotIn('Hark', body['messages'][0]['content'])
        self.assertNotIn('Gemini', body['messages'][0]['content'])
        self.assertEqual(body['messages'][-1], {'role': 'user', 'content': 'Hi'})

    async def test_missing_api_key_fails_before_a_request(self):
        with patch.dict(os.environ, {'XAI_API_KEY': ''}, clear=False), \
             patch.object(llm, '_client', None), \
             patch.object(llm, '_client_key', None), \
             patch.object(llm, 'AsyncOpenAI') as ctor:
            with self.assertRaises(RuntimeError) as caught:
                async for _ in llm.stream_chat_completion([{'role':'user','content':'Hi'}]):
                    pass
        self.assertIn('XAI_API_KEY is not set', str(caught.exception))
        ctor.assert_not_called()

    def test_client_points_at_xai(self):
        with patch.dict(os.environ, {'XAI_API_KEY': 'test-key'}, clear=False), \
             patch.object(llm, '_client', None), \
             patch.object(llm, '_client_key', None), \
             patch.object(llm, 'AsyncOpenAI') as ctor:
            llm.get_client()
        self.assertEqual(ctor.call_args.kwargs['base_url'], 'https://api.x.ai/v1')
        self.assertEqual(ctor.call_args.kwargs['api_key'], 'test-key')
        self.assertEqual(llm.XAI_BASE_URL, 'https://api.x.ai/v1')
        self.assertEqual(llm.FLAGSHIP_MODEL, 'grok-4.7')

if __name__ == '__main__':
    unittest.main()
