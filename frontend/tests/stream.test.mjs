import test from 'node:test';
import assert from 'node:assert/strict';
import { readChatEvents, readResponse } from '../src/api.ts';

test('decodes split UTF-8, CRLF, blank lines and a final record without newline', async () => {
  const bytes = new TextEncoder().encode('\r\n{"type":"token","token":"Grüezi 👋"}\r\n{"type":"done"}');
  const response = new Response(new ReadableStream({
    start(controller) {
      for (let i = 0; i < bytes.length; i += 3) controller.enqueue(bytes.slice(i, i + 3));
      controller.close();
    },
  }));
  const events = [];
  for await (const event of readChatEvents(response)) events.push(event);
  assert.deepEqual(events, [{type: 'token', token: 'Grüezi 👋'}, {type: 'done'}]);
});
test('HTTP errors surface their message instead of producing an empty success', async () => {
  await assert.rejects(readResponse(new Response('{"detail":"Chat fehlt"}', { status: 404 })), /Chat fehlt/);
  await assert.rejects(async () => {
    for await (const event of readChatEvents(new Response('offline', { status: 503 }))) assert.fail(JSON.stringify(event));
  }, /503/);
});
test('malformed stream records surface an error', async () => {
  await assert.rejects(async () => {
    for await (const event of readChatEvents(new Response('{"type":'))) assert.fail(JSON.stringify(event));
  }, SyntaxError);
});
