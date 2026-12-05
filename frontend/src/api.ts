import type { Memory, Task, Conversation, HealthInfo, HandoffSession } from './types';

const API_BASE = '/api';

export async function readResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Anfrage fehlgeschlagen (${res.status}).`);
  }
  return res.json();
}

export interface ChatEvent {
  type: 'init' | 'token' | 'handoff_started' | 'done' | 'error' | 'memory_added';
  conversation_id?: string;
  handoff_id?: string;
  token?: string;
  error?: string;
}

// Chat uses NDJSON. Decode complete records, including a final record without a newline.
export async function* readChatEvents(response: Response): AsyncGenerator<ChatEvent> {
  if (!response.ok) {
    await readResponse(response);
  }
  if (!response.body) throw new Error('Keine Antwort vom Server.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      for (const line of lines) {
        if (line.trim()) yield JSON.parse(line) as ChatEvent;
      }
      if (done) break;
    }
    if (buffer.trim()) yield JSON.parse(buffer) as ChatEvent;
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function fetchHealth(): Promise<HealthInfo> {
  const res = await fetch(`${API_BASE}/health`);
  return readResponse(res);
}

export interface SearchHit {
  title: string;
  url: string;
  source: string;
}

export async function searchWeb(query: string): Promise<{ query: string; url: string; results: SearchHit[] }> {
  const res = await fetch(`${API_BASE}/search`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query }),
  });
  return readResponse(res);
}

export async function fetchHome(): Promise<{ action_cards: Task[] }> {
  const res = await fetch(`${API_BASE}/home`);
  return readResponse(res);
}

export async function fetchConversations(): Promise<Conversation[]> {
  const res = await fetch(`${API_BASE}/conversations`);
  return readResponse(res);
}

export async function fetchConversation(id: string): Promise<Conversation> {
  const res = await fetch(`${API_BASE}/conversations/${id}`);
  return readResponse(res);
}

export async function createConversation(title?: string): Promise<{ id: string }> {
  const res = await fetch(`${API_BASE}/conversations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: title || 'New Conversation' }),
  });
  return readResponse(res);
}

export async function deleteConversation(id: string) {
  const res = await fetch(`${API_BASE}/conversations/${id}`, { method: 'DELETE' });
  return readResponse(res);
}

export async function fetchMemories(query?: string, kind?: string): Promise<Memory[]> {
  const params = new URLSearchParams();
  if (query) params.append('q', query);
  if (kind && kind !== 'all') params.append('kind', kind);
  const res = await fetch(`${API_BASE}/memories?${params.toString()}`);
  return readResponse(res);
}

export async function createMemory(memory: { kind: string; value: string; scope?: string }): Promise<Memory> {
  const res = await fetch(`${API_BASE}/memories`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(memory),
  });
  return readResponse(res);
}

export async function deleteMemory(id: string) {
  const res = await fetch(`${API_BASE}/memories/${id}`, { method: 'DELETE' });
  return readResponse(res);
}

export async function fetchTasks(): Promise<Task[]> {
  const res = await fetch(`${API_BASE}/tasks`);
  return readResponse(res);
}

export async function approveTask(id: string): Promise<{ id: string; state: string; receipt: string }> {
  const res = await fetch(`${API_BASE}/tasks/${id}/approve`, { method: 'POST' });
  return readResponse(res);
}

export async function cancelTask(id: string): Promise<{ id: string; state: string }> {
  const res = await fetch(`${API_BASE}/tasks/${id}/cancel`, { method: 'POST' });
  return readResponse(res);
}

export async function transcribeAudio(blob: Blob): Promise<{ text: string }> {
  const formData = new FormData();
  formData.append('file', blob, 'audio.webm');
  const res = await fetch(`${API_BASE}/transcribe`, {
    method: 'POST',
    body: formData,
  });
  return readResponse(res);
}

export async function uploadAttachment(file: File): Promise<{
  id: string;
  filename: string;
  content_type: string;
  size: number;
  url: string;
}> {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetch(`${API_BASE}/upload`, {
    method: 'POST',
    body: formData,
  });
  return readResponse(res);
}

// Handoff Endpoints
export async function fetchHandoffSessions(): Promise<HandoffSession[]> {
  const res = await fetch(`${API_BASE}/handoff/sessions`);
  return readResponse(res);
}

export async function fetchHandoffSession(id: string): Promise<HandoffSession> {
  const res = await fetch(`${API_BASE}/handoff/sessions/${id}`);
  return readResponse(res);
}

export async function createHandoffSession(payload: {
  goal: string;
  target_url?: string;
  preset?: string;
  conversation_id?: string;
  title?: string;
}): Promise<{ id: string; status: string }> {
  const res = await fetch(`${API_BASE}/handoff/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return readResponse(res);
}

export async function approveHandoff(sessionId: string): Promise<{ status: string; session_id: string }> {
  const res = await fetch(`${API_BASE}/handoff/sessions/${sessionId}/approve`, { method: 'POST' });
  return readResponse(res);
}

export async function cancelHandoff(sessionId: string): Promise<{ status: string; session_id: string }> {
  const res = await fetch(`${API_BASE}/handoff/sessions/${sessionId}/cancel`, { method: 'POST' });
  return readResponse(res);
}

